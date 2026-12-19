#!/usr/bin/env python3
"""SET 52-week-high momentum basket — forward paper ledger.

Card lab-set-52w-high-paper (OPS-2688), PROMOTED by the
lab-anomaly-survivor-validation gauntlet (H2, the only
PROMOTE-TO-PAPER survivor of the 6-anomaly gauntlet —
docs/reports/anomaly-survivor-validation-2026-12-19.md).
Forward evidence for George-Hwang nearness-to-52w-high momentum on
the survivorship-free SET PIT universe. The gauntlet's honest
caveat is the whole point of this ledger: the unfloored basket's
+12,802pp excess lives disproportionately in sub-50M THB/day
names (+1,999pp at a 10M floor, ~+24pp at 50M) — the paper ledger
arbitrates whether the thin-name edge survives forward.

Rules — IDENTICAL to experiments/fdi-sector-impact/research/
anomaly_survivor_gauntlet.py score_panels()['H2_near52w'] +
microstructure_factor_study.py sim conventions (both IMPORTED /
replicated verbatim — the factor/sim engine is mfs, not a copy):
  score    : near52w = tr_close / rolling(252td, min_periods=200).max
             - 1.0 on the bench calendar, computed on RAW tr_close
             reindexed WITHOUT ffill (gauntlet's sw.load_panel P —
             NaN on the stock's non-trading days, so suspensions do
             not fabricate flat prices inside the window)
  eligible : listed (first tr date <= d) AND live (last tr date
             within 45 calendar days) AND >=126 obs of tr_close
             history (gauntlet base_elig hist floor — the card's
             "listed >=1y" is realized de-facto by the 252d/200-min
             rolling max ~10-month warmup plus this floor) AND
             finite score AND (variant b) trailing-63d median
             turnover >= 10M THB/day
  pick     : top decile = ceil(0.10 * n_eligible) highest near52w,
             EW; month-end close rebalance; rebalances require
             >=100 scored names (gauntlet MIN_ELIG gate)
  cost     : 0.35%/side x sum|dw| per rebalance — ~0.70% RT
  marks    : tr_close total-return panel (mfs.load_stock_csv:
             single-day |ret| > 0.35 scrubbed to 0; delisted names
             freeze at last TR price via ffill until the next
             rebalance drops them)
  bench    : SET index close, same window (gauntlet/sweep
             convention — price index, dividend drag on the bench
             slightly flatters the stock basket; conservative)

Variants (two ledgers side by side, same entry):
  oos        unfloored top-decile (the gauntlet's +12,802pp book)
  oos-liq10m 10M THB/day liquidity-floored (63d median turnover,
             lowvol_implementability.py convention — the gauntlet's
             +1,999pp book, ~14 names)

Ledger: ~/set-eval/paper/ledger_<tag>_near52w.csv +
summary_<tag>_near52w.json — same convention as set_lowvol_paper.

Run (on tony-dell exec checkout):
  .venv/bin/python live/set_52whigh_paper.py --from 2026-11-30 \
      --tag oos
  .venv/bin/python live/set_52whigh_paper.py --from 2026-11-30 \
      --tag oos-liq10m --liq-floor 10

--from 2026-11-30: the last COMPLETED month-end before activation
whose pick is fully determined by data <= 2026-11-30 (PIT-clean —
identical to the backtest's last full rebalance; the gauntlet's
partial-December rebalance is an open-month artifact excluded by
true_month_ends). Forward marking accrues from 2026-12-01.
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
BENCH_CSV = "set.csv"            # SET index (gauntlet bench convention)
LIVE_DAYS = mfs.LIVE_DAYS        # 45
FRAC = 0.10                      # top decile (gauntlet frac=0.10)
COST = mfs.COST_SIDE             # 0.0035/side
MIN_HIST = 126                   # gauntlet base_elig: hist >= 126 obs
MIN_ELIG = 100                   # gauntlet filter_rebal: >=100 scored
WIN_52W = 252                    # rolling window (trading days)
MINP_52W = 200                   # rolling min_periods (gauntlet)
TURNOVER_WIN = 63                # 63d median turnover (TV block)
MINP_TV = 40                     # lowvol_implementability convention
SCORE_NAME = "near52w"


def tr_close_panel(data, stocks_sub, cal, tickers):
    """Raw tr_close per ticker reindexed to cal WITHOUT ffill —
    the gauntlet's sw.load_panel(tr=True) P panel: NaN on the
    stock's own non-trading days (suspension = gap, not flat)."""
    cols = {}
    sdir = data / stocks_sub
    for t in tickers:
        f = sdir / f"{t}.csv"
        if not f.exists():
            continue
        df = pd.read_csv(f, parse_dates=["date"])
        col = "tr_close" if "tr_close" in df.columns else "close"
        px = df.set_index("date")[col].astype(float)
        px = px[~px.index.duplicated()].sort_index()
        cols[t] = px.reindex(cal)
    return pd.DataFrame(cols).sort_index().reindex(columns=tickers)


def turnover_floor_panel(native, cal, tickers):
    """Trailing-63td median daily turnover (close*volume, THB) —
    identical to microstructure_factor_study.build_variants' TV
    block, lowvol_implementability.build_turnover_panel, and
    set_lowvol_paper.turnover_floor_panel."""
    tv = {}
    for t in tickers:
        d = native.get(t)
        if d is None:
            continue
        to = (d["close"] * d["volume"]).replace(
            [np.inf, -np.inf], np.nan)
        tv[t] = to.rolling(TURNOVER_WIN,
                           min_periods=MINP_TV).median() \
            .reindex(cal, method="ffill")
    return pd.DataFrame(tv).sort_index().reindex(columns=tickers)


def build_score(P_raw, native, first, last, cal, tickers,
                liq_floor_m=None):
    """near52w score panel on cal x tickers, masked to gauntlet
    eligibility (listed & live-45d & hist>=126 [& TV floor]).
    NaN = ineligible — identical masking to the gauntlet's
    score_panels()['H2_near52w'] (+ its liq10m variant mask)."""
    elig = pd.DataFrame(
        {t: (cal >= first[t])
         & (cal <= last[t] + pd.Timedelta(days=LIVE_DAYS))
         for t in tickers}, index=cal)
    hist = P_raw.notna().cumsum()
    base = elig & (hist >= MIN_HIST)
    near = P_raw / P_raw.rolling(WIN_52W,
                                 min_periods=MINP_52W).max() - 1.0
    S = near.where(base)
    if liq_floor_m is not None:
        TV = turnover_floor_panel(native, cal, tickers)
        S = S.where(TV >= liq_floor_m * 1e6)
    return S


def true_month_ends(cal):
    """Last bench-calendar day of each COMPLETED month (the
    still-open month never qualifies — set_lowvol_paper
    convention; a daily forward job must not rebalance every day
    at the latest bar)."""
    me = cal.to_series().resample("ME").last().dropna()
    return [d for d in me.values if bool((cal > d).any())]


def rebal_dates(cal, S, start, end, min_elig=MIN_ELIG):
    """Completed month-ends in [start,end] with >=min_elig scored
    names — gauntlet filter_rebal() applied per variant."""
    cnt = S.notna().sum(axis=1)
    return [d for d in true_month_ends(cal)
            if pd.Timestamp(start) <= d <= pd.Timestamp(end)
            and d in cnt.index and cnt.loc[d] >= min_elig]


def annotate(led, picks_log, trows, tickers):
    """Add n_hold / holdings / turnover_bps columns to the daily
    ledger (set_lowvol_paper convention — holdings show the book
    in force from that date's close; turnover_bps nonzero only on
    rebalance dates)."""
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
                         "rebalance keep only names whose trailing-"
                         "63d median daily turnover (close*volume) "
                         ">= floor*1e6 — gauntlet liq10m variant "
                         "(10 = the card's floored book)")
    ap.add_argument("--min-elig", type=int, default=MIN_ELIG,
                    help="min scored names required at a rebalance "
                         "(gauntlet MIN_ELIG=100)")
    ap.add_argument("--min-hist", type=int, default=MIN_HIST,
                    help="min tr_close obs history for eligibility "
                         "(gauntlet base_elig hist>=126)")
    a = ap.parse_args()
    OUT = Path(a.out)
    OUT.mkdir(parents=True, exist_ok=True)
    end = a.end or "2100-01-01"

    data = Path(a.data)
    bench = pd.read_csv(data / a.bench, parse_dates=["date"]) \
        .set_index("date")["close"].astype(float).sort_index()
    # same window convention as set_lowvol_paper: bench history from
    # start - 3y so the calendar covers the factor warmup
    bench = bench[bench.index >= pd.Timestamp(a.start)
                  - pd.DateOffset(years=3)]
    cal = bench.index

    stocks_dir = data / a.stocks
    print(f"loading {stocks_dir} "
          f"({len(list(stocks_dir.glob('*.csv')))} csvs)", flush=True)
    panels, native, first, last = mfs.load_universe(stocks_dir, bench)
    tickers = list(panels["trp"].columns)
    TRW = panels["trp"].to_numpy(dtype=float)
    print(f"  tickers={len(tickers)} cal={len(cal)}", flush=True)

    P_raw = tr_close_panel(data, a.stocks, cal, tickers)
    S = build_score(P_raw, native, first, last, cal, tickers,
                    a.liq_floor)
    rebal = rebal_dates(cal, S, a.start, end, a.min_elig)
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

    to = pd.DataFrame(trows)
    eqs = led["eq"].astype(float)
    beqs = led["bench_eq"].astype(float)
    dr = eqs.pct_change().dropna()
    yrs = (pd.Timestamp(led["date"].iloc[-1])
           - pd.Timestamp(led["date"].iloc[0])).days / 365.25
    # base-one convention (same as the study): initial cash 1.0 is the
    # base — the entry cost at the first rebalance is inside the return
    strat_ret = float(eqs.iloc[-1] - 1.0)
    bench_ret = float(beqs.iloc[-1] - 1.0)
    era_met = {k: v for k, v in
               mfs.all_metrics(led, a.start, end).items()
               if v is not None}
    s = {
        "universe": f"PIT all-listed near52w top-decile "
                    f"({a.stocks}, listed&live<={LIVE_DAYS}d, "
                    f"hist>={a.min_hist}, min_elig={a.min_elig}, "
                    f"frac={FRAC})",
        "score": "near52w: tr_close/rolling252max-1 top decile of "
                 "eligible (gauntlet H2_near52w, verbatim masking)",
        "rebal": "monthly (completed month-end close)",
        "cost_side": COST,
        "window": [str(led["date"].iloc[0].date()),
                   str(led["date"].iloc[-1].date())],
        "n_rebalances": int(len(rebal)),
        "n_pick_median": float(to["n_pick"].median())
        if len(to) else None,
        "n_elig_median": float(to["n_elig"].median())
        if len(to) else None,
        "turnover_mean": round(float(to["turnover"].mean()), 4)
        if len(to) else None,
        "turnover_median": round(float(to["turnover"].median()), 4)
        if len(to) else None,
        "total_ret_pct": round(strat_ret * 100, 2),
        "cagr_pct": round(((1 + strat_ret) ** (1 / yrs) - 1) * 100, 2)
        if yrs and strat_ret > -1 else None,
        "sharpe": round(float(dr.mean() / dr.std() * np.sqrt(252)), 2)
        if len(dr) > 2 and dr.std() else None,
        "maxdd_pct": round(float((eqs / eqs.cummax() - 1).min()) * 100, 2),
        "bench_ret_pct": round(bench_ret * 100, 2),
        "excess_pp": round((strat_ret - bench_ret) * 100, 2),
        "era_metrics": era_met,
        "final_holdings": led["holdings"].iloc[-1],
        "tag": a.tag, "start": a.start,
        "end": a.end or str(cal[-1].date()),
        "liq_floor_thb_day": a.liq_floor * 1e6 if a.liq_floor else None,
        "engine": "microstructure_factor_study.py imported verbatim "
                  "(OPS-1734 conventions: scrub 0.35, live 45d, "
                  "TR-ffill delist freeze, 0.35%/side cost); score "
                  "masking replicates anomaly_survivor_gauntlet.py "
                  "H2_near52w + lowvol_implementability TV floor",
        "parent_backtest": "docs/reports/anomaly-survivor-validation-"
                           "2026-12-19.md H2: unfloored +12,802pp / "
                           "10M floor +1,999pp vs SET 2001-10->"
                           "2026-12",
        "paper_only": True,
    }
    with open(OUT / f"summary_{a.tag}_{SCORE_NAME}.json", "w") as f:
        json.dump(s, f, indent=2)
    print(json.dumps(s, indent=2))


if __name__ == "__main__":
    main()
