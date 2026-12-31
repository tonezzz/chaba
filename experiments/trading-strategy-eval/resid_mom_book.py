#!/usr/bin/env python3
"""resid_mom_book.py — scored monthly book for set-resid-mom-ls
(OPS-2713 PHASE C, second variant).

Frozen rules (registered in strategy-registry.json BEFORE scoring):
  signal: monthly, trailing-252d sum of sector-beta-stripped residual
    returns (resid = r_i - beta_i * sector_EW_ret, beta = trailing
    252d rolling OLS vs own-sector EW return); cross-sectional rank.
  pick: EW long top-tercile / short bottom-tercile at STOCK level;
    short leg requires SBL+SSF borrow coverage at entry else
    substitute next-best same-tercile name.
  gate: flat book when SET index trailing-6m return <= 0
    (regime6m convention from sector-mom12-ls).
  costs: cost_model_v2 per-side bps on every leg trade (turnover);
    borrow 3.5%/yr calendar-day on outstanding short notional.
    Sensitivities: flat-15bps-side, cost-v2 x2.
  delisting: member with no print >45d is force-sold/covered at last
    print at next rebalance (stale names carry zero weight between
    rebalances — marked at last price).

Mark-only daily NAV on tr_close. Universe = set_pit_stocks_tr
(288 names incl. delisted); sector map = set_pit_sectors.csv current
snapshot (bounded caveat).

Usage:
  python3 experiments/trading-strategy-eval/resid_mom_book.py \
      --data experiments/gold-thb-usd-causality/data \
      --cost-panel data/cost-model-v2/cost_panel.pkl \
      --out docs/reports/trading-strategy-eval/resid-mom-book-2027-01-01
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pairs_screen as ps  # noqa: E402
import pairs_eval as pe  # noqa: E402

BETA_WIN = 252
MOM_WIN = 252
MIN_NAMES = 30
TERCILE = 3
LIVENESS_D = 45
BORROW_ANN = 0.035
REGIME_WIN = 126          # ~6m trading days
_FLAT_BPS = 15.0


def build_signals(ret, sectors):
    """-> (mom DataFrame [date x sym], sector_map dict)."""
    sec_of = {s: sectors.get(s, "UNKNOWN") for s in ret.columns}
    sec_ret = {}
    for sec in sorted(set(sec_of.values())):
        mem = [s for s in ret.columns if sec_of[s] == sec]
        if len(mem) >= 2:
            sec_ret[sec] = ret[mem].mean(axis=1)
    sec_df = pd.DataFrame(sec_ret)
    resid_cols = {}
    for s in ret.columns:
        sec = sec_of.get(s, "UNKNOWN")
        if sec == "UNKNOWN" or sec not in sec_df.columns:
            continue
        r = ret[s]
        g = sec_df[sec]
        both = pd.concat([r, g], axis=1, keys=["r", "g"]).dropna()
        if len(both) < BETA_WIN + 60:
            continue
        beta = both["r"].rolling(BETA_WIN, min_periods=126).cov(
            both["g"]) / both["g"].rolling(BETA_WIN,
                                           min_periods=126).var()
        resid_cols[s] = both["r"] - beta * both["g"]
    resid_panel = pd.DataFrame(resid_cols)
    mom = resid_panel.rolling(MOM_WIN, min_periods=126).sum()
    return mom, sec_of


def simulate_book(px, lut, mom, month_ends, trading_days, set_idx,
                   cost_panel, borrowable, cost_mode="v2",
                   cost_scale=1.0, borrow_ann=BORROW_ANN,
                   start=None, end=None, gross=1.0):
    """Clean monthly EW tercile LS book (shares accounting)."""
    t0 = time.time()
    cp = cost_panel if cost_mode == "v2" else None
    cp_idx = cp.index.values.astype("datetime64[ns]") if cp is not None \
        else None
    cp_cols = set(cp.columns) if cp is not None else set()
    cp_med = cp.median(axis=1) if cp is not None else None
    td64 = np.array([np.datetime64(d) for d in trading_days])

    def cost_frac(sym, day64, notional):
        if cost_mode == "flat":
            return abs(notional) * _FLAT_BPS / 1e4
        if cp is not None and sym in cp_cols:
            i = int(np.searchsorted(cp_idx, day64, "right")) - 1
            if i >= 0:
                v = cp.iloc[i][sym]
                if np.isfinite(v):
                    return abs(notional) * float(v) / 1e4 * cost_scale
        if cp_med is not None:
            j = int(np.searchsorted(cp_idx, day64, "right")) - 1
            if j >= 0:
                v = float(cp_med.iloc[j])
                if np.isfinite(v):
                    return abs(notional) * v / 1e4 * cost_scale
        return abs(notional) * 30.0 / 1e4 * cost_scale

    def last_px(sym, day64):
        d, v = lut[sym]
        i = int(np.searchsorted(d, day64, "right")) - 1
        return (float(v[i]), d[i]) if i >= 0 else (np.nan,
                                                 np.datetime64("NaT"))

    me_set = []
    for d in month_ends:
        i = int(np.searchsorted(td64, np.datetime64(d), "right")) - 1
        if i >= 0:
            me_set.append(trading_days[i])
    me_set = sorted(set(me_set))
    me_set = [d for d in me_set
              if (start is None or d >= pd.Timestamp(start))
              and (end is None or d <= pd.Timestamp(end))]

    set64 = set_idx.index.values.astype("datetime64[ns]")
    setv = set_idx.values.astype(float)

    def regime_ok(day64):
        i1 = int(np.searchsorted(set64, day64, "right")) - 1
        i0 = i1 - REGIME_WIN
        if i0 < 0:
            return True
        p0, p1 = setv[i0], setv[i1]
        if not (np.isfinite(p0) and np.isfinite(p1)) or p0 <= 0:
            return True
        return (p1 / p0 - 1) > 0

    cash = 1.0
    holdings = {}
    nav_rows = []
    ledger = []
    stats = {"n_rebalances": 0, "cost_total": 0.0,
             "borrow_total": 0.0, "turnover_total": 0.0,
             "regime_flat_months": 0, "forced_covers": 0}
    prev_day64 = None

    for day in trading_days:
        if start and day < pd.Timestamp(start):
            continue
        if end and day > pd.Timestamp(end):
            break
        day64 = np.datetime64(day)
        cal_gap = 1.0 if prev_day64 is None else max(
            1.0, float((day64 - prev_day64)
                       / np.timedelta64(1, "D")))

        # mark + borrow
        pos_val = 0.0
        borrow = 0.0
        for s, q in holdings.items():
            px_s, _ = last_px(s, day64)
            if not np.isfinite(px_s):
                continue
            pos_val += q * px_s
            if q < 0:
                borrow += abs(q * px_s) * borrow_ann / 365.0 * cal_gap
        cash -= borrow
        stats["borrow_total"] += borrow
        equity = cash + pos_val

        # rebalance at month-end decision day (close)
        if day in me_set:
            ok = regime_ok(day64)
            hist = mom.loc[:day]
            hist = hist.iloc[-1] if len(hist) else None
            tw = {}
            if ok and hist is not None:
                valid = hist.dropna()
                live = []
                for s in valid.index:
                    _, dl = last_px(s, day64)
                    if np.isfinite(dl) and float(
                            (day64 - dl)
                            / np.timedelta64(1, "D")) <= LIVENESS_D:
                        live.append(s)
                valid = valid.loc[live]
                if len(valid) >= MIN_NAMES * 2:
                    q_hi = valid.quantile(1 - 1 / TERCILE)
                    q_lo = valid.quantile(1 / TERCILE)
                    longs = valid[valid >= q_hi].index.tolist()
                    shorts_all = valid[valid <= q_lo].index.tolist()
                    shorts = [s for s in shorts_all
                              if s in borrowable]
                    if len(shorts) < len(shorts_all):
                        pool = valid[valid <= q_lo].sort_values(
                            ascending=False)
                        for s in pool.index:
                            if len(shorts) >= len(shorts_all):
                                break
                            if s in borrowable and s not in shorts:
                                shorts.append(s)
                    n_l = max(1, len(longs))
                    n_s = max(1, len(shorts))
                    if longs and shorts:
                        for s in longs:
                            tw[s] = tw.get(s, 0.0) + \
                                (gross / 2) / n_l
                        for s in shorts:
                            tw[s] = tw.get(s, 0.0) - \
                                (gross / 2) / n_s
            else:
                stats["regime_flat_months"] += 0 if ok else 1
            # trade to target weights
            names = set(holdings) | set(tw)
            for s in names:
                tgt_w = tw.get(s, 0.0)
                px_s, dl = last_px(s, day64)
                if not np.isfinite(px_s) or px_s <= 0:
                    # stale name: force-close at last print if held
                    if s in holdings:
                        stats["forced_covers"] += 1
                        holdings.pop(s)
                    continue
                cur_w = holdings.get(s, 0.0) * px_s / max(
                    equity, 1e-9)
                dw = tgt_w - cur_w
                if abs(dw) < 1e-7:
                    continue
                notional = dw * equity
                dq = notional / px_s
                c = cost_frac(s, day64, abs(notional))
                cash -= notional + c
                stats["cost_total"] += c
                stats["turnover_total"] += abs(notional)
                holdings[s] = holdings.get(s, 0.0) + dq
                if abs(holdings[s] * px_s) < 1e-9:
                    holdings.pop(s, None)
            stats["n_rebalances"] += 1
            longs_h = sorted(
                (s, round(w, 5)) for s, w in tw.items() if w > 0)
            shorts_h = sorted(
                (s, round(w, 5)) for s, w in tw.items() if w < 0)
            ledger.append({"day": str(day.date()),
                           "earn_month": str(day.date()),
                           "event": "rebalance",
                           "n_long": len(longs_h),
                           "n_short": len(shorts_h),
                           "long_holdings": "|".join(
                               f"{s}:{w}" for s, w in longs_h),
                           "short_holdings": "|".join(
                               f"{s}:{w}" for s, w in shorts_h),
                           "short_notional": round(
                               sum(-w for w in tw.values()
                                   if w < 0), 4),
                           "regime_ok": bool(ok),
                           "equity": round(equity, 6)})

        pos_val = 0.0
        for s, q in holdings.items():
            px_s, _ = last_px(s, day64)
            if np.isfinite(px_s):
                pos_val += q * px_s
        equity = cash + pos_val
        nav_rows.append({"date": day, "equity": equity,
                         "n_pos": len(holdings)})
        prev_day64 = day64

    nav = pd.DataFrame(nav_rows).set_index("date")["equity"]
    stats["elapsed_s"] = round(time.time() - t0, 1)
    return nav, pd.DataFrame(ledger), stats


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=str(
        ROOT / "experiments" / "gold-thb-usd-causality" / "data"))
    ap.add_argument("--cost-panel", default=str(
        ROOT / "data" / "cost-model-v2" / "cost_panel.pkl"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--start", default="2007-01-01")
    ap.add_argument("--end", default=None)
    ap.add_argument("--cost-mode", choices=["v2", "flat"],
                    default="v2")
    ap.add_argument("--cost-scale", type=float, default=1.0)
    ap.add_argument("--gross", type=float, default=1.0)
    a = ap.parse_args()

    data = Path(a.data)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    print("loading ...", flush=True)
    t0 = time.time()
    logp, ret = ps.load_tr_panel(data)
    px, lut = pe._px_lookup(logp)
    sectors = ps.load_sectors(data)
    borrowable = ps.load_borrowable(ROOT)
    cost_panel = pd.read_pickle(a.cost_panel) \
        if a.cost_mode == "v2" else None
    set_idx = pd.read_csv(data / "set.csv", parse_dates=["date"]) \
        .set_index("date")["close"].astype(float)

    print("building residual-momentum signals ...", flush=True)
    mom, sec_of = build_signals(ret, sectors)
    print(f"signals {mom.shape} {time.time()-t0:.0f}s", flush=True)

    all_days = px.index[(px.index >= pd.Timestamp(a.start))]
    if a.end:
        all_days = all_days[all_days <= pd.Timestamp(a.end)]
    trading_days = list(all_days)
    me_labels = list(pd.date_range(all_days[0], all_days[-1],
                                   freq="ME"))

    nav, ledger, stats = simulate_book(
        px, lut, mom, me_labels, trading_days, set_idx, cost_panel,
        borrowable, cost_mode=a.cost_mode, cost_scale=a.cost_scale,
        gross=a.gross, start=a.start, end=a.end)
    tag = f"{a.cost_mode}x{a.cost_scale}"
    nav.to_csv(out / f"nav_resid_mom_ls_{tag}.csv", header=["equity"])
    if len(ledger):
        ledger.to_csv(out / f"ledger_resid_mom_ls_{tag}.csv",
                      index=False)
    m = pe.nav_metrics(nav, set_idx)
    m["sim_stats"] = stats
    m["rules"] = {"mom_win": MOM_WIN, "beta_win": BETA_WIN,
                  "tercile": TERCILE, "gross": a.gross,
                  "regime": "SET mom126>0", "cost_mode": a.cost_mode,
                  "cost_scale": a.cost_scale,
                  "borrow_ann": BORROW_ANN}
    with open(out / f"metrics_resid_mom_ls_{tag}.json", "w") as f:
        json.dump(m, f, indent=1, default=str)
    print(json.dumps(m, indent=1, default=str)[:3000], flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
