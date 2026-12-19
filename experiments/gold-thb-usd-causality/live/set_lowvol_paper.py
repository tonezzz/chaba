#!/usr/bin/env python3
"""SET low-volatility basket — forward paper ledger.

Card lab-lowvol-paper-promotion (OPS-1743), Leg B. Forward evidence for
the ONLY surviving anomaly of lab-set-microstructure-study (OPS-1734):
long bottom-quintile 63d Parkinson-vol names, monthly rebalance, EW,
vs SET50 buy-and-hold. Backtest (PIT 290-name universe, 2001-10 ->
2026-12): +702.7pp excess vs SET50, positive all 3 eras, p_beat=0/500,
survives 50M/100M THB/day liquidity floors.

Rules — IDENTICAL to research/microstructure_factor_study.py by
construction (the factor/sim engine is IMPORTED, not re-implemented):
  score    : -pvol = -Parkinson vol, sqrt(mean(ln(H/L)^2)/(4 ln2))
             over 63 native trading days, min_periods=40, ffilled to
             the SET50 bench calendar
  eligible : TR series listed (first tr_close date <= d) AND live
             (last tr_close date within 45 calendar days) AND finite
             score AND (optional) trailing-63d median turnover >= floor
  pick     : bottom quintile = ceil(0.20 * n_eligible) lowest pvol
  rebalance: month-end close, EW, share-count drift between rebalances
  cost     : 0.35%/side x sum|dw| per rebalance (entry from cash and
             full liquidation count turnover=1.0) — ~0.70% RT
  marks    : tr_close total-return panel; single-day |ret| > 35%
             scrubbed to 0 at load (non-trading gap convention);
             delisted names freeze at last TR price via ffill until
             the next rebalance drops them
  bench    : SET50 index close, same window

Data: data/set_pit_stocks_tr/<T>.csv (built daily by
trading-strategy-eval/build_total_return.py — the job chains it) +
data/set50.csv. Engine: experiments/fdi-sector-impact/research/
microstructure_factor_study.py (imported verbatim).

Ledger: ~/set-eval/paper/ledger_<tag>_lowvolq.csv +
summary_<tag>_lowvolq.json — same convention as set_pit_factor_paper.

Run (on tony-dell exec checkout):
  .venv/bin/python live/set_lowvol_paper.py --from 2026-11-30 --tag oos
  .venv/bin/python live/set_lowvol_paper.py --from 2026-11-30 \
      --tag oos-liq50m --liq-floor 50
  .venv/bin/python live/set_lowvol_paper.py --from 2026-11-30 \
      --tag oos-liq100m --liq-floor 100

--from 2026-11-30: the last month-end before activation whose pick is
fully determined by data <= 2026-11-30 (PIT-clean — identical to the
backtest's last rebalance); forward marking accrues from 2026-12-01.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent          # gold-thb-usd-causality
EXP = ROOT.parent                                       # experiments
sys.path.insert(0, str(EXP / "fdi-sector-impact" / "research"))
import microstructure_factor_study as mfs               # noqa: E402

OUT_DEFAULT = Path.home() / "set-eval" / "paper"
STOCKS_SUB = "set_pit_stocks_tr"
BENCH_CSV = "set50.csv"
LIVE_DAYS = mfs.LIVE_DAYS          # 45
FRAC = 0.20                        # bottom quintile (study's frac_q)
COST = mfs.COST_SIDE               # 0.0035/side
SCRUB = mfs.SCRUB                  # 0.35
W_VOL = mfs.W_VOL                  # 63
MINP_VOL = mfs.MINP_VOL            # 40
TURNOVER_WIN = 63                  # study's TV block: rolling(63,40)
SCORE_NAME = "lowvolq"


def turnover_floor_panel(native, cal, tickers):
    """Trailing-63td median daily turnover (close*volume, THB) —
    identical to microstructure_factor_study.build_variants' TV block
    and lowvol_implementability.build_turnover_panel."""
    tv = {}
    for t in tickers:
        d = native.get(t)
        if d is None:
            continue
        to = (d["close"] * d["volume"]).replace(
            [np.inf, -np.inf], np.nan)
        tv[t] = to.rolling(TURNOVER_WIN,
                           min_periods=MINP_VOL).median() \
            .reindex(cal, method="ffill")
    return pd.DataFrame(tv).sort_index().reindex(columns=tickers)


def build_score(native, first, last, cal, tickers, liq_floor_m=None):
    """Score panel on cal x tickers: -pvol masked to eligible
    (listed & live-45d & finite factor [& turnover floor]). NaN =
    ineligible — identical masking to build_variants()."""
    pv = mfs.factor_panel(native, cal, "pvol")
    elig = pd.DataFrame(
        {t: (cal >= first[t])
         & (cal <= last[t] + pd.Timedelta(days=LIVE_DAYS))
         for t in tickers}, index=cal)
    S = (-pv).where(elig)
    if liq_floor_m is not None:
        TV = turnover_floor_panel(native, cal, tickers)
        S = S.where(TV >= liq_floor_m * 1e6)
    return S


def true_month_ends(cal):
    """Last bench-calendar day of each COMPLETED month.

    mfs.month_end_dates() resamples to month-end and would treat the
    final (still-open) month's last bar as a rebalance — correct for a
    finished backtest, wrong for a daily forward job (it would rebalance
    every day at the latest bar). A candidate qualifies only when a
    later calendar day exists, i.e. the month has demonstrably closed;
    the closing month's rebalance materializes on the first run after
    next-month data lands (whole-ledger recompute makes this seamless).
    """
    me = cal.to_series().resample("ME").last().dropna()
    return [d for d in me.values if bool((cal > d).any())]


def annotate(led, picks_log, trows, tickers):
    """Add n_hold / holdings / turnover_bps columns to the daily ledger.
    holdings/n_hold show the book in force from that date's close
    (post-rebalance on rebalance dates — consistent with the post-cost
    eq on the same row); turnover_bps is nonzero only on rebalance
    dates (set_factor_paper convention)."""
    tmap = {str(d.date() if hasattr(d, "date") else d):
            [tickers[i] for i in sel]
            for d, sel in picks_log.items()}
    rb_dates = sorted(tmap)
    trow_map = {r["date"]: r["turnover"] for r in trows}
    holdings, n_hold, to_bps = [], [], []
    cur_names, cur_n = [], 0
    rb_iter = iter(rb_dates)
    next_rb = next(rb_iter, None)
    for ds in led["date"].astype(str):
        while next_rb is not None and ds >= next_rb:
            cur_names = tmap[next_rb]
            cur_n = len(cur_names)
            next_rb = next(rb_iter, None)
        # ~46-name baskets overflow the 200-char convention used by the
        # <=16-name ledgers — keep the full list (CSV handles it)
        holdings.append(",".join(cur_names))
        n_hold.append(cur_n)
        to_bps.append(round(trow_map.get(ds, 0.0) * 1e4, 1))
    led = led.copy()
    led["n_hold"] = n_hold
    led["holdings"] = holdings
    led["turnover_bps"] = to_bps
    return led


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"),
                    help="experiment data dir (default: gold-lab data/)")
    ap.add_argument("--stocks", default=STOCKS_SUB,
                    help="stocks subdir under --data")
    ap.add_argument("--bench", default=BENCH_CSV)
    ap.add_argument("--from", dest="start", default="2026-11-30")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--tag", default="oos")
    ap.add_argument("--out", default=str(OUT_DEFAULT))
    ap.add_argument("--liq-floor", type=float, default=None,
                    help="liquidity floor in M THB/day: at each "
                         "rebalance keep only names whose trailing-63d "
                         "median daily turnover (close*volume) >= "
                         "floor*1e6 — study's liq50m/liq100m variants")
    a = ap.parse_args()
    OUT = Path(a.out)
    OUT.mkdir(parents=True, exist_ok=True)
    end = a.end or "2100-01-01"

    data = Path(a.data)
    bench = pd.read_csv(data / a.bench, parse_dates=["date"]) \
        .set_index("date")["close"].astype(float).sort_index()
    # same window convention as the study: bench history from
    # start - 3y so the calendar covers the full PIT series
    bench = bench[bench.index >= pd.Timestamp(a.start)
                  - pd.DateOffset(years=3)]
    cal = bench.index

    stocks_dir = data / a.stocks
    print(f"loading {stocks_dir} ({len(list(stocks_dir.glob('*.csv')))} "
          f"csvs)", flush=True)
    panels, native, first, last = mfs.load_universe(stocks_dir, bench)
    tickers = list(panels["trp"].columns)
    TRW = panels["trp"].to_numpy(dtype=float)
    print(f"  tickers={len(tickers)} cal={len(cal)}", flush=True)

    S = build_score(native, first, last, cal, tickers, a.liq_floor)
    # --to filters rebalance dates only; the ledger always marks to the
    # last available bar (whole-history recompute convention)
    rebal = [d for d in true_month_ends(cal)
             if pd.Timestamp(a.start) <= d <= pd.Timestamp(end)]
    rng = np.random.default_rng(7)      # unused by 'top' mode
    led, picks_log, trows = mfs.simulate_np(
        TRW, cal, S.to_numpy(dtype=float), rebal, bench, "top",
        FRAC, rng, cost_side=COST)
    if led.empty:
        print(json.dumps({"tag": a.tag, "score": SCORE_NAME,
                          "note": "no rows >= --from yet"}, indent=2))
        return
    led = annotate(led, picks_log, trows, tickers)
    led.to_csv(OUT / f"ledger_{a.tag}_{SCORE_NAME}.csv", index=False)

    eqs = led["eq"].astype(float)
    beqs = led["bench_eq"].astype(float)
    dr = eqs.pct_change().dropna()
    yrs = (pd.Timestamp(led["date"].iloc[-1])
           - pd.Timestamp(led["date"].iloc[0])).days / 365.25
    # base-one convention (same as the study): initial cash 1.0 is the
    # base — the entry cost at the first rebalance is inside the return
    strat_ret = float(eqs.iloc[-1] - 1.0)
    bench_ret = float(beqs.iloc[-1] - 1.0)
    s = {
        "universe": f"PIT all-listed bottom-quintile pvol63 "
                    f"({a.stocks}, live<={LIVE_DAYS}d, frac={FRAC})",
        "score": "lowvolq: -Parkinson63 top quintile of eligible",
        "rebal": "monthly (month-end close)", "cost_side": COST,
        "window": [str(led["date"].iloc[0].date()),
                   str(led["date"].iloc[-1].date())],
        "total_ret_pct": round(strat_ret * 100, 2),
        "cagr_pct": round(((1 + strat_ret) ** (1 / yrs) - 1) * 100, 2)
        if yrs and strat_ret > -1 else None,
        "sharpe": round(float(dr.mean() / dr.std() * np.sqrt(252)), 2)
        if len(dr) > 2 and dr.std() else None,
        "maxdd_pct": round(float((eqs / eqs.cummax() - 1).min()) * 100, 2),
        "bench_ret_pct": round(bench_ret * 100, 2),
        "excess_pp": round((strat_ret - bench_ret) * 100, 2),
        "final_holdings": led["holdings"].iloc[-1],
        "tag": a.tag, "start": a.start,
        "end": a.end or str(cal[-1].date()),
        "liq_floor_thb_day": a.liq_floor * 1e6 if a.liq_floor else None,
        "engine": "microstructure_factor_study.py imported verbatim "
                  "(OPS-1734 conventions: scrub 0.35, live 45d, "
                  "TR-ffill delist freeze, 0.35%/side cost)",
        "parent_backtest": "docs/reports/set-microstructure-study-"
                           "2026-12-19.md lowvol_quintile +702.7pp "
                           "vs SET50 2001-10->2026-12",
        "paper_only": True,
    }
    with open(OUT / f"summary_{a.tag}_{SCORE_NAME}.json", "w") as f:
        json.dump(s, f, indent=2)
    print(json.dumps(s, indent=2))


if __name__ == "__main__":
    main()
