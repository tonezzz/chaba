#!/usr/bin/env python3
"""SET sector-mom12 regime6m + global-timing overlay paper ledger —
card set-timing-overlay-variant-bovespa-msci-928c46 (2026-12-14),
follow-on to OPS-2426 (global-indexes) / OPS-2427 (global-markets
wave-2).

Base: identical rules to live/set_sector_paper.py --regime6m —
fine-level SET sector (industry-group) mom12 top-tercile EW, flat
months when SET trailing-6m return <= 0, 0.15% x |dw| cost at each
monthly rebalance, mark-only sector-level weights.

Overlay (ONE pre-registered rule, no parameter search):
  at each month-end rebalance date d, the global composite =
  equal-weight mean of the daily simple returns of the wave-2 Phase-D
  joint survivors {bovespa, msci_em, ftse} over the trailing 21
  SET-calendar days ending at d. Each predictor series is converted
  to daily returns on its own calendar, then ffilled (<=5d) onto the
  SET calendar — the same alignment convention as
  research/global_markets_wave2.py, so X[t] is the latest predictor
  bar dated <= t (all three close after SET's close and before the
  next SET open — the post-SET-close overnight-info channel).
  invest_overlay = regime_up AND composite_21d > 0  — i.e. the global
  composite is a CONFIRMATION filter on the existing regime6m gate:
  a non-positive composite vetoes the month (flat), it can never
  resurrect a regime-down month. If the composite is NaN (predictor
  history not yet covering the window) the overlay does not veto —
  the row falls back to base behavior and overlay_veto=0.

Why monthly and not daily: the predictors' edge is next-day (~38-43bps
sign edge, hit ~57%), far below what daily in/out switching at 0.15%
per side could survive; the reports themselves nominate these series
as overlay/confirmation inputs, not standalone timing signals. This
ledger therefore tests whether the survivors add regime information
at the strategy's own monthly horizon. Forward OOS is the real test;
the in-sample comparison below is honest about that.

Benchmarks carried in every row: SET buy-hold (bench_eq), the
UN-OVERLAID base equity (base_eq — regime6m alone), and EW-all-PIT
(ew_eq). The question the ledger answers is overlay vs its own base.

Predictor CSVs (data/{bovespa,msci_em,ftse}.csv) are produced by
live/fetch_global_indexes_wave2.py — the refresh job chains
`--only bovespa,msci_em,ftse` before running this script.

Run (on tony-dell):
  .venv/bin/python live/set_timing_overlay_paper.py --from 2007-01-01 \
      --tag global-overlay
  .venv/bin/python live/set_timing_overlay_paper.py --from 2026-12-14 \
      --tag global-overlay-oos     # forward-only rows
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "live"))
sys.path.insert(0, str(ROOT / "research"))
import set_sector_rotation as sr       # noqa: E402
import set_sector_paper as ssp         # noqa: E402

COST = ssp.COST
FFILL_LIMIT = 5        # calendar days, wave2 convention
OVERLAY_WIN = 21       # trailing SET-calendar days (~1 month)
DEFAULT_SERIES = ["bovespa", "msci_em", "ftse"]


def load_predictor(data, name, cal):
    """Daily simple returns of `name` ffilled onto the SET calendar."""
    p = data / f"{name}.csv"
    if not p.exists():
        return None
    df = pd.read_csv(p, parse_dates=["date"])
    if "close" not in df.columns or df.empty:
        return None
    s = pd.Series(pd.to_numeric(df["close"], errors="coerce").values,
                  index=pd.DatetimeIndex(df["date"])).sort_index()
    s = s[~s.index.duplicated(keep="last")]
    px = s.reindex(cal).ffill(limit=FFILL_LIMIT)
    return px.pct_change()


def composite_signal(data, cal, series):
    """Mean daily return across predictor series on the SET calendar,
    then trailing OVERLAY_WIN-day mean ending at each cal date.
    Returns (signal, loaded_series)."""
    rets, used = [], []
    for name in series:
        r = load_predictor(data, name, cal)
        if r is not None:
            rets.append(r)
            used.append(name)
    if not rets:
        return pd.Series(np.nan, index=cal), []
    comp = pd.concat(rets, axis=1).mean(axis=1)
    sig = comp.rolling(OVERLAY_WIN, min_periods=1).mean()
    return sig, used


def run(G, ew_all, bench, me, start, end, overlay, score_lookback=12,
        regime6m=True):
    """Monthly ledger rows: base (regime6m) vs base+global overlay.

    Four equity curves accumulated in one pass: eq (overlay), base_eq
    (un-overlaid regime6m base), bench_eq (SET buy-hold), ew_eq
    (EW-all-PIT)."""
    cal = bench.index
    sig = overlay.reindex(cal) if overlay is not None else None
    mkt_me = pd.Series(
        [float(bench.loc[d] / bench.loc[me[i - 1]] - 1)
         if i > 0 else np.nan for i, d in enumerate(me)],
        index=me)
    mkt_mom6 = (1 + mkt_me.fillna(0)).rolling(6).apply(
        np.prod, raw=True) - 1
    eq = base_eq = bench_eq = eweq = 1.0
    prev_w = {}
    prev_bw = {}
    rows = []
    for k in range(len(me) - 1):
        d, dn = me[k], me[k + 1]
        if d < pd.Timestamp(start) or d > pd.Timestamp(end):
            continue
        sig_g = sr.momentum(G, d, score_lookback)
        top = ssp.tercile_top(sig_g) if sig_g is not None else []
        regime_up = bool(mkt_mom6.get(d, np.nan) > 0)
        base_invest = bool(top) and (regime_up or not regime6m)
        comp = float(sig.get(d, np.nan)) if sig is not None else np.nan
        veto = bool(np.isfinite(comp) and comp <= 0)
        invest = base_invest and not veto
        # overlay book
        w = {g: 1.0 / len(top) for g in top} if invest else {}
        to = sum(abs(w.get(g, 0.0) - prev_w.get(g, 0.0))
                 for g in set(w) | set(prev_w))
        eq *= 1 - COST * to
        prev_w = w
        # base book (same loop, own weights/cost)
        bw = {g: 1.0 / len(top) for g in top} if base_invest else {}
        bto = sum(abs(bw.get(g, 0.0) - prev_bw.get(g, 0.0))
                  for g in set(bw) | set(prev_bw))
        base_eq *= 1 - COST * bto
        prev_bw = bw
        # realized next-month group returns (known at dn)
        nxt = G.loc[dn]
        vals = [nxt[g] for g in top if np.isfinite(nxt.get(g, np.nan))]
        port_r = float(np.mean(vals)) if invest and vals else 0.0
        eq *= 1 + port_r
        br = float(np.mean(vals)) if base_invest and vals else 0.0
        base_eq *= 1 + br
        bench_eq *= 1 + float(bench.loc[dn] / bench.loc[d] - 1)
        ewv = ew_all.get(dn, np.nan)
        eweq *= 1 + (float(ewv) if np.isfinite(ewv) else 0.0)
        rows.append(dict(
            date=str(d.date()), earn_month=str(dn.date()),
            regime_up=int(regime_up), base_invested=int(base_invest),
            overlay_veto=int(veto), invested=int(invest),
            comp_21d=round(comp, 6) if np.isfinite(comp) else "",
            n_groups=len(top), groups="|".join(top),
            port_ret_mo=round(port_r, 6),
            base_ret_mo=round(br, 6),
            turnover=round(to, 4), base_turnover=round(bto, 4),
            eq=round(eq, 6), base_eq=round(base_eq, 6),
            bench_eq=round(bench_eq, 6), ew_eq=round(eweq, 6)))
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--stocks", default="set_pit_stocks")
    ap.add_argument("--sectors", default="set_pit_sectors.csv")
    ap.add_argument("--from", dest="start", default="2007-01-01")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--score", type=int, default=12)
    ap.add_argument("--series", default=",".join(DEFAULT_SERIES),
                    help="comma-separated predictor CSV stems under "
                         "--data (default: bovespa,msci_em,ftse)")
    ap.add_argument("--tag", default="global-overlay")
    ap.add_argument("--out", default=str(Path.home() / "set-eval"
                                          / "paper"))
    a = ap.parse_args()
    data = Path(a.data)

    sectors = {}
    sec_file = data / a.sectors
    if not sec_file.exists():
        sys.exit(f"missing {sec_file} — run live/fetch_set_sectors.py")
    for _, r in pd.read_csv(sec_file).iterrows():
        sectors[r["symbol"]] = {"sector": r["sector"],
                                "industry": r["industry"]}

    uni = sr.load_symbols(data, a.stocks)
    want = set(uni) | set(sectors)
    P, L, bench, cal = sr.load_prices(data, a.stocks, want)
    me = sr.month_ends(cal)
    me = me[me >= pd.Timestamp("2005-01-01")]
    if a.end:
        me = me[me <= pd.Timestamp(a.end)]
    G, cnt, R = sr.build_group_returns(
        P, L, uni, sectors, "sector", me, 2)
    ew_all = sr.ew_all_monthly(R, uni, me)

    series = [s.strip() for s in a.series.split(",") if s.strip()]
    overlay, used = composite_signal(data, cal, series)
    missing = [s for s in series if s not in used]

    led = run(G, ew_all, bench, me, a.start,
              a.end or str(me[-1].date()),
              overlay=overlay, score_lookback=a.score, regime6m=True)
    if led.empty:
        print(json.dumps({"tag": a.tag, "note": "no rows"}))
        return
    OUT = Path(a.out)
    OUT.mkdir(parents=True, exist_ok=True)
    suffix = f"{a.tag}_mom{a.score}_regime6m_global"
    led.to_csv(OUT / f"ledger_sector_{suffix}.csv", index=False)

    def stats(eqcol):
        eqs = led[eqcol].astype(float)
        dr = eqs.pct_change().dropna()
        yrs = (pd.Timestamp(led["earn_month"].iloc[-1])
               - pd.Timestamp(led["date"].iloc[0])).days / 365.25
        return {
            "total_ret_pct": round((eqs.iloc[-1] - 1) * 100, 2),
            "cagr_pct": round((eqs.iloc[-1] ** (1 / yrs) - 1) * 100, 2)
            if yrs else None,
            "sharpe": round(float(dr.mean() / dr.std() * np.sqrt(12)), 2)
            if len(dr) > 2 and dr.std() else None,
            "maxdd_pct": round(
                float((eqs / eqs.cummax() - 1).min()) * 100, 2),
        }

    s = {
        "strategy": "fine-sector mom%d top-tercile EW, mark-only "
                    "sector-level weights; regime6m gate + global "
                    "composite confirmation overlay" % a.score,
        "base_rule": "set_sector_paper.py --regime6m (un-overlaid)",
        "overlay_rule": {
            "rule": "invest = regime_up AND comp_21d > 0; comp_21d = "
                    "trailing-21d mean of EW mean daily return of "
                    "%s on SET calendar (ffill<=%dd)" % (
                        "+".join(series), FFILL_LIMIT),
            "series_used": used, "series_missing": missing,
            "veto_months": int(led["overlay_veto"].sum()),
            "veto_rate": round(float(led["overlay_veto"].mean()), 3),
        },
        "cost": COST, "window": [led["date"].iloc[0],
                                 led["earn_month"].iloc[-1]],
        "n_months": int(len(led)),
        "invested_months": int(led["invested"].sum()),
        "overlay_stats": stats("eq"),
        "base_stats": stats("base_eq"),
        "bench_buyhold": stats("bench_eq"),
        "ew_all_pit": stats("ew_eq"),
        "tag": a.tag,
    }
    with open(OUT / f"summary_sector_{suffix}.json", "w") as f:
        json.dump(s, f, indent=2)
    print(json.dumps(s, indent=2))


if __name__ == "__main__":
    main()
