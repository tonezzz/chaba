#!/usr/bin/env python3
"""set-news-sentiment-drift — TRL scored-candidate eval (card
set-news-sentiment-drift / OPS-3814, from trading-gods-assessment-2026-12-31).

Hypothesis under test: extreme daily SET news sentiment -> short-horizon
(H1-day-to-week) drift OR reversal on the SET index and liquid SET50 names.

FROZEN RULES (fixed in this file BEFORE the scoring run; definition_hash
covers EXACT_RULES — do not edit post-score):

  signal   : GDELT SET news-sentiment daily score s_t in [-1,+1] from
             data/news_sentiment_set_hist.csv. Rows with n_headlines==0 are
             masked as missing (no coverage != neutral; same convention as
             sentiment_overlay_eval.py), then ffilled onto the trading
             calendar and shifted(1): the sentiment row dated T is usable
             for decisions at close of the next trading day only (same
             lookahead guard as set_backtest.load_sentiment /
             sentiment_overlay_eval.align_sent).
  floor    : |s| >= 0.10 — the pre-registered SENT_FLOOR placeholder from
             score_window.py / set_backtest.py. NOT tuned on this data.
  arms     : drift-lf  p=+1 if s>=+floor else 0        (follow bullish news)
             drift-ls  p=+sign(s) if |s|>=floor else 0  (signal-quality LS)
             rev-lf    p=+1 if s<=-floor else 0        (buy the fear)
             rev-ls    p=-sign(s) if |s|>=floor else 0  (fade extremes, LS)
  exec     : target position decided at close of day i; held[i+1]=target[i]
             earns close(i)->close(i+1) — identical timing to
             set_backtest.simulate (held = target.shift(1)). Cost
             0.0015 * |delta held| charged on the first earnings day of the
             new position (same convention as set_backtest's trans mask;
             LS flip = 2 sides = 0.30%). Next-open sensitivity fills at
             the next session's open (entry day earns open->close, exit
             day earns prevclose->open).
  window   : per underlying, decisions start the first trading day the
             shifted sentiment is defined (~2021-01-04) and end at the
             last decision whose aligned sentiment still carries the
             final hist row (hist ends 2026-12-13 -> last decision
             2026-12-15, equity marked through 2026-12-16). Position is
             carried (not liquidated) through the final mark — no phantom
             exit cost.
  underlyings: set.csv / set50.csv / set100.csv index closes (price index —
             no total-return index series exists; dividend drag ~1-2%/yr is
             a documented caveat, identical for signal and benchmark).
  basket   : SET50-PIT-EW — equal-weight basket of symbols with
             set_constituents_pit.csv membership index=='SET50' on the
             decision day (valid_from <= d <= valid_to), liveness = a
             valid TR return on the return day, liquidity gate =
             trailing-252d median turnover (close*volume, THB) >= 50M with
             min_periods=126 (score_wave1 constants). Returns from
             set_pit_stocks_tr/<SYM>.csv tr_close (total return). Basket
             arms scored long/flat only (drift-lf, rev-lf) — the LS stock
             leg needs SBL borrow modelling and is deferred (caveat).
  benchmark: same-window buy-and-hold of the underlying; for the basket an
             always-invested EW basket paying its own membership-churn
             costs.

Scored grid (each cell = one newly scored variant for the MTC counter):
  index legs  : 4 arms x {set,set50,set100}                = 12
  basket legs : {drift-lf, rev-lf} x SET50-PIT-EW          =  2
  sensitivities (same rules, alternate convention):
    next-open fill on the 4 set.csv arms                   =  4
    rev-ls floor {0.05, 0.20} on set.csv                    =  2
    rev-ls cost x2 on set.csv                              =  1
  total newly scored variants = 21 (declared for the registry-sync path;
  this script never writes strategy-registry.json).

Oracle bound: per cell, a perfect-foresight timing position on the same
underlying and cost model (lf arms: long only on up days; ls arms: sign of
next-day return) — an upper bound on timing alpha, not a tradeable rule.

Walk-forward/PIT: the rules are parameter-free (fixed floor, fixed sign
convention) so there is nothing to fit; PIT is enforced by the shift(1)
sentiment guard and point-in-time index membership. IS/OOS split at
2025-01-01 and per-year folds are reported for stability/decay evidence.

Usage:
  python3 experiments/trading-strategy-eval/set_news_sentiment_eval.py \
      --data ~/CascadeProjects/chaba-data/gold-thb-usd-causality/data \
      --out docs/reports/trading-strategy-eval/set-news-sentiment-drift-2027-01-02
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

STRATEGY_ID = "set-news-sentiment-drift"
STRATEGY_NAME = ("SET News-Sentiment Extremes "
                 "(GDELT daily -> SET drift/reversal)")
WAVE = 3
HORIZON = "H1-day-to-H1-week"
ASSET_CLASS = "thai-equities"
CARD = "set-news-sentiment-drift"
REGISTERED = "2027-01-02"
CANONICAL_CELL = "rev-ls@set"

SENT_FLOOR = 0.10
COST = 0.0015
COST_X2 = 0.0030
ARMS = ("drift-lf", "drift-ls", "rev-lf", "rev-ls")
INDEX_UNDERLYINGS = ("set.csv", "set50.csv", "set100.csv")
BASKET_ARMS = ("drift-lf", "rev-lf")

# PIT membership + liquidity conventions (score_wave1 constants)
TURNOVER_WIN = 252
TURNOVER_MIN_PERIODS = 126
LIQUIDITY_FLOOR_THB = 50_000_000

OOS_SPLIT = "2025-01-01"

EXACT_RULES = {
    "strategy_id": STRATEGY_ID,
    "signal": ("GDELT SET news-sentiment daily score s_t in [-1,+1] "
               "(news_sentiment_set_hist.csv; n_headlines==0 masked "
               "missing); ffill onto trading calendar + shift(1) — "
               "sentiment row T usable for decisions at close of next "
               "trading day only"),
    "floor": SENT_FLOOR,
    "floor_status": ("pre-registered SENT_FLOOR placeholder "
                     "(score_window.py / set_backtest.py); not tuned on "
                     "this data"),
    "arms": {
        "drift-lf": "p=+1 if s>=+floor else 0",
        "drift-ls": "p=+sign(s) if |s|>=floor else 0",
        "rev-lf": "p=+1 if s<=-floor else 0",
        "rev-ls": "p=-sign(s) if |s|>=floor else 0",
    },
    "execution": ("target decided at close i; held[i+1]=target[i] earns "
                  "close(i)->close(i+1); cost 0.0015 per unit |delta "
                  "held| on first earnings day (flat-15bps-side; LS flip "
                  "= 2 sides = 0.30%); next-open sensitivity fills next "
                  "session open"),
    "window": ("decisions from first covered trading day (~2021-01-04) "
               "through last decision carrying fresh hist sentiment "
               "(2026-12-15; hist ends 2026-12-13); equity marked through "
               "2026-12-16; position carried through final mark, no "
               "phantom exit"),
    "underlyings": {
        "index": ["set.csv", "set50.csv", "set100.csv"],
        "basket": ("SET50-PIT-EW: set_constituents_pit.csv index==SET50 "
                   "membership, valid TR bar on return day, "
                   "trailing-252d median turnover >=50M THB/day (min 126 "
                   "obs), EW, tr_close returns; long/flat arms only"),
    },
    "benchmark": ("same-window buy-and-hold of the underlying (basket: "
                  "always-invested EW paying membership-churn costs)"),
    "scored_grid": {
        "index_cells": 12, "basket_cells": 2,
        "sensitivity_cells": 7, "total_new_variants": 21,
    },
}


def definition_hash() -> str:
    blob = json.dumps(EXACT_RULES, sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()[:16]


# ----------------------------------------------------------------- data ---

def load_sentiment_hist(data_dir: Path) -> pd.Series:
    """GDELT SET sentiment -> daily score Series; n_headlines==0 masked
    (same convention as sentiment_overlay_eval.load_sentiment_hist)."""
    p = data_dir / "news_sentiment_set_hist.csv"
    df = pd.read_csv(p, parse_dates=["date"])
    if "n_headlines" in df.columns:
        df = df[df["n_headlines"].fillna(0).astype(float) > 0]
    s = (df.dropna(subset=["score"]).set_index("date")["score"]
         .astype(float).sort_index())
    return s[~s.index.duplicated(keep="last")]


def align_sentiment(sent: pd.Series, cal: pd.DatetimeIndex) -> pd.Series:
    """ffill onto trading calendar then shift(1): row T usable for T+1."""
    return sent.reindex(cal, method="ffill").shift(1)


def position_from_signal(sent_al: pd.Series, arm: str,
                         floor: float = SENT_FLOOR) -> pd.Series:
    """Target position per decision day; NaN sentiment -> 0 (pre-coverage
    neutral, matching score_window convention)."""
    s = sent_al.astype(float)
    if arm == "drift-lf":
        p = (s >= floor).astype(float)
    elif arm == "drift-ls":
        p = pd.Series(np.sign(s).where(s.abs() >= floor, 0.0),
                      index=s.index)
    elif arm == "rev-lf":
        p = (s <= -floor).astype(float)
    elif arm == "rev-ls":
        p = pd.Series(-np.sign(s).where(s.abs() >= floor, 0.0),
                      index=s.index)
    else:
        raise ValueError(arm)
    return p.fillna(0.0)


def truncate_targets(pos: pd.Series, cal: pd.DatetimeIndex,
                     end_decision: pd.Timestamp) -> pd.Series:
    """Keep rule values for decisions <= end_decision; carry the last
    target through the final mark day (no phantom exit)."""
    return (pos.where(cal <= end_decision, np.nan)
            .ffill().fillna(0.0))


# ------------------------------------------------------------------- sim --

def sim_daily(px_ret: pd.Series, pos_target: pd.Series,
              cost_per_unit: float = COST,
              turnover: pd.Series | None = None,
              extra_cols: dict | None = None) -> pd.DataFrame:
    """Daily close-fill sim on an arbitrary daily-return underlying.

    pos_target[j] = position decided at close of day j.
    held[j]      = pos_target[j-1] earns px_ret[j] (close j-1 -> j).
    cost[j]      = cost_per_unit * |held[j]-held[j-1]| — charged on the
                   first earnings day of the new position (lab
                   convention). For baskets pass `turnover` = sum_i |dw_i|
                   already aligned to the earnings day.
    """
    idx = px_ret.index
    pt = pos_target.reindex(idx).fillna(0.0)
    held = pt.shift(1).fillna(0.0)
    if turnover is None:
        dpt = pt.diff().abs()
        dpt.iloc[0] = abs(pt.iloc[0]) if len(pt) else 0.0
        to = dpt.shift(1).fillna(0.0)
    else:
        to = turnover.reindex(idx).fillna(0.0)
    gross_ret = held * px_ret.fillna(0.0)
    cost_amt = cost_per_unit * to
    net_ret = gross_ret - cost_amt
    eq = (1.0 + net_ret).cumprod()
    led = pd.DataFrame({
        "sent_score": np.nan,
        "target_pos": pt.values,
        "held_pos": held.values,
        "gross_ret": gross_ret.values,
        "cost": cost_amt.values,
        "net_ret": net_ret.values,
        "turnover": to.values,
        "eq": eq.values,
        "exposed": (held.abs() > 0).astype(int).values,
    }, index=idx)
    if extra_cols:
        for k, v in extra_cols.items():
            led[k] = v
    return led


def sim_next_open(px: pd.DataFrame, pos_target: pd.Series,
                  cost_per_unit: float = COST) -> pd.DataFrame:
    """Next-open fill sensitivity for index legs.

    pt[t] decided at close t executes at open t+1. Day-j P&L =
    pt[j-2]*overnight(close[j-1]->open[j]) compounded with
    pt[j-1]*intraday(open[j]->close[j]); cost charged on the first
    earnings day (same convention as set_backtest fill='next-open').
    """
    idx = px.index
    pt = pos_target.reindex(idx).fillna(0.0)
    close = px["close"].astype(float)
    opn = px["open"].astype(float)
    ret_oc = opn / close.shift(1) - 1.0      # overnight into day j
    ret_co = close / opn - 1.0               # intraday day j
    p_old = pt.shift(2).fillna(0.0)          # pos earning overnight j
    p_new = pt.shift(1).fillna(0.0)          # pos earning intraday j
    day_factor = ((1 + p_old * ret_oc.fillna(0.0))
                  * (1 + p_new * ret_co.fillna(0.0)))
    dpt = pt.diff().abs()
    if len(pt):
        dpt.iloc[0] = abs(pt.iloc[0])
    # cost on first earnings day: decision delta at close j-1 costs day j
    cost_day = cost_per_unit * dpt.shift(1).fillna(0.0)
    net = day_factor - 1.0 - cost_day
    eq = (1.0 + net).cumprod()
    led = pd.DataFrame({
        "target_pos": pt.values,
        "held_pos": p_new.values, "net_ret": net.values,
        "turnover": dpt.values, "cost": cost_day.values,
        "eq": eq.values,
        "exposed": (p_new.abs() > 0).astype(int).values,
    }, index=idx)
    return led


def oracle_timing(px_ret: pd.Series, side: str,
                  cost_per_unit: float = COST) -> pd.Series:
    """Perfect-foresight timing bound on the same underlying+costs.

    side='lf': long only on days whose NEXT close-close return > 0.
    side='ls': sign(next-day return) every day.
    Position target at close j uses ret[j+1] knowledge — pure bound.
    Routed through sim_daily so cost/timing conventions match exactly.
    """
    fwd = px_ret.shift(-1)                    # ret[j+1] as seen at close j
    if side == "lf":
        op = (fwd > 0).astype(float)
    else:
        op = np.sign(fwd.fillna(0.0))
    op = op.fillna(0.0)
    led = sim_daily(px_ret, op, cost_per_unit=cost_per_unit)
    return led["eq"]


# ---------------------------------------------------------------- basket --

def load_pit_members(data_dir: Path) -> pd.DataFrame:
    df = pd.read_csv(data_dir / "set_constituents_pit.csv", dtype=str)
    df = df[df["index"] == "SET50"].copy()
    df["valid_from"] = pd.to_datetime(df["valid_from"])
    df["valid_to"] = pd.to_datetime(df["valid_to"])
    return df


def members_on_days(members: pd.DataFrame,
                    days: pd.DatetimeIndex) -> dict:
    """{date: [symbols]} for SET50 PIT membership."""
    out = {}
    vf = members["valid_from"].to_numpy()
    vt = members["valid_to"].to_numpy()
    syms = members["symbol"].to_numpy()
    for d in days:
        m = (vf <= np.datetime64(d)) & (vt >= np.datetime64(d))
        out[d] = sorted(set(syms[m]))
    return out


def load_tr_panels(data_dir: Path, symbols: list[str],
                   cal: pd.DatetimeIndex) -> tuple[pd.DataFrame,
                                                    pd.DataFrame]:
    """TR-return panel + turnover panel for the given symbols, reindexed
    to cal. ret uses each symbol's own tr_close pct_change mapped onto
    cal days (NaN when the symbol has no bar that day -> excluded from
    EW, no fabricated carry). turnover = close*volume THB."""
    sub = data_dir / "set_pit_stocks_tr"
    rets, tvs = {}, {}
    for sym in symbols:
        f = sub / f"{sym}.csv"
        if not f.exists():
            continue
        df = (pd.read_csv(f, parse_dates=["date"])
              .set_index("date").sort_index())
        df = df[~df.index.duplicated(keep="last")]
        tr = pd.to_numeric(df["tr_close"], errors="coerce")
        rets[sym] = tr.pct_change().reindex(cal)
        tv = (pd.to_numeric(df["close"], errors="coerce")
              * pd.to_numeric(df["volume"], errors="coerce"))
        tvs[sym] = tv.reindex(cal)
    return pd.DataFrame(rets), pd.DataFrame(tvs)


def basket_series(members_on: dict, ret_panel: pd.DataFrame,
                  tv_panel: pd.DataFrame, cal: pd.DatetimeIndex,
                  gross_pos: pd.Series
                  ) -> tuple[pd.Series, pd.Series, pd.Series]:
    """EW basket daily returns + held-weight turnover + eligibility.

    For return day d (= cal[j]): the held basket was decided at close of
    dec_d = cal[j-1]. Eligible names = PIT members on dec_d with a valid
    TR return on day d and liquidity gate passed at dec_d. gross_pos[t]
    is the scalar gross exposure decided at close t.

    Returns (basket_ret, turnover, n_eligible) indexed by cal:
      basket_ret[d]  = EW mean TR return of eligible names on day d
                       (fully-invested benchmark leg; 0 when none)
      turnover[d]    = sum_i |w_i(d) - w_i(d-1)| where w(d) are the
                       weights held during day d (decided at dec_d) —
                       already aligned to the earnings day, ready for
                       cost = COST * turnover.
      n_eligible[d]  = count of eligible names for day d.
    """
    liq = (tv_panel.rolling(TURNOVER_WIN, min_periods=TURNOVER_MIN_PERIODS)
           .median())
    liq_ok = liq.ge(LIQUIDITY_FLOOR_THB)
    allcols = ret_panel.columns
    basket_ret = pd.Series(0.0, index=cal)
    turnover = pd.Series(0.0, index=cal)
    n_elig = pd.Series(0, index=cal)
    prev_w = pd.Series(0.0, index=allcols)
    gp = gross_pos.reindex(cal).fillna(0.0)
    for j, d in enumerate(cal):
        dec_d = cal[j - 1] if j > 0 else None
        elig = []
        if dec_d is not None:
            syms = members_on.get(dec_d, [])
            for s in syms:
                if s not in ret_panel.columns:
                    continue
                rv = ret_panel.at[d, s]
                lv = liq_ok.at[dec_d, s] if s in liq_ok.columns else False
                if pd.notna(rv) and bool(lv):
                    elig.append(s)
        n_elig[d] = len(elig)
        if elig:
            basket_ret[d] = float(
                ret_panel.loc[d, elig].astype(float).mean())
        e = float(gp.get(dec_d, 0.0)) if dec_d is not None else 0.0
        w = (pd.Series(e / len(elig), index=elig)
             if elig and e != 0.0 else pd.Series(dtype=float))
        w_full = w.reindex(allcols).fillna(0.0)
        turnover[d] = float((w_full - prev_w).abs().sum())
        prev_w = w_full
    return basket_ret, turnover, n_elig


# ------------------------------------------------------------- reporting --

def per_year(led: pd.DataFrame) -> dict:
    """Annual return % from compounded daily net returns (index = date)."""
    out = {}
    if led.empty:
        return out
    tmp = led.copy()
    tmp["year"] = tmp.index.year
    for y, g in tmp.groupby("year"):
        out[str(y)] = round(float(((1 + g["net_ret"]).prod() - 1)
                                  * 100), 2)
    return out


def is_oos_metrics(led: pd.DataFrame) -> dict:
    """IS = marks < OOS_SPLIT; OOS = >= OOS_SPLIT (on ledger index)."""
    out = {}
    for tag, m in (("is", led[led.index < pd.Timestamp(OOS_SPLIT)]),
                   ("oos", led[led.index >= pd.Timestamp(OOS_SPLIT)])):
        if len(m) < 2:
            continue
        eq = m["eq"]
        rets = np.log(eq).diff().dropna()
        yrs = max((eq.index[-1] - eq.index[0]).days / 365.25, 1e-9)
        tot = float(eq.iloc[-1] / eq.iloc[0] - 1)
        out[tag] = {
            "window": [str(eq.index[0].date()), str(eq.index[-1].date())],
            "total_ret_pct": round(tot * 100, 2),
            "sharpe": round(float(rets.mean() / rets.std()
                                  * np.sqrt(252)), 3)
            if rets.std() > 0 else None,
            "maxdd_pct": round(float((eq / eq.cummax() - 1).min())
                               * 100, 2),
        }
    return out


def _metrics(eq: pd.Series, bench_eq=None, cost_paid=0.0, extra=None):
    """Standard metric block on an equity curve indexed by date."""
    eq = eq.dropna()
    if len(eq) < 2:
        return {"n_days": int(len(eq))}
    rets = np.log(eq).diff().dropna()
    yrs = max((eq.index[-1] - eq.index[0]).days / 365.25, 1e-9)
    tot = float(eq.iloc[-1] / eq.iloc[0] - 1)
    cagr = (1 + tot) ** (1 / yrs) - 1
    sharpe = (rets.mean() / rets.std() * np.sqrt(252)
              if rets.std() > 0 else np.nan)
    dd = float((eq / eq.cummax() - 1).min())
    out = {
        "window": [str(eq.index[0].date()), str(eq.index[-1].date())],
        "years": round(yrs, 2),
        "total_ret_pct": round(tot * 100, 2),
        "cagr_pct": round(cagr * 100, 2),
        "sharpe": round(float(sharpe), 3) if np.isfinite(sharpe) else None,
        "maxdd_pct": round(dd * 100, 2),
        "ann_vol_pct": round(float(rets.std() * np.sqrt(252)) * 100, 2)
        if rets.std() > 0 else None,
        "cost_paid_pct_of_book": round(cost_paid * 100, 3),
        "n_days": int(len(eq)),
    }
    if bench_eq is not None:
        b = bench_eq.dropna()
        btot = float(b.iloc[-1] / b.iloc[0] - 1)
        byr = max((b.index[-1] - b.index[0]).days / 365.25, 1e-9)
        out["benchmark"] = {
            "id": "buy-hold-same-window",
            "window": [str(b.index[0].date()), str(b.index[-1].date())],
            "total_ret_pct": round(btot * 100, 2),
            "cagr_pct": round(((1 + btot) ** (1 / byr) - 1) * 100, 2),
            "maxdd_pct": round(float((b / b.cummax() - 1).min()) * 100, 2),
        }
        out["excess_total_vs_benchmark_pp"] = round((tot - btot) * 100, 2)
    if extra:
        out.update(extra)
    return out


# ------------------------------------------------------------------ main --

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", required=True, type=Path,
                    help="gold-lab data dir (shared tier or live checkout)")
    ap.add_argument("--out", required=True, type=Path,
                    help="artifact dir for results + ledgers")
    args = ap.parse_args()
    data_dir = args.data.expanduser()
    out = args.out.expanduser()
    ledgers_dir = out / "ledgers"
    ledgers_dir.mkdir(parents=True, exist_ok=True)

    sent_raw = load_sentiment_hist(data_dir)
    sent_meta = {
        "file": "news_sentiment_set_hist.csv",
        "start": str(sent_raw.index.min().date()),
        "end": str(sent_raw.index.max().date()),
        "n_rows": int(len(sent_raw)),
        "note": ("GDELT timeline-tone construct; NOT the live "
                 "Google-News+lexicon/llm scorer (news_sentiment_set.csv / "
                 "_lexicon.csv have ~20 covered days only — forward "
                 "accumulation is the live-construct re-test path, per "
                 "OPS-2456 construct-seam caveat)"),
    }

    # trading calendar + window bounds
    set_df = pd.read_csv(data_dir / "set.csv", parse_dates=["date"])
    set_df = (set_df.set_index("date").sort_index()
              .pipe(lambda d: d[~d.index.duplicated(keep="last")]))
    full_cal = set_df.index
    sent_max = sent_raw.index.max()
    after = full_cal[full_cal > sent_max]
    if len(after) < 2:
        raise SystemExit("insufficient trading days after sentiment end")
    end_decision = after[1]          # last decision w/ fresh hist row
    end_px = full_cal[full_cal > end_decision][0]   # final mark day

    results = {"cells": {}, "diagnostics": {}, "meta": {
        "generated_at": datetime.now(timezone.utc).isoformat(
            timespec="seconds"),
        "card": CARD, "strategy_id": STRATEGY_ID,
        "strategy_name": STRATEGY_NAME,
        "wave": WAVE, "horizon": HORIZON, "asset_class": ASSET_CLASS,
        "definition_hash": definition_hash(),
        "registered": REGISTERED,
        "sentiment": sent_meta,
        "end_decision": str(end_decision.date()),
        "final_mark": str(end_px.date()),
        "cost_per_side": COST,
        "floor": SENT_FLOOR,
        "scored_variants_total": 21,
        "canonical_cell": CANONICAL_CELL,
    }}

    # ---- index legs ----
    for fn in INDEX_UNDERLYINGS:
        p = data_dir / fn
        if not p.exists():
            continue
        df = pd.read_csv(p, parse_dates=["date"])
        df = (df.set_index("date").sort_index()
              .pipe(lambda d: d[~d.index.duplicated(keep="last")]))
        px = df["close"].astype(float)
        opn = (df["open"].astype(float)
               if "open" in df.columns else None)
        cal_all = px.index[(px.index >= pd.Timestamp("2021-01-01"))
                           & (px.index <= end_px)]
        sent_al_all = align_sentiment(sent_raw, cal_all)
        cov_start = cal_all[sent_al_all.notna()][0]
        cal_u = cal_all[cal_all >= cov_start]
        px_u = px.reindex(cal_u)
        ret = px_u.pct_change()
        sent_al = sent_al_all.reindex(cal_u)
        bench_px = px_u / px_u.iloc[0]
        bench_eq = bench_px.rename("eq")
        short = fn.replace(".csv", "")
        for arm in ARMS:
            pos_rule = position_from_signal(sent_al, arm)
            pt = truncate_targets(pos_rule, cal_u, end_decision)
            led = sim_daily(ret, pt,
                            extra_cols={"sent_score": sent_al.values})
            cell = f"{arm}@{short}"
            side = "lf" if arm.endswith("lf") else "ls"
            oeq = oracle_timing(ret, side)
            m = _metrics(led["eq"], bench_eq=bench_eq,
                         cost_paid=float(led["cost"].sum()))
            m.update({
                "arm": arm, "underlying": fn, "kind": "index",
                "fill": "close",
                "exposure_pct": round(float(led["held_pos"].abs().mean()
                                            * 100), 1),
                "total_turnover": round(float(led["turnover"].sum()), 2),
                "n_position_changes": int(
                    (led["target_pos"].diff().abs() > 0).sum()),
                "trigger_days": int((led["target_pos"] != 0).sum()),
                "per_year_pct": per_year(led),
                "is_oos": is_oos_metrics(led),
                "oracle_timing_bound": {
                    "total_ret_pct": round(float(
                        oeq.iloc[-1] / oeq.iloc[0] - 1) * 100, 2),
                    "note": ("perfect-foresight timing on same "
                             "underlying+costs; upper bound, not "
                             "tradeable"),
                },
            })
            results["cells"][cell] = m
            led.reset_index().rename(
                columns={"index": "date"}).to_csv(
                ledgers_dir / f"ledger_{cell}.csv", index=False)

            if fn == "set.csv":
                # next-open fill sensitivity
                if opn is not None:
                    opn_u = (opn.reindex(cal_u).ffill()
                             .fillna(px_u))
                    px_df_u = pd.DataFrame({"close": px_u,
                                            "open": opn_u})
                    led_no = sim_next_open(px_df_u, pt)
                    m_no = _metrics(
                        led_no["eq"], bench_eq=bench_eq,
                        cost_paid=float(led_no["cost"].sum()))
                    m_no.update({
                        "arm": arm, "underlying": "set.csv",
                        "kind": "index", "fill": "next-open",
                        "exposure_pct": round(float(
                            led_no["held_pos"].abs().mean() * 100), 1),
                        "per_year_pct": per_year(led_no),
                        "is_oos": is_oos_metrics(led_no),
                    })
                    results["cells"][f"{arm}@set_nextopen"] = m_no
                if arm == "rev-ls":
                    for fl in (0.05, 0.20):
                        pos_f = position_from_signal(sent_al, arm,
                                                     floor=fl)
                        pt_f = truncate_targets(pos_f, cal_u,
                                                end_decision)
                        led_f = sim_daily(ret, pt_f,
                                          extra_cols={
                                              "sent_score":
                                              sent_al.values})
                        m_f = _metrics(
                            led_f["eq"], bench_eq=bench_eq,
                            cost_paid=float(led_f["cost"].sum()))
                        m_f.update({
                            "arm": arm, "underlying": "set.csv",
                            "kind": "index", "fill": "close",
                            "floor": fl,
                            "per_year_pct": per_year(led_f),
                            "is_oos": is_oos_metrics(led_f),
                        })
                        results["cells"][f"rev-ls@set_floor{fl}"] = m_f
                    led_c = sim_daily(ret, pt, cost_per_unit=COST_X2,
                                      extra_cols={
                                          "sent_score": sent_al.values})
                    m_c = _metrics(
                        led_c["eq"], bench_eq=bench_eq,
                        cost_paid=float(led_c["cost"].sum()))
                    m_c.update({
                        "arm": arm, "underlying": "set.csv",
                        "kind": "index", "fill": "close",
                        "floor": SENT_FLOOR, "cost_per_side": COST_X2,
                        "per_year_pct": per_year(led_c),
                        "is_oos": is_oos_metrics(led_c),
                    })
                    results["cells"]["rev-ls@set_costx2"] = m_c

    # ---- basket leg (SET50 PIT EW) ----
    members = load_pit_members(data_dir)
    have = {f.stem for f in
            (data_dir / "set_pit_stocks_tr").glob("*.csv")}
    syms = sorted(set(members["symbol"]) & have)
    results["meta"]["basket"] = {
        "universe": "SET50-PIT-EW",
        "pit_symbols_ever": int(members["symbol"].nunique()),
        "symbols_with_panels": len(syms),
        "liquidity_gate": (f"trailing {TURNOVER_WIN}d median turnover "
                           f">= {LIQUIDITY_FLOOR_THB/1e6:.0f}M THB/day "
                           f"(min {TURNOVER_MIN_PERIODS} obs)"),
        "price_col": "tr_close (total return)",
    }
    if syms:
        # basket calendar = set.csv trading days in window (same as the
        # set.csv leg calendar for consistency)
        set_cal = pd.read_csv(data_dir / "set.csv",
                              parse_dates=["date"]).set_index("date")
        set_cal = set_cal[~set_cal.index.duplicated(keep="last")]
        bcal_all = set_cal.index[(set_cal.index
                                  >= pd.Timestamp("2021-01-01"))
                                 & (set_cal.index <= end_px)]
        sent_al_b_all = align_sentiment(sent_raw, bcal_all)
        cov_b = bcal_all[sent_al_b_all.notna()][0]
        bcal = bcal_all[bcal_all >= cov_b]
        ret_panel, tv_panel = load_tr_panels(data_dir, syms, bcal)
        mem_on = members_on_days(members, bcal)

        # benchmark: always-invested EW basket paying churn costs
        gp_bench = pd.Series(1.0, index=bcal)
        b_ret_b, b_to_b, _ = basket_series(mem_on, ret_panel, tv_panel,
                                           bcal, gp_bench)
        bench_basket_net = b_ret_b - COST * b_to_b
        bench_basket_eq = (1 + bench_basket_net).cumprod()

        for arm in BASKET_ARMS:
            sent_al_s = align_sentiment(sent_raw, bcal)
            pos_sig = position_from_signal(sent_al_s, arm)
            gp = truncate_targets(pos_sig, bcal, end_decision)
            b_ret, b_to, b_n = basket_series(mem_on, ret_panel,
                                             tv_panel, bcal, gp)
            e_held = gp.shift(1).fillna(0.0)   # exposure earning day d
            gross = e_held * b_ret
            net = gross - COST * b_to
            eq = (1 + net).cumprod()
            led = pd.DataFrame({
                "sent_score": sent_al_s.values,
                "target_pos": gp.values,
                "held_pos": e_held.values,
                "gross_ret": gross.values,
                "cost": (COST * b_to).values,
                "net_ret": net.values,
                "turnover": b_to.values,
                "eq": eq.values,
                "exposed": (e_held.abs() > 0).astype(int).values,
                "n_eligible": b_n.values,
            }, index=bcal)
            bench_eq_b = bench_basket_eq.reindex(led.index)
            bench_eq_b = bench_eq_b / bench_eq_b.iloc[0]
            cell = f"{arm}@set50-pit-ew"
            m = _metrics(led["eq"], bench_eq=bench_eq_b,
                         cost_paid=float(led["cost"].sum()))
            # oracle bound: both basket arms are long-flat -> long-only
            # perfect-foresight timing on the basket return series
            op_or = (b_ret.shift(-1) > 0).astype(float)
            op_or = op_or.fillna(0.0)
            o_held = op_or.shift(1).fillna(0.0)
            o_to = op_or.diff().abs().shift(1).fillna(0.0)
            o_net = o_held * b_ret - COST * o_to
            o_eq = (1 + o_net).cumprod()
            m.update({
                "arm": arm, "underlying": "set50-pit-ew",
                "kind": "basket", "fill": "close",
                "exposure_pct": round(float(e_held.abs().mean()
                                            * 100), 1),
                "total_turnover": round(float(b_to.sum()), 2),
                "n_position_changes": int(
                    (led["target_pos"].diff().abs() > 0).sum()),
                "trigger_days": int((led["target_pos"] != 0).sum()),
                "mean_eligible_names": round(float(b_n.mean()), 1),
                "min_eligible_names": int(b_n.min()),
                "per_year_pct": per_year(led),
                "is_oos": is_oos_metrics(led),
                "oracle_timing_bound": {
                    "total_ret_pct": round(float(
                        o_eq.iloc[-1] / o_eq.iloc[0] - 1) * 100, 2),
                    "note": ("perfect-foresight EW-basket timing bound; "
                             "membership churn approximated"),
                },
            })
            results["cells"][cell] = m
            led.reset_index().rename(
                columns={"index": "date"}).to_csv(
                ledgers_dir / f"ledger_{cell}.csv", index=False)
    else:
        results["meta"]["basket"]["error"] = "no stock panels found"

    # ---- raw signal diagnostics (not scored variants) ----
    diag = {}
    px_set = pd.read_csv(data_dir / "set.csv", parse_dates=["date"])
    px_set = (px_set.set_index("date")["close"].astype(float)
              .sort_index())
    px_set = px_set[~px_set.index.duplicated(keep="last")]
    cal_d = px_set.index[(px_set.index >= pd.Timestamp("2021-01-01"))
                         & (px_set.index <= end_px)]
    sent_al_d = align_sentiment(sent_raw, cal_d)
    px_d = px_set.reindex(cal_d)
    fwd1 = px_d.pct_change().shift(-1)
    fwd5 = (px_d / px_d.shift(5) - 1).shift(-5)
    df_d = pd.DataFrame({"s": sent_al_d, "f1": fwd1, "f5": fwd5})
    cov = df_d[df_d["s"].notna() & df_d["f1"].notna()]
    trig = cov[cov["s"].abs() >= SENT_FLOOR]
    diag["covered_decision_days"] = int(len(cov))
    diag["trigger_days_abs_floor"] = int(len(trig))
    diag["ic_pearson_sent_fwd1"] = round(float(cov["s"].corr(cov["f1"])),
                                         4)
    diag["ic_spearman_sent_fwd1"] = round(
        float(cov["s"].corr(cov["f1"], method="spearman")), 4)
    for tag, sub in (("bullish", trig[trig["s"] >= SENT_FLOOR]),
                     ("bearish", trig[trig["s"] <= -SENT_FLOOR])):
        diag[f"fwd1_{tag}"] = {
            "n": int(len(sub)),
            "mean_pct": round(float(sub["f1"].mean() * 100), 3),
            "median_pct": round(float(sub["f1"].median() * 100), 3),
            "fwd5_mean_pct": round(float(sub["f5"].mean() * 100), 3),
        }
    rest = cov[cov["s"].abs() < SENT_FLOOR]
    diag["fwd1_rest"] = {
        "n": int(len(rest)),
        "mean_pct": round(float(rest["f1"].mean() * 100), 3),
        "median_pct": round(float(rest["f1"].median() * 100), 3),
    }
    s_cov = sent_raw.loc[cov.index.min():cov.index.max()]
    rho = float(np.clip(s_cov.autocorr(1), 0, 0.95)) \
        if len(s_cov) >= 3 else 0.0
    diag["sent_lag1_autocorr"] = round(rho, 4)
    diag["n_eff_days"] = round(float(len(cov) * (1 - rho) / (1 + rho)), 1)
    results["diagnostics"]["set_index_signal"] = diag

    (out / "results.json").write_text(json.dumps(results, indent=1) + "\n")
    print(json.dumps({"cells": len(results["cells"]),
                      "out": str(out / "results.json")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
