#!/usr/bin/env python3
"""Wave-1 unified scorecards for the Trading Strategy Evaluation Program.

Scores the three approved Wave-1 Gods from strategy-registry.json using
the existing SET daily-data conventions:

* monthly score-sorted baskets follow research/liquidity_premium_test.py:
  month-end close rebalance, top-N equal weight, drift between rebalances,
  0.15% x portfolio turnover cost;
* MAI dual-momentum follows live/set_paper_trade.py: close-signal
  transition, 0.15% per side, long/flat only.

The script deliberately uses JSON, not YAML, so the gold-lab pandas venv
can run it without adding PyYAML.
"""
import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

import stress_replay  # frozen episode catalog + replay harness (same dir)

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent.parent
sys.path.insert(0, str(REPO / "scripts"))  # trading_core (OPS-3707)
REGISTRY = ROOT / "strategy-registry.json"
IDX = {"SET", "SET50", "SET100", "SETHD", "MAI"}
COST_BASKET = 0.0015
COST_MAI_SIDE = 0.0015
TOPN = 10
TURNOVER_WIN = 252
TURNOVER_MIN_PERIODS = 126
MOM_N = 126
SMA_N = 200
LIQUIDITY_FLOOR = 50_000_000
# ADV-participation cost model (card trading-execution-realism-capacity):
# opt-in via --adv-cost-model / the book_thb arg; default off keeps the
# flat COST_BASKET x turnover convention. Per-name per-side cost =
#   flat + IMPACT_K * sigma_daily * sqrt(participation)
# where participation = |dw| * book_thb / ADV, ADV is the same trailing
# 252d median close*volume panel L the score uses (THB/day), and
# sigma_daily is the trailing VOL_WIN-day close-to-close return std.
# Square-root impact is the standard propagator form; IMPACT_K=0.5 sits
# mid-range of the empirical ~0.3-1.0 band. The portfolio cost is
# sum(|dw_i| * cost_i), clipped per name at IMPACT_CAP; names whose
# participation cannot be priced (no ADV and no cohort median) pay the
# cap. This is sensitivity evidence, not a strategy-rule change.
IMPACT_K = 0.5
IMPACT_CAP = 0.05
VOL_WIN = 60
VOL_MIN = 40
# Missing-close policy (card trading-data-quality-execution-realism):
# carry the last observed close across ticker-absent benchmark days for
# at most this many calendar rows (~3 months). Longer silences are series
# breaks — delisting/relisting, feed death, corporate-action basis
# changes — where no mark is carried: the name is unmarkable, contributes
# 0 to portfolio returns, books no fabricated resumption move, and lots
# without a markable entry are excluded and counted. The union-indexed
# base frame exact-matches nearly every calendar day, so reindex's
# method="ffill" alone left NaN on every ticker-absent day; the bounded
# ffill() is the actual carry.
MISSING_CLOSE_CARRY_LIMIT = 60
# Total-return sensitivity mode (card trading-corporate-action-total-return):
# --price-mode total-return reads <stocks_sub>_tr/<T>.csv and uses the
# tr_close column (dividend/split/rights-adjusted) for the price panel
# P while turnover L and raw_close stay on raw close x volume. The
# benchmark leg remains price-return (index TR series do not exist) —
# the flag isolates the strategy-leg adjustment, which is the biased
# side for stock-picking comparisons.
TR_PRICE_MODE = "total-return"
TR_PANEL_SUFFIX = "_tr"
TR_PRICE_COL = "tr_close"


def r2(x, nd=2):
    if x is None:
        return None
    try:
        if pd.isna(x) or np.isinf(x):
            return None
    except TypeError:
        pass
    return round(float(x), nd)


def load_registry(path=REGISTRY):
    from trading_core import registry as _treg
    return _treg.load_registry(path)


def strategy_def(registry, sid):
    # preserves the historical next() StopIteration on unknown sid
    from trading_core import registry as _treg
    s = _treg.strategy_def(registry, sid)
    if s is None:
        raise StopIteration(sid)
    return s


def def_hash(defn):
    blob = json.dumps(defn["exact_rules"], sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()[:16]


def load_series_breaks(path, stocks_sub):
    """Load detect_series_breaks.json -> {ticker: [dates]} for one
    stocks_sub panel. Accepts {"panels": {sub: {"tickers": {...}}}}
    or flat {sub: {ticker: {...}}} / {ticker: {...}} shapes."""
    if not path:
        return {}
    raw = json.loads(Path(path).read_text())
    node = raw
    if "panels" in raw and isinstance(raw["panels"], dict):
        node = raw["panels"].get(stocks_sub) or {}
        if "tickers" in node:
            node = node["tickers"]
    elif stocks_sub in raw and isinstance(raw[stocks_sub], dict):
        node = raw[stocks_sub]
        if "tickers" in node:
            node = node["tickers"]
    out = {}
    for t, tv in node.items():
        if not isinstance(tv, dict):
            continue
        ud = tv.get("unmarkable_dates") or []
        if ud:
            out[t.upper()] = [pd.Timestamp(x) for x in ud]
    return out


def load_stock_panel(data_dir, stocks_sub, bench_csv, price_mode="raw",
                     series_breaks=None):
    """Close panel P, trailing-turnover panel L, benchmark — same conventions
    as research/liquidity_premium_test.py.

    price_mode="total-return" reads <stocks_sub>_tr/ CSVs and uses the
    tr_close column for P; turnover and raw_close always use raw close
    x volume. series_breaks (detect_series_breaks.json path) masks P to
    NaN on detector-flagged basis-break interior dates — feeding the
    missing-close policy's series-break-vs-halt distinction."""
    data_dir = Path(data_dir)
    tr_mode = price_mode == TR_PRICE_MODE
    dir_sub = stocks_sub + TR_PANEL_SUFFIX if tr_mode else stocks_sub
    px, raw_px, tv = {}, {}, {}
    for f in sorted((data_dir / dir_sub).glob("*.csv")):
        ticker = f.stem
        if ticker in IDX:
            continue
        df = pd.read_csv(f, parse_dates=["date"]).set_index("date").sort_index()
        close = df["close"].astype(float)
        if tr_mode:
            if TR_PRICE_COL not in df.columns:
                raise ValueError(
                    f"{f}: total-return panel missing {TR_PRICE_COL} "
                    "column — rebuild with build_total_return.py")
            px[ticker] = df[TR_PRICE_COL].astype(float)
        else:
            px[ticker] = close
        raw_px[ticker] = close
        vol = df["volume"].astype(float)
        tv[ticker] = (close * vol).replace([np.inf, -np.inf], np.nan).dropna()
    if not px:
        raise FileNotFoundError(f"no stock CSVs under {data_dir / dir_sub}")
    bench = pd.read_csv(data_dir / bench_csv, parse_dates=["date"])
    bench = bench.set_index("date")["close"].astype(float).sort_index()
    cal = bench.index
    base_close = pd.DataFrame(px).sort_index()
    P = base_close.reindex(cal, method="ffill").ffill(
        limit=MISSING_CLOSE_CARRY_LIMIT)
    if series_breaks:
        for t, dts in series_breaks.items():
            if t in P.columns:
                P.loc[P.index.intersection(dts), t] = np.nan
    raw_base = pd.DataFrame(raw_px).sort_index()
    raw_close = raw_base.reindex(cal)
    T = pd.DataFrame(tv).sort_index()
    L = T.rolling(TURNOVER_WIN, min_periods=TURNOVER_MIN_PERIODS).median()
    L = L.reindex(cal, method="ffill").reindex(columns=P.columns)
    return P, L, bench, raw_close, dir_sub


def basket_score(defn, P, L):
    """Frozen exact_rules -> score panel for the two basket Gods."""
    if defn["id"] == "neglect-liquidity":
        return -L
    if defn["id"] == "liquidity-gated-momentum":
        return P.pct_change(MOM_N).where(L.ge(LIQUIDITY_FLOOR))
    raise ValueError(f"not a basket strategy: {defn['id']}")


def participation_costs(dw, adv_row, vol_row, book_thb, flat=COST_BASKET,
                        impact_k=IMPACT_K, impact_cap=IMPACT_CAP):
    """Per-name per-side cost fraction for weight deltas `dw` at one
    rebalance under the ADV-participation model (opt-in; card
    trading-execution-realism-capacity).

    dw: Series of portfolio-weight deltas (new_w - cur_w) on P.columns.
    adv_row / vol_row: same-indexed ADV (THB/day) and daily-return vol
    for the rebalance date. Names with |dw| = 0 keep `flat` (their cost
    contribution is zero either way). ADV/vol gaps fall back to the
    traded cohort's median for that rebalance; still-unpriceable names
    pay impact_cap."""
    out = pd.Series(float(flat), index=dw.index)
    traded = dw[dw != 0]
    if traded.empty or book_thb is None:
        return out
    if adv_row is not None:
        adv = adv_row.reindex(traded.index).astype(float)
    else:
        adv = pd.Series(np.nan, index=traded.index)
    med_adv = float(adv.median())
    if not np.isfinite(med_adv) or med_adv <= 0:
        med_adv = np.nan
    part = traded.abs() * float(book_thb) / adv.replace(0, np.nan)
    if np.isfinite(med_adv):
        part = part.fillna(traded.abs() * float(book_thb) / med_adv)
    if vol_row is not None:
        sig = vol_row.reindex(traded.index).astype(float)
        med_sig = float(sig.median())
        sig = sig.fillna(med_sig if np.isfinite(med_sig) else 0.0)
    else:
        sig = pd.Series(0.0, index=traded.index)
    impact = (float(impact_k) * sig.clip(lower=0)
              * np.sqrt(part.clip(lower=0)))
    c = (float(flat) + impact).clip(upper=float(impact_cap))
    out.loc[traded.index] = c.fillna(float(impact_cap))
    return out


def capacity_summary(picks, turnover,
                     part_caps=(0.10, 0.20, 0.30),
                     horizons=(1, 5)):
    """Capacity diagnostics for a monthly top-N basket (read-only).

    turnover is the same trailing-252d-median close*volume panel L the
    scorer uses (THB/day). Per-pick ADV percentiles describe the names
    the strategy actually selects; the per-rebalance minimum ADV is the
    binding name. book_cap assumes equal-weight entry notional
    book/n_picks and participation = notional/ADV, so the largest
    supportable book at a (participation, horizon) pair is
    part*horizon*min_pick_ADV*n_picks per rebalance — reported as
    percentiles across rebalances (p10 = the tightest month)."""
    pick_adv, rows = [], []
    for ds, names in picks.items():
        if not names:
            continue
        d = pd.Timestamp(ds)
        if d not in turnover.index:
            continue
        av = turnover.loc[d, list(names)].astype(float)
        pick_adv.extend(av.dropna().tolist())
        valid = av.dropna()
        rows.append({
            "min_adv": float(valid.min()) if len(valid) else np.nan,
            "n_pick": len(names),
            "n_missing_adv": int(av.isna().sum()),
        })
    if not pick_adv:
        return None
    pa = pd.Series(pick_adv)
    rb = pd.DataFrame(rows)
    bmin = rb["min_adv"].dropna()
    caps = []
    for pc in part_caps:
        for h in horizons:
            cap = (rb["min_adv"] * rb["n_pick"] * pc * h).dropna()
            caps.append({
                "participation": pc, "horizon_days": h,
                "p10_m_thb": r2(cap.quantile(0.10) / 1e6, 1)
                if len(cap) else None,
                "median_m_thb": r2(cap.median() / 1e6, 1)
                if len(cap) else None,
                "p90_m_thb": r2(cap.quantile(0.90) / 1e6, 1)
                if len(cap) else None,
                "n_rebalances": int(len(cap)),
            })
    return {
        "adv_m_thb_day_at_pick": {
            "p10": r2(pa.quantile(0.10) / 1e6, 1),
            "p25": r2(pa.quantile(0.25) / 1e6, 1),
            "median": r2(pa.median() / 1e6, 1),
            "p75": r2(pa.quantile(0.75) / 1e6, 1),
            "p90": r2(pa.quantile(0.90) / 1e6, 1),
            "n": int(len(pa)),
        },
        "n_rebalances": int(len(rb)),
        "n_rebalances_missing_adv": int((rb["n_missing_adv"] > 0).sum()),
        "binding_adv_m_thb_day": {
            "p10": r2(bmin.quantile(0.10) / 1e6, 1) if len(bmin) else None,
            "median": r2(bmin.median() / 1e6, 1) if len(bmin) else None,
            "p90": r2(bmin.quantile(0.90) / 1e6, 1) if len(bmin) else None,
        },
        "book_cap_m_thb_entry": caps,
        "model": ("ADV = trailing 252d median close*volume (THB/day); "
                  "book cap = participation*horizon*min-pick-ADV*"
                  "n_picks per rebalance, equal-weight entry notional "
                  "book/n_picks; percentiles across rebalances"),
    }


def run_monthly_score(P, bench, score, start, end=None, topn=TOPN,
                      cost=COST_BASKET, adv_panel=None, vol_panel=None,
                      book_thb=None, impact_k=IMPACT_K,
                      impact_cap=IMPACT_CAP):
    """Monthly top-N equal-weight score basket, matching the existing
    liquidity/momentum paper engines. book_thb=None keeps the flat
    cost x turnover convention; a book size switches to the per-name
    ADV-participation cost (sensitivity evidence only)."""
    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end) if end else None
    rebal = set(P.loc[P.index >= start_ts].resample("ME").last().index)
    eq = 1.0
    cur_w = pd.Series(0.0, index=P.columns)
    bidx = bench.index[bench.index >= start_ts]
    if not len(bidx):
        raise ValueError("benchmark has no rows at/after start")
    bench_b0 = float(bench.loc[bidx[0]])
    prev_px = None
    rows, picks = [], {}
    for d in P.index:
        if end_ts is not None and d > end_ts:
            break
        if prev_px is not None and d >= start_ts:
            ret = (P.loc[d] / prev_px - 1).fillna(0.0)
            eq *= 1 + float((cur_w * ret).sum())
            rows.append({
                "date": str(d.date()), "eq": round(eq, 6),
                "bench_eq": round(float(bench.loc[d] / bench_b0), 6),
                "n_hold": int((cur_w > 0).sum()),
                "holdings": ",".join(cur_w[cur_w > 0].index)[:240],
            })
        prev_px = P.loc[d]
        if d in rebal:
            sc = score.loc[d].dropna()
            pick = sc.nlargest(topn).index
            picks[str(d.date())] = list(pick)
            new_w = pd.Series(0.0, index=P.columns)
            if len(pick):
                new_w[pick] = 1.0 / len(pick)
            dw = new_w - cur_w
            turnover = float(dw.abs().sum())
            if book_thb is not None:
                pcost = participation_costs(
                    dw,
                    adv_panel.loc[d]
                    if adv_panel is not None and d in adv_panel.index
                    else None,
                    vol_panel.loc[d]
                    if vol_panel is not None and d in vol_panel.index
                    else None,
                    book_thb, flat=cost, impact_k=impact_k,
                    impact_cap=impact_cap)
                eq *= 1 - float((dw.abs() * pcost).sum())
            else:
                eq *= 1 - cost * turnover
            cur_w = new_w
            if rows:
                rows[-1]["turnover_bps"] = round(turnover * 1e4, 1)
                rows[-1]["eq"] = round(eq, 6)
    for row in rows:
        row.setdefault("turnover_bps", 0.0)
    return pd.DataFrame(rows), eq, picks


def build_position_lots(P, raw_close, picks, strategy_id, universe, end):
    """Rebalance-to-rebalance allocation lots plus raw constituent paths.

    A lot is the unit the strategy actually allocates at a rebalance close:
    entry is the selection-date close, exit is the next rebalance close (or
    the data end for the still-open final lot). This deliberately does not
    change portfolio scoring semantics; it exposes the per-position evidence
    those portfolio returns were built from.
    """
    lot_cols = [
        "lot_id", "strategy_id", "universe", "ticker", "status",
        "entry_date", "exit_date", "exit_rebalance_date", "entry_close",
        "exit_close", "entry_weight", "trading_days", "actual_gross_return_pct",
        "actual_net_return_pct", "mfe_pct", "mae_pct", "continues_next",
        "n_missing_close_days", "source_file",
    ]
    path_cols = [
        "lot_id", "strategy_id", "universe", "ticker", "date", "day_index",
        "close_raw", "close_used", "close_oracle", "is_ffilled", "ret_since_entry_pct",
    ]
    n_skipped_unmarkable = 0
    if not picks:
        return (pd.DataFrame(columns=lot_cols),
                pd.DataFrame(columns=path_cols), n_skipped_unmarkable)
    end_ts = pd.Timestamp(end) if end else P.index[-1]
    rebal_dates = sorted(pd.Timestamp(d) for d in picks)
    lots, paths = [], []
    lot_no = 0
    for ri, entry_d in enumerate(rebal_dates):
        if entry_d > end_ts or entry_d not in P.index:
            continue
        next_rebal = rebal_dates[ri + 1] if ri + 1 < len(rebal_dates) else None
        if next_rebal is not None and next_rebal <= end_ts:
            exit_d = next_rebal
            status = "closed"
            exit_rebal = str(next_rebal.date())
        else:
            exit_d = min(end_ts, P.index[-1])
            status = "open"
            exit_rebal = ""
        if exit_d <= entry_d or exit_d not in P.index:
            continue
        names = picks.get(str(entry_d.date()), [])
        if not names:
            continue
        dates = P.index[(P.index >= entry_d) & (P.index <= exit_d)]
        if len(dates) < 2:
            continue
        next_names = set(picks.get(str(next_rebal.date()), [])) if next_rebal is not None else set()
        for ticker in names:
            if ticker not in P.columns:
                continue
            close_used = P.loc[dates, ticker].astype(float)
            close_oracle = close_used.ffill()
            entry_close = float(close_oracle.iloc[0])
            if not np.isfinite(entry_close) or entry_close <= 0:
                # excluded per missing-close policy: no markable entry
                # (series break longer than MISSING_CLOSE_CARRY_LIMIT)
                n_skipped_unmarkable += 1
                continue
            lot_no += 1
            lot_id = f"{strategy_id}-{universe}-l{lot_no:05d}"
            exit_close = float(close_oracle.iloc[-1])
            gross = (exit_close / entry_close - 1) * 100
            net = ((1 + gross / 100) * (1 - COST_BASKET) ** 2 - 1) * 100
            rel = close_oracle / entry_close - 1
            if ticker in raw_close.columns:
                raw = raw_close.reindex(dates)[ticker].astype(float)
            else:
                raw = pd.Series(np.nan, index=dates)
            missing = int(raw.isna().sum())
            lots.append({
                "lot_id": lot_id,
                "strategy_id": strategy_id,
                "universe": universe,
                "ticker": ticker,
                "status": status,
                "entry_date": str(entry_d.date()),
                "exit_date": str(exit_d.date()),
                "exit_rebalance_date": exit_rebal,
                "entry_close": round(entry_close, 6),
                "exit_close": round(exit_close, 6),
                "entry_weight": round(1.0 / len(names), 8),
                "trading_days": int(len(dates)),
                "actual_gross_return_pct": round(gross, 6),
                "actual_net_return_pct": round(net, 6),
                "mfe_pct": round(float(rel.max()) * 100, 6),
                "mae_pct": round(float(rel.min()) * 100, 6),
                "continues_next": bool(ticker in next_names),
                "n_missing_close_days": missing,
                "source_file": f"{universe}/{ticker}.csv",
            })
            for di, d in enumerate(dates):
                used = float(close_used.loc[d]) if pd.notna(close_used.loc[d]) else np.nan
                oracle = float(close_oracle.loc[d])
                rawv = raw.loc[d]
                rawv = float(rawv) if pd.notna(rawv) else np.nan
                paths.append({
                    "lot_id": lot_id,
                    "strategy_id": strategy_id,
                    "universe": universe,
                    "ticker": ticker,
                    "date": str(d.date()),
                    "day_index": int(di),
                    "close_raw": round(rawv, 6) if np.isfinite(rawv) else "",
                    "close_used": round(used, 6) if np.isfinite(used) else "",
                    "close_oracle": round(oracle, 6),
                    "is_ffilled": int(not np.isfinite(rawv)),
                    "ret_since_entry_pct": round((oracle / entry_close - 1) * 100, 6),
                })
    return (pd.DataFrame(lots, columns=lot_cols),
            pd.DataFrame(paths, columns=path_cols), n_skipped_unmarkable)


def build_position_episodes(lots, paths):
    """Continuous economic position episodes assembled from allocation lots.

    Lots are the executable rebalance windows. This layer chains lots while
    the same ticker remains selected, producing the actual entry/exit episodes
    a researcher means by "the strategy held this stock". Paths are not
    duplicated; episode rows carry lot_ids that reference
    basket-position-paths.csv.
    """
    ep_cols = [
        "episode_id", "strategy_id", "universe", "ticker", "status",
        "entry_date", "exit_date", "exit_rebalance_date", "entry_close",
        "exit_close", "entry_weight", "trading_days", "n_lots", "lot_ids",
        "actual_gross_return_pct", "actual_net_return_pct", "mfe_pct",
        "mae_pct", "n_missing_close_days", "end_reason", "source_file",
    ]
    if lots.empty or paths.empty:
        return pd.DataFrame(columns=ep_cols)
    path_groups = {k: g.copy() for k, g in paths.groupby("lot_id", sort=False)}
    counters = {}
    episodes = []

    def flush_chain(chain):
        if not chain:
            return
        first, last = chain[0], chain[-1]
        key = (first.strategy_id, first.universe)
        counters[key] = counters.get(key, 0) + 1
        episode_id = (f"{first.strategy_id}-{first.universe}-{first.ticker}"
                      f"-e{counters[key]:05d}")
        pieces = []
        last_date = None
        for lot in chain:
            g = path_groups.get(lot.lot_id)
            if g is None or g.empty:
                continue
            g = g.copy()
            g["dt"] = pd.to_datetime(g["date"])
            if last_date is not None:
                g = g[g["dt"] > last_date]
            if g.empty:
                continue
            last_date = g["dt"].max()
            pieces.append(g)
        if not pieces:
            return
        path = pd.concat(pieces, ignore_index=True).sort_values("dt")
        close = path["close_oracle"].astype(float)
        entry_close = float(close.iloc[0])
        exit_close = float(close.iloc[-1])
        if not np.isfinite(entry_close) or entry_close <= 0:
            return
        gross = (exit_close / entry_close - 1) * 100
        net = ((1 + gross / 100) * (1 - COST_BASKET) ** 2 - 1) * 100
        rel = close / entry_close - 1
        status = str(last.status)
        episodes.append({
            "episode_id": episode_id,
            "strategy_id": first.strategy_id,
            "universe": first.universe,
            "ticker": first.ticker,
            "status": status,
            "entry_date": str(first.entry_date),
            "exit_date": str(last.exit_date),
            "exit_rebalance_date": str(last.exit_rebalance_date or ""),
            "entry_close": round(entry_close, 6),
            "exit_close": round(exit_close, 6),
            "entry_weight": float(first.entry_weight),
            "trading_days": int(len(path)),
            "n_lots": int(len(chain)),
            "lot_ids": ";".join(str(lot.lot_id) for lot in chain),
            "actual_gross_return_pct": round(gross, 6),
            "actual_net_return_pct": round(net, 6),
            "mfe_pct": round(float(rel.max()) * 100, 6),
            "mae_pct": round(float(rel.min()) * 100, 6),
            "n_missing_close_days": int(path["is_ffilled"].astype(int).sum()),
            "end_reason": "data-end" if status == "open" else "not-reselected",
            "source_file": str(first.source_file),
        })

    for _key, df in lots.groupby(["strategy_id", "universe", "ticker"], sort=True):
        df = df.sort_values(["entry_date", "lot_id"])
        chain = []
        prev = None
        for lot in df.itertuples(index=False):
            if prev is not None and bool(prev.continues_next) \
                    and str(prev.exit_date) == str(lot.entry_date):
                chain.append(lot)
            else:
                flush_chain(chain)
                chain = [lot]
            prev = lot
        flush_chain(chain)
    return pd.DataFrame(episodes, columns=ep_cols)


def equity_metrics(led, final_eq, picks=None):
    eq = pd.Series(led["eq"].astype(float).values,
                   index=pd.to_datetime(led["date"]))
    bench_eq = pd.Series(led["bench_eq"].astype(float).values,
                         index=eq.index)
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    dr = eq.pct_change().dropna()
    bdr = bench_eq.pct_change().dropna()
    total = float(eq.iloc[-1] / eq.iloc[0] - 1)
    bench_total = float(bench_eq.iloc[-1] / bench_eq.iloc[0] - 1)
    out = {
        "window": [str(eq.index[0].date()), str(eq.index[-1].date())],
        "years": r2(yrs),
        "total_ret_pct": r2(total * 100),
        "cagr_pct": r2(((1 + total) ** (1 / yrs) - 1) * 100) if yrs else None,
        "sharpe": r2(dr.mean() / dr.std() * np.sqrt(252))
        if len(dr) > 2 and dr.std() else None,
        "maxdd_pct": r2((eq / eq.cummax() - 1).min() * 100),
        "exposure_pct": r2((led["n_hold"].astype(float).gt(0)).mean() * 100),
        "benchmark": {
            "total_ret_pct": r2(bench_total * 100),
            "cagr_pct": r2(((1 + bench_total) ** (1 / yrs) - 1) * 100)
            if yrs else None,
            "sharpe": r2(bdr.mean() / bdr.std() * np.sqrt(252))
            if len(bdr) > 2 and bdr.std() else None,
            "maxdd_pct": r2((bench_eq / bench_eq.cummax() - 1).min() * 100),
        },
        "excess_total_vs_benchmark_pct": r2((total - bench_total) * 100),
        "final_holdings": led["holdings"].iloc[-1],
    }
    if picks is not None:
        out["n_rebalances"] = len(picks)
        tos = led["turnover_bps"].astype(float)
        tos = tos[tos > 0]
        out["avg_rebal_turnover_pct"] = r2(tos.mean() / 100) if len(tos) else None
    return out


def evaluate_basket(data_dir, defn, stocks_sub, start="2016-01-04",
                    end=None, write_ledgers=None, price_mode="raw",
                    series_breaks=None, book_thb=None, impact_k=IMPACT_K,
                    impact_cap=IMPACT_CAP):
    P, L, bench, raw_close, dir_sub = load_stock_panel(
        data_dir, stocks_sub, defn["universe"]["benchmarks"][stocks_sub],
        price_mode=price_mode, series_breaks=series_breaks)
    # Same two-year warmup convention as liquidity_premium_test.py.
    warm_start = pd.Timestamp(start) - pd.DateOffset(years=2)
    P = P[P.index >= warm_start]
    L = L[L.index >= warm_start]
    bench = bench[bench.index >= warm_start]
    raw_close = raw_close[raw_close.index >= warm_start]
    score = basket_score(defn, P, L)
    vol_panel = None
    if book_thb is not None:
        vol_panel = P.pct_change().rolling(
            VOL_WIN, min_periods=VOL_MIN).std()
    end = end or str(P.index[-1].date())
    led, final_eq, picks = run_monthly_score(
        P, bench, score, start, end, adv_panel=L, vol_panel=vol_panel,
        book_thb=book_thb, impact_k=impact_k, impact_cap=impact_cap)
    metrics = equity_metrics(led, final_eq, picks)
    metrics["n_names"] = int(P.shape[1])
    if book_thb is None:
        metrics["cost_model"] = "0.15% x portfolio turnover at rebalance"
    else:
        metrics["cost_model"] = (
            "ADV-participation per-name: flat 0.15% + "
            f"{impact_k}*sigma_daily*sqrt(notional/ADV) per side, "
            f"book_thb={book_thb:,.0f}, impact_cap={impact_cap}")
    metrics["rebalance"] = "month-end close; new weights earn next day"
    if price_mode == TR_PRICE_MODE:
        metrics["price_mode"] = TR_PRICE_MODE
        metrics["price_panel_dir"] = dir_sub
        metrics["benchmark_price_mode"] = "price-return (index TR n/a)"
    if write_ledgers:
        write_ledgers(led, f"{defn['id']}_{stocks_sub}")
    # Diagnostic: median liquidity of picks at selection time.
    l_at_pick = []
    for ds, names in picks.items():
        d = pd.Timestamp(ds)
        if names and d in L.index:
            vals = L.loc[d, names].dropna()
            if len(vals):
                l_at_pick.append(float(vals.median()))
    if l_at_pick:
        metrics["pick_median_turnover_m_thb"] = {
            "median": r2(np.median(l_at_pick) / 1e6, 1),
            "p10": r2(np.percentile(l_at_pick, 10) / 1e6, 1),
        }
    cap = capacity_summary(picks, L)
    if cap:
        metrics["capacity"] = cap
        if book_thb is not None:
            cap["book_thb"] = float(book_thb)
            cap["cost_model"] = "adv-participation"
    lots, paths, n_skipped = build_position_lots(
        P, raw_close, picks, defn["id"], dir_sub, end)
    episodes = build_position_episodes(lots, paths)
    metrics["position_lots"] = int(len(lots))
    metrics["position_episodes"] = int(len(episodes))
    metrics["position_path_rows"] = int(len(paths))
    metrics["position_lots_skipped_unmarkable_entry"] = int(n_skipped)
    return metrics, lots, paths, episodes


def load_mai(data_dir):
    data_dir = Path(data_dir)
    mai = pd.read_csv(data_dir / "mai.csv", parse_dates=["date"])
    mai = mai.set_index("date")["close"].astype(float).sort_index()
    thb = pd.read_csv(data_dir / "usd_thb.csv", parse_dates=["date"])
    thb = thb.set_index("date")["close"].astype(float).sort_index()
    df = pd.DataFrame(index=mai.index)
    df["px"] = mai
    df["sma200"] = mai.rolling(SMA_N).mean()
    df["mom6m"] = mai.pct_change(MOM_N)
    t = thb.reindex(df.index, method="ffill")
    df["thb"] = t
    df["thb_mom6m"] = t.pct_change(MOM_N)
    return df.dropna(subset=["mom6m", "thb_mom6m", "sma200"])


def run_mai(df, start, end=None, entry_sma_gate=False):
    """live/set_paper_trade.py D_dual_mom semantics, plus ledger metrics.
    entry_sma_gate=True is the registered variant
    mai-dual-momentum-sma200-entry (card
    edge-exhaust-mai-dual-mom-px-sma200-entr-afaf99): FLAT->BUY
    additionally requires px >= sma200. The canonical rule has NO entry
    SMA gate — 50/54 canonical entries occur below sma200 — so the gated
    run is a different strategy, never a patch to the live rule."""
    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end) if end else None
    rows, trades = [], []
    pos = "FLAT"
    entry_px = entry_date = None
    equity = 1.0
    prev_px = None
    for d, row in df.iterrows():
        if end_ts is not None and d > end_ts:
            break
        px = float(row["px"])
        if prev_px is not None and pos == "LONG":
            equity *= px / prev_px
        if d < start_ts:
            prev_px = px
            continue
        action = ""
        if pos == "FLAT":
            if row["mom6m"] > 0 and row["thb_mom6m"] < 0 \
                    and (not entry_sma_gate or px >= row["sma200"]):
                pos = "LONG"
                entry_px, entry_date = px, d
                equity *= 1 - COST_MAI_SIDE
                action = "BUY"
                trades.append({"date": str(d.date()), "side": "BUY",
                               "px": round(px, 2)})
        elif px < row["sma200"]:
            pnl = px / entry_px - 1 - 2 * COST_MAI_SIDE
            equity *= 1 - COST_MAI_SIDE
            action = "SELL"
            trades.append({"date": str(d.date()), "side": "SELL",
                           "px": round(px, 2), "pnl_pct": round(pnl * 100, 2),
                           "days_held": int((d - entry_date).days)})
            pos, entry_px, entry_date = "FLAT", None, None
        bench_eq = px / float(df.loc[df.index >= start_ts, "px"].iloc[0])
        rows.append({"date": str(d.date()), "eq": round(equity, 6),
                     "bench_eq": round(bench_eq, 6),
                     "n_hold": 1 if pos == "LONG" else 0,
                     "pos": pos, "action": action,
                     "px": round(px, 2),
                     "holdings": "MAI" if pos == "LONG" else ""})
        prev_px = px
    return pd.DataFrame(rows), trades, equity


def evaluate_mai(data_dir, start="2015-06-01", end=None, write_ledgers=None,
                 entry_sma_gate=False):
    df = load_mai(data_dir)
    end_ts = pd.Timestamp(end) if end else df.index[-1]
    df = df[df.index <= end_ts]
    led, trades, final_eq = run_mai(df, start, end, entry_sma_gate)
    if led.empty:
        raise ValueError("MAI ledger empty")
    metrics = equity_metrics(led, final_eq)
    sells = [t for t in trades if t["side"] == "SELL"]
    metrics.update({
        "n_trades": len([t for t in trades if t["side"] == "BUY"]),
        "n_roundtrips": len(sells),
        "win_rate_pct": r2(np.mean([t["pnl_pct"] > 0 for t in sells]) * 100)
        if sells else None,
        "mean_roundtrip_pct": r2(np.mean([t["pnl_pct"] for t in sells]))
        if sells else None,
        "cost_model": "0.15% per side",
        "fill_convention": "close signal; new position earns next close-to-close return",
        "final_pos": led["pos"].iloc[-1],
    })
    if write_ledgers:
        slug = ("mai-dual-momentum-sma200-entry" if entry_sma_gate
                else "mai-dual-momentum")
        write_ledgers(led, slug)
    # Sensitivity: trailing 10y window.
    end_d = pd.Timestamp(metrics["window"][1])
    y10_start = (end_d - pd.DateOffset(years=10)).date().isoformat()
    led10, trades10, eq10 = run_mai(df, y10_start, end, entry_sma_gate)
    sens = None
    if not led10.empty:
        sens = equity_metrics(led10, eq10)
        sells10 = [t for t in trades10 if t["side"] == "SELL"]
        sens.update({
            "label": "trailing-10y",
            "n_roundtrips": len(sells10),
            "win_rate_pct": r2(np.mean([t["pnl_pct"] > 0 for t in sells10]) * 100)
            if sells10 else None,
        })
    return metrics, ([sens] if sens else [])


def evaluate_paper_summary(defn, paper_dir):
    """Score a registry strategy from an existing paper-ledger summary JSON
    (e.g. sector-mom12's mark-only ledger written by set_sector_paper.py).
    The summary is the authoritative ledger output; this path surfaces it
    in the unified scorecard without re-implementing the evaluator."""
    paper_dir = Path(paper_dir).expanduser()
    path = paper_dir / defn["paper_summary"]
    if not path.exists():
        raise FileNotFoundError(f"paper summary missing: {path}")
    s = json.loads(path.read_text())
    window = s.get("window") or [None, None]
    total = s.get("total_ret_pct")
    bench_ret = s.get("bench_ret_pct")
    n_months = s.get("n_months")
    invested = s.get("invested_months")
    metrics = {
        "window": window,
        "total_ret_pct": total,
        "cagr_pct": s.get("cagr_pct"),
        "sharpe": s.get("sharpe"),
        "maxdd_pct": s.get("maxdd_pct"),
        "exposure_pct": r2(invested / n_months * 100)
        if n_months and invested is not None else None,
        "benchmark": {
            "label": "SET index buy-hold",
            "total_ret_pct": bench_ret,
            "cagr_pct": None,
            "sharpe": None,
            "maxdd_pct": None,
            "ew_all_pit_ret_pct": s.get("ew_ret_pct"),
        },
        "excess_total_vs_benchmark_pct": r2(total - bench_ret)
        if total is not None and bench_ret is not None else None,
        "cost_model": s.get("cost"),
        "evidence_kind": "paper-ledger-summary",
        "evidence_source": str(path),
        "n_months": n_months,
        "invested_months": invested,
        "regime6m_gate": s.get("regime6m_gate"),
        "paper_tag": s.get("tag"),
    }
    return metrics, []


def holdout_fields(defn):
    holdout = defn.get("holdout") or {}
    return holdout.get("start"), holdout.get("end")


def verification_for(defn, metrics):
    """Holdout discipline (card strategy-eval-holdout-registry-hygiene):
    a scorecard is 'verified' only if its evaluation window ends before
    the strategy's registry registration date (a closed pre-registration
    window) OR the strategy declares a frozen holdout window. Otherwise
    the result is 'insample-only'."""
    window_end = (metrics.get("window") or [None, None])[1]
    registered = defn.get("registered")
    hstart, hend = holdout_fields(defn)
    reasons = []
    verified = False
    if registered and window_end and window_end < registered:
        verified = True
        reasons.append(
            f"evaluation window ends {window_end}, before registry "
            f"registration {registered}")
    if hstart and hend:
        verified = True
        reasons.append(f"frozen holdout window declared: {hstart} -> {hend}")
        if window_end and window_end < hend:
            reasons.append(
                f"scorecard window does not yet cover holdout end {hend}")
    if not verified:
        reasons.append(
            "no closed pre-registration window and no frozen holdout; "
            "result is in-sample only")
    return {
        "state": "verified" if verified else "insample-only",
        "reasons": reasons,
    }


def verdict_for(defn, metrics, sensitivities):
    caveats = []
    if "universe" in defn and defn["universe"].get("survivorship_caveat"):
        caveats.append(defn["universe"]["survivorship_caveat"])
    if defn["id"] == "mai-dual-momentum":
        caveats.append(defn["universe"]["execution_caveat"])
    total = metrics.get("total_ret_pct")
    bench = metrics.get("benchmark", {}).get("total_ret_pct")
    sharpe = metrics.get("sharpe")
    reasons = []
    if total is not None and bench is not None:
        reasons.append(f"total return {total:+.1f}% vs benchmark {bench:+.1f}% over the tested window")
    if sharpe is not None:
        reasons.append(f"Sharpe {sharpe:.2f} under the baseline daily close-to-close engine")
    excess = metrics.get("excess_total_vs_benchmark_pct")
    if defn["id"] == "mai-dual-momentum":
        state = "incubate"
        reasons.append("mild positive historical candidate, but execution proxy unresolved and forward OOS remains the deciding evidence")
    elif defn["id"] == "sector-mom12":
        state = "incubate"
        reasons.append("weak-positive sector momentum conditioned on SET regime; mark-only sector-level evidence, gate selected in-sample, forward OOS accumulating via set-sector-paper")
        caveats.append("regime6m gate and variant were selected on the same 2007->2026 window; in-sample selection bias applies")
    elif defn["id"] == "liquidity-gated-momentum" and excess is not None and excess <= 0:
        state = "incubate"
        reasons.append("primary SET100 test did not beat its benchmark; SET50 sensitivity is positive, so the universe effect must be understood before paper priority is justified")
    else:
        state = "paper"
        reasons.append("worth forward paper tracking, not yet promotion-grade because universe and execution caveats are material")
    if metrics.get("maxdd_pct") is not None and metrics["maxdd_pct"] <= -50:
        caveats.append("severe historical drawdown: return quality cannot be judged by CAGR/Sharpe alone; sizing and regime gates are mandatory before any pilot")
    return {"state": state, "reasons": reasons, "caveats": caveats}


def validate_scorecard(scorecard):
    """Small structural validator for scorecard-schema.json's required core.
    Kept dependency-free because the gold-lab venv intentionally lacks
    jsonschema/PyYAML."""
    if scorecard.get("schema_version") != "trading-strategy-scorecard/v1":
        raise ValueError("bad schema_version")
    for key in ("generated_at", "data", "strategies"):
        if key not in scorecard:
            raise ValueError(f"missing top-level {key}")
    states = {"reject", "incubate", "paper", "pilot", "adopt", "retire"}
    vstates = {"verified", "insample-only"}
    for st in scorecard["strategies"]:
        for key in ("id", "name", "wave", "horizon", "status",
                    "definition_hash", "evidence", "verdict", "verification",
                    "stress_episodes"):
            if key not in st:
                raise ValueError(f"{st.get('id', '?')} missing {key}")
        if st["verification"].get("state") not in vstates:
            raise ValueError(f"{st['id']} bad verification state")
        for key in ("registered", "holdout_start", "holdout_end"):
            if key in st and st[key] is not None \
                    and not isinstance(st[key], str):
                raise ValueError(f"{st['id']} {key} must be a string or null")
        ev = st["evidence"]
        for key in ("window", "total_ret_pct", "cagr_pct", "sharpe",
                    "maxdd_pct", "benchmark"):
            if key not in ev:
                raise ValueError(f"{st['id']} evidence missing {key}")
        if len(ev["window"]) != 2:
            raise ValueError(f"{st['id']} evidence.window must have 2 entries")
        if st["verdict"].get("state") not in states:
            raise ValueError(f"{st['id']} bad verdict state")
        for key in ("reasons", "caveats"):
            if not isinstance(st["verdict"].get(key), list):
                raise ValueError(f"{st['id']} verdict.{key} must be a list")


def md_table(rows):
    headers = ["God", "window", "return", "benchmark", "excess", "CAGR", "Sharpe", "MaxDD", "verdict", "verification"]
    out = ["| " + " | ".join(headers) + " |",
           "|" + "---|" * len(headers)]
    for r in rows:
        ev = r["evidence"]
        out.append("| " + " | ".join([
            r["name"], f"{ev['window'][0]} → {ev['window'][1]}",
            f"{ev.get('total_ret_pct')}%", f"{ev['benchmark'].get('total_ret_pct')}%",
            f"{ev.get('excess_total_vs_benchmark_pct')}%",
            f"{ev.get('cagr_pct')}%", str(ev.get("sharpe")),
            f"{ev.get('maxdd_pct')}%", r["verdict"]["state"],
            r.get("verification", {}).get("state", "?"),
        ]) + " |")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="gold-lab data directory")
    ap.add_argument("--out", required=True, help="report output directory")
    ap.add_argument("--start-baskets", default="2016-01-04")
    ap.add_argument("--start-mai", default="2015-06-01")
    ap.add_argument("--end", default=None)
    ap.add_argument("--paper-dir", default="~/set-eval/paper",
                    help="directory holding paper-ledger summary JSONs "
                         "for strategies that declare paper_summary")
    ap.add_argument("--pit-scorecard", default=None,
                    help="optional pit-scorecard.json from "
                         "score_wave1_pit.py; merges a pit_rescore "
                         "evidence block into neglect-liquidity")
    ap.add_argument("--price-mode", choices=["raw", TR_PRICE_MODE],
                    default="raw",
                    help="total-return reads <panel>_tr CSVs and scores "
                         "on tr_close (dividend/split/rights-adjusted); "
                         "benchmark stays price-return")
    ap.add_argument("--series-breaks", default=None,
                    help="optional detect_series_breaks.json — masks P "
                         "to NaN on detector basis-break interior dates "
                         "(series break vs tradable halt feed)")
    ap.add_argument("--adv-cost-model", action="store_true",
                    help="opt-in ADV-participation per-name cost for "
                         "basket strategies (card "
                         "trading-execution-realism-capacity); default "
                         "off = flat 0.15%% x turnover")
    ap.add_argument("--book-thb", type=float, default=10_000_000,
                    help="book size in THB for --adv-cost-model "
                         "(default 10M)")
    ap.add_argument("--impact-k", type=float, default=IMPACT_K,
                    help="sqrt-impact coefficient (default %(default)s)")
    ap.add_argument("--impact-cap", type=float, default=IMPACT_CAP,
                    help="per-name per-side cost cap fraction "
                         "(default %(default)s)")
    ap.add_argument("--stress-catalog",
                    default=str(ROOT / "stress-episodes.json"),
                    help="frozen stress-episode catalog JSON (card "
                         "trading-stress-puzzle-replay-suite); the "
                         "required scorecard stress_episodes section "
                         "is built from it")
    ap.add_argument("--stress-tape-map", default=None,
                    help="optional JSON {strategy_id: position-tape CSV} "
                         "overriding tape resolution; otherwise the "
                         "registry's stress_tape field or the ledger "
                         "written to --out this run is used")
    a = ap.parse_args()
    outdir = Path(a.out)
    outdir.mkdir(parents=True, exist_ok=True)

    def write_ledgers(led, slug):
        led.to_csv(outdir / f"ledger_{slug}.csv", index=False)

    registry = load_registry()
    strategies = []
    position_lot_frames = []
    position_path_frames = []
    position_episode_frames = []
    # Wave scoring covers registry["wave_1"] plus any strategy that
    # declares a paper_summary evidence source. status=dead variants are
    # listed for provenance but never scored.
    score_ids = list(registry["wave_1"]) + [
        s["id"] for s in registry["strategies"]
        if s.get("paper_summary") and s["id"] not in registry["wave_1"]
    ]
    dead_ids = [s["id"] for s in registry["strategies"]
                if s.get("status") == "dead"]
    for sid in score_ids:
        defn = strategy_def(registry, sid)
        if defn.get("status") == "dead":
            continue
        if defn.get("paper_summary"):
            metrics, sens = evaluate_paper_summary(defn, a.paper_dir)
            metrics["sensitivities"] = sens
        elif sid in ("neglect-liquidity", "liquidity-gated-momentum"):
            primary_univ = defn["universe"]["primary"]
            sb = load_series_breaks(a.series_breaks, primary_univ) \
                if a.series_breaks else None
            metrics, lots, paths, episodes = evaluate_basket(
                a.data, defn, primary_univ, start=a.start_baskets,
                end=a.end, write_ledgers=write_ledgers,
                price_mode=a.price_mode, series_breaks=sb,
                book_thb=a.book_thb if a.adv_cost_model else None,
                impact_k=a.impact_k, impact_cap=a.impact_cap)
            position_lot_frames.append(lots)
            position_path_frames.append(paths)
            position_episode_frames.append(episodes)
            sens = []
            for univ in defn["universe"].get("sensitivity", []):
                sb_u = load_series_breaks(a.series_breaks, univ) \
                    if a.series_breaks else None
                sm, slots, spaths, seps = evaluate_basket(
                    a.data, defn, univ, start=a.start_baskets,
                    end=a.end, write_ledgers=write_ledgers,
                    price_mode=a.price_mode, series_breaks=sb_u,
                    book_thb=a.book_thb if a.adv_cost_model else None,
                    impact_k=a.impact_k, impact_cap=a.impact_cap)
                position_lot_frames.append(slots)
                position_path_frames.append(spaths)
                position_episode_frames.append(seps)
                sm["label"] = f"sensitivity:{univ}"
                sens.append(sm)
            metrics["sensitivities"] = sens
        elif sid == "mai-dual-momentum":
            metrics, sens = evaluate_mai(a.data, start=a.start_mai,
                                         end=a.end,
                                         write_ledgers=write_ledgers)
            metrics["sensitivities"] = sens
        else:
            raise ValueError(sid)
        hstart, hend = holdout_fields(defn)
        strategies.append({
            "id": defn["id"], "name": defn["name"], "wave": defn["wave"],
            "horizon": defn["primary_horizon"], "status": defn["status"],
            "registered": defn.get("registered"),
            "holdout_start": hstart, "holdout_end": hend,
            "definition_hash": def_hash(defn), "evidence": metrics,
            "verdict": verdict_for(defn, metrics, metrics.get("sensitivities", [])),
            "verification": verification_for(defn, metrics),
        })

    pit = None
    if a.pit_scorecard:
        pit_path = Path(a.pit_scorecard)
        pit = json.loads(pit_path.read_text())
        for st in strategies:
            if st["id"] != "neglect-liquidity":
                continue
            unis = pit.get("universes") or {}
            st["evidence"]["pit_rescore"] = {
                "report": "docs/reports/"
                          "2026-12-14-neglect-liquidity-pit-universe.md",
                "artifact_dir": "docs/reports/"
                                "neglect-liquidity-pit-universe-2026-12-14/",
                "window": pit.get("window"),
                "pit_gates": pit.get("pit_gates"),
                "universes": {
                    k: {m: v.get(m) for m in (
                        "window", "total_ret_pct", "cagr_pct", "sharpe",
                        "maxdd_pct", "exposure_pct", "excess_total_"
                        "vs_benchmark_pct", "n_rebalances",
                        "avg_rebal_turnover_pct", "position_episodes",
                        "pick_median_turnover_m_thb")}
                    | {"benchmark": v.get("benchmark")}
                    for k, v in unis.items()
                },
                "oracle": pit.get("oracle"),
            }
            prim = unis.get("pit_set100") or next(iter(unis.values()), {})
            cur = st["evidence"].get("total_ret_pct")
            pit_ret = prim.get("total_ret_pct")
            if cur is not None and pit_ret is not None:
                st["verdict"]["reasons"].append(
                    f"PIT-universe rescore collapses the headline: "
                    f"{cur:+.1f}% current-constituent vs "
                    f"{pit_ret:+.1f}% true point-in-time (SET100 PIT); "
                    f"the current-constituent edge was survivorship/"
                    f"lookahead, not a neglect premium")
                st["verdict"]["caveats"].append(
                    "PIT rescore 2026-12-14 "
                    "(docs/reports/2026-12-14-neglect-liquidity-pit-"
                    "universe.md): bottom-turnover basket on true "
                    "membership returns -22.9% (SET100 PIT) / -1.2% "
                    "(SET50 PIT) vs +586.9%/+267.3% on current "
                    "constituents — treat pre-PIT numbers as void")

    # Stress-episode replay section (card trading-stress-puzzle-replay-suite):
    # every strategy carries the required stress_episodes block. Tape
    # resolution order: --stress-tape-map > registry `stress_tape` field >
    # the ledger this run wrote to --out (baskets: ledger_<sid>_<univ>.csv,
    # preferring the primary universe; mai: ledger_<sid>.csv).
    tape_map_cfg = {}
    if a.stress_tape_map:
        tape_map_cfg = json.loads(Path(a.stress_tape_map).read_text())
    stress_tapes = {}
    for st in strategies:
        sid = st["id"]
        tp = tape_map_cfg.get(sid)
        defn_st = strategy_def(registry, sid)
        if tp is None and defn_st.get("stress_tape"):
            tp = defn_st["stress_tape"]
            if not Path(str(tp)).is_absolute():
                tp = str(REPO / tp)
        if tp is None:
            univ = (defn_st.get("universe") or {}).get("primary")
            cands = sorted(outdir.glob(f"ledger_{sid}_*.csv"))
            exact = outdir / f"ledger_{sid}.csv"
            if exact.exists():
                cands = [exact] + cands
            if cands:
                tp = str(next((c for c in cands
                               if univ and univ in c.name), cands[0]))
        stress_tapes[sid] = tp
    stress_blocks = stress_replay.stress_sections(
        stress_tapes, catalog_path=a.stress_catalog, data_dir=a.data)
    for st in strategies:
        st["stress_episodes"] = stress_blocks.get(st["id"], {
            "catalog": "stress-episode-catalog/v1",
            "status": "not-run", "episodes": {}})

    data_end = max(s["evidence"]["window"][1] for s in strategies)
    scorecard = {
        "schema_version": "trading-strategy-scorecard/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "data": {
            "path": a.data, "end": data_end,
            "notes": [
                "SET stock data are current-constituent siamchart EOD CSVs; survivorship bias remains.",
                "Generated by score_wave1.py; see strategy-registry.json for exact frozen rules.",
                "Holdout discipline: a scorecard is 'verified' only when its evaluation window ends before the strategy's registry registration date or a frozen holdout window is declared; otherwise 'insample-only'.",
            ] + ([f"price_mode={a.price_mode}: stock legs priced on "
                   f"{TR_PRICE_COL} from <panel>{TR_PANEL_SUFFIX}/ "
                   "(corporate-action-adjusted); benchmark legs remain "
                   "price-return index levels — relative comparison, "
                   "not absolute TR."] if a.price_mode == TR_PRICE_MODE
                  else []) + ([f"series_breaks={a.series_breaks}: "
                               "detector-flagged basis-break interior "
                               "dates masked to NaN (series break vs "
                               "tradable halt)."]
                              if a.series_breaks else []) + ([f"adv_cost_model=on: book_thb={a.book_thb:,.0f}, impact_k={a.impact_k}, impact_cap={a.impact_cap} — basket strategies scored with per-name ADV-participation cost instead of flat 0.15% x turnover (sensitivity evidence, card trading-execution-realism-capacity)."]
                   if a.adv_cost_model else []) + ([f"Excluded from wave scoring (status=dead, p-it-artifact): {', '.join(dead_ids)} — see docs/reports/2026-12-13-set-momentum-pit-universe.md."]
               if dead_ids else []) + ([
                   "neglect-liquidity carries a pit_rescore evidence block: the same exact_rules re-run on the true point-in-time SET membership universe (set_constituents_pit.csv + 45d liveness, set_pit_stocks prices) — see docs/reports/2026-12-14-neglect-liquidity-pit-universe.md."]
               if pit else []),
        },
        "strategies": strategies,
    }
    validate_scorecard(scorecard)
    json_path = outdir / "wave1-scorecards.json"
    json_path.write_text(json.dumps(scorecard, indent=2) + "\n")

    artifact_paths = [json_path, outdir / "wave1-scorecards.md"]
    if position_lot_frames:
        lots_df = pd.concat(position_lot_frames, ignore_index=True)
        paths_df = pd.concat(position_path_frames, ignore_index=True)
        lots_path = outdir / "basket-position-lots.csv"
        paths_path = outdir / "basket-position-paths.csv"
        episodes_df = pd.concat(position_episode_frames, ignore_index=True)
        episodes_path = outdir / "basket-position-episodes.csv"
        lots_df.to_csv(lots_path, index=False)
        paths_df.to_csv(paths_path, index=False)
        episodes_df.to_csv(episodes_path, index=False)
        artifact_paths.extend([lots_path, paths_path, episodes_path])

    lines = [
        "# Wave 1 strategy scorecards — baseline daily evidence",
        "",
        f"Generated: `{scorecard['generated_at']}`",
        f"Data end: `{data_end}`",
        "Canonical brief: `Reports:Trading-Strategy-Evaluation-Program`",
        "",
        md_table(strategies),
        "",
        "## Reading guardrails",
        "",
        "- Basket universes are current constituents only; survivorship bias inflates absolute returns.",
        "- Basket scores use the existing month-end close rebalance convention, not a full intraday execution model.",
        "- Basket position lots are rebalance-to-rebalance allocation windows; basket position episodes chain those lots while the same ticker remains selected, so episodes are the economic entry/exit evidence layer.",
        "- MAI dual-momentum is signal-quality evidence only because MAI index is not directly tradable.",
        "- These are baseline scorecards for comparison and paper prioritization, not real-money promotion decisions.",
        "",
        "## Sensitivity notes",
        "",
    ]
    for s in strategies:
        lines.append(f"### {s['name']}")
        lines.append(f"- verdict: `{s['verdict']['state']}`; verification: `{s['verification']['state']}`; definition `{s['definition_hash']}`")
        if s.get("registered") or s.get("holdout_start") or s.get("holdout_end"):
            lines.append(
                f"- holdout: registered `{s.get('registered') or '—'}`, "
                f"holdout `{s.get('holdout_start') or '—'}` → "
                f"`{s.get('holdout_end') or '—'}`")
        for reason in s["verification"]["reasons"]:
            lines.append(f"- verification: {reason}")
        for reason in s["verdict"]["reasons"]:
            lines.append(f"- evidence: {reason}")
        for caveat in s["verdict"]["caveats"]:
            lines.append(f"- caveat: {caveat}")
        ev = s["evidence"]
        detail = []
        if ev.get("exposure_pct") is not None:
            detail.append(f"exposure {ev['exposure_pct']}%")
        if ev.get("n_rebalances") is not None:
            detail.append(f"rebalances {ev['n_rebalances']}")
        if ev.get("n_roundtrips") is not None:
            detail.append(f"roundtrips {ev['n_roundtrips']}")
        if ev.get("win_rate_pct") is not None:
            detail.append(f"win {ev['win_rate_pct']}%")
        if detail:
            lines.append("- detail: " + "; ".join(detail))
        for sens in s["evidence"].get("sensitivities", []):
            lines.append(
                f"- `{sens.get('label', 'sensitivity')}`: return {sens.get('total_ret_pct')}% "
                f"vs bench {sens['benchmark'].get('total_ret_pct')}%, Sharpe {sens.get('sharpe')}, "
                f"MaxDD {sens.get('maxdd_pct')}%, window {sens['window'][0]} → {sens['window'][1]}"
            )
        pr = s["evidence"].get("pit_rescore")
        if pr:
            lines.append(f"- `pit_rescore`: {pr['report']}")
            for ulab, um in pr["universes"].items():
                lines.append(
                    f"  - `{ulab}`: return {um.get('total_ret_pct')}% "
                    f"vs bench {um['benchmark'].get('total_ret_pct')}%, "
                    f"Sharpe {um.get('sharpe')}, MaxDD "
                    f"{um.get('maxdd_pct')}%, window "
                    f"{um['window'][0]} → {um['window'][1]}"
                )
        lines.append("")
    (outdir / "wave1-scorecards.md").write_text("\n".join(lines))
    print(json.dumps({
        "wrote": [str(p) for p in artifact_paths],
        "strategies": {s["id"]: {
            "return": s["evidence"]["total_ret_pct"],
            "benchmark": s["evidence"]["benchmark"]["total_ret_pct"],
            "sharpe": s["evidence"]["sharpe"],
            "verdict": s["verdict"]["state"],
        } for s in strategies},
    }, indent=2))


if __name__ == "__main__":
    main()
