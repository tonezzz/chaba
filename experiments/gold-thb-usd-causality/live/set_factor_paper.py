#!/usr/bin/env python3
"""SET50 momentum-factor paper-trade — OPS-2222 OOS evidence.

Monthly-rebalanced top-N momentum basket on the SET50 universe —
the one variant that beat buy-hold in factor_test.py (in-sample,
2016->2026: top10 mom6 +206%/sharpe 0.61 vs SET50 +23%). This ledger
accumulates forward OOS evidence like set_paper_trade.py does for the
index dual-mom.

Rules (factor_test.py, unchanged):
  score   : mom6 = close.pct_change(126)   [--score mom6|mom12|mom12m1]
  rebalance: month-end, top --topn (default 10) by score, equal weight
  drift   : weights drift with prices between rebalances
  cost    : 0.15% x portfolio turnover at each rebalance
  bench   : SET50 index close over same window

Universe: data/set50_stocks/*.csv minus index tickers (51 names,
survivorship caveat — current constituents only).

Liquidity gate (--min-turnover THB/day, card set-factor-paper-liqgate):
at each rebalance a name is eligible only if its trailing-252-trading-
day median daily turnover (close*volume — CSVs carry no turnover
column; volume is shares) is >= the threshold. Same convention as
research/liquidity_premium_test.py: median computed per stock on its
own trading days (min_periods=126), ffilled to the bench calendar —
point-in-time, the window ends at the rebalance date (no lookahead).
Names with insufficient turnover history (NaN) are ineligible.

Run:  .venv/bin/python live/set_factor_paper.py --from 2016-01-01 \
          --tag insample
      .venv/bin/python live/set_factor_paper.py --from 2026-12-12 \
          --tag oos
      .venv/bin/python live/set_factor_paper.py --from 2026-12-12 \
          --tag oos-liqgate --min-turnover 50000000
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
IDX = {"SET", "SET50", "SET100", "SETHD", "MAI"}
COST = 0.0015
TURNOVER_WIN = 252      # trading days (~12m) trailing median window
TURNOVER_MIN_PERIODS = 126


def load(data_dir, stocks_sub, bench_csv, want_turnover=False):
    """Close panel (+ optional trailing-turnover-median panel L)."""
    STK = data_dir / stocks_sub
    px, tv = {}, {}
    for f in sorted(STK.glob("*.csv")):
        t = f.stem
        if t in IDX:
            continue
        df = pd.read_csv(f, parse_dates=["date"]).set_index("date") \
            .sort_index()
        c = df["close"].astype(float)
        px[t] = c
        if want_turnover and "volume" in df.columns:
            v = df["volume"].astype(float)
            tv[t] = (c * v).replace([np.inf, -np.inf], np.nan).dropna()
    P = pd.DataFrame(px).sort_index()
    bench = pd.read_csv(data_dir / bench_csv, parse_dates=["date"]
                        ).set_index("date")["close"].astype(float) \
        .sort_index()
    cal = bench.index
    P = P.reindex(cal, method="ffill")
    L = None
    if want_turnover:
        # median on native trading days, then ffill to cal — same as
        # research/liquidity_premium_test.py load()
        T = pd.DataFrame(tv).sort_index()
        L = T.rolling(TURNOVER_WIN, min_periods=TURNOVER_MIN_PERIODS) \
            .median().reindex(cal, method="ffill")
        L = L.reindex(columns=P.columns)
    return P, bench, L


def scores(P, kind):
    if kind == "mom6":
        return P.pct_change(126)
    if kind == "mom12":
        return P.pct_change(252)
    if kind == "mom12m1":
        return P.shift(21).pct_change(231)
    raise ValueError(kind)


def run(P, bench, score_kind, topn, start, end=None,
        min_turnover=None, turnover=None):
    S = scores(P, score_kind)
    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end) if end else None
    # rebalances only inside the window — OOS stays clean (flat until
    # first month-end, all decisions within [start, end])
    rebal = set(P.loc[P.index >= start_ts].resample("ME").last().index)
    eq = 1.0
    cur_w = pd.Series(0.0, index=P.columns)   # weights earning today
    bidx = bench.index[bench.index >= start_ts]
    bench_b0 = float(bench.loc[bidx[0]]) if len(bidx) \
        else float(bench.iloc[-1])
    prev_px = None
    rows = []
    for d in P.index:
        if end_ts is not None and d > end_ts:
            break
        # 1) earn today's close-to-close return with CURRENT weights
        if prev_px is not None and d >= start_ts:
            r = (P.loc[d] / prev_px - 1).fillna(0.0)
            eq *= 1 + float((cur_w * r).sum())
            rows.append(dict(
                date=str(d.date()), eq=round(eq, 6),
                bench_eq=round(float(bench.loc[d] / bench_b0), 6),
                n_hold=int((cur_w > 0).sum()),
                holdings=",".join(cur_w[cur_w > 0].index)[:200]))
        prev_px = P.loc[d]
        # 2) month-end close: rebalance for TOMORROW + charge turnover
        if d in rebal:
            sc = S.loc[:d].iloc[-1].dropna()
            if min_turnover is not None:
                # gate at selection time only — trailing median turnover
                # window ends at d (point-in-time); NaN -> ineligible
                med_to = turnover.loc[:d].iloc[-1]
                sc = sc[med_to.reindex(sc.index).ge(min_turnover)]
            pick = sc.nlargest(topn).index
            new_w = pd.Series(0.0, index=P.columns)
            if len(pick):
                new_w[pick] = 1.0 / len(pick)
            to = float((new_w - cur_w).abs().sum())
            eq *= 1 - COST * to
            cur_w = new_w
            if rows:
                rows[-1]["turnover_bps"] = round(to * 1e4, 1)
                rows[-1]["eq"] = round(eq, 6)
    for r_ in rows:
        r_.setdefault("turnover_bps", 0.0)
    return pd.DataFrame(rows), eq


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--score", choices=["mom6", "mom12", "mom12m1"],
                    default="mom6")
    ap.add_argument("--topn", type=int, default=10)
    ap.add_argument("--from", dest="start", default="2026-12-12")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--tag", default="oos")
    ap.add_argument("--data", default=str(ROOT / "data"),
                    help="data dir (default: experiment data/)")
    ap.add_argument("--stocks", default="set50_stocks",
                    help="stocks subdir under --data")
    ap.add_argument("--bench", default="set50.csv",
                    help="benchmark csv under --data")
    ap.add_argument("--out", default=str(Path.home() / "set-eval"
                                          / "paper"),
                    help="ledger output dir")
    ap.add_argument("--min-turnover", type=float, default=None,
                    help="liquidity gate in THB/day: at each rebalance "
                         "keep only names whose trailing-252d median "
                         "daily turnover (close*volume) >= this value")
    a = ap.parse_args()
    OUT = Path(a.out)
    OUT.mkdir(parents=True, exist_ok=True)
    P, bench, L = load(Path(a.data), a.stocks, a.bench,
                       want_turnover=a.min_turnover is not None)
    # warmup: scores need ~1y history before start
    P = P[P.index >= pd.Timestamp(a.start) - pd.DateOffset(years=2)]
    bench = bench[bench.index >= pd.Timestamp(a.start)
                  - pd.DateOffset(years=2)]
    if L is not None:
        L = L[L.index >= pd.Timestamp(a.start)
              - pd.DateOffset(years=2)]
    led, eq = run(P, bench, a.score, a.topn, a.start, a.end,
                  min_turnover=a.min_turnover, turnover=L)
    if led.empty:
        print(json.dumps({"tag": a.tag, "score": a.score,
                          "note": "no rows >= --from yet"}, indent=2))
        return
    led.to_csv(OUT / f"ledger_{a.tag}_{a.score}.csv",
               index=False)
    eqs = led["eq"].astype(float)
    dr = eqs.pct_change().dropna()
    yrs = (pd.Timestamp(led["date"].iloc[-1])
           - pd.Timestamp(led["date"].iloc[0])).days / 365.25
    s = {
        "universe": f"top{a.topn} of {len(P.columns)} stocks "
                    f"({a.stocks})",
        "score": a.score, "rebal": "monthly", "cost": COST,
        "window": [led["date"].iloc[0], led["date"].iloc[-1]],
        "total_ret_pct": round((eq - 1) * 100, 2),
        "cagr_pct": round((eq ** (1 / yrs) - 1) * 100, 2) if yrs else None,
        "sharpe": round(float(dr.mean() / dr.std() * np.sqrt(252)), 2)
        if len(dr) > 2 and dr.std() else None,
        "maxdd_pct": round(float((eqs / eqs.cummax() - 1).min()) * 100, 2),
        "bench_ret_pct": round(float(
            led["bench_eq"].iloc[-1] / led["bench_eq"].iloc[0] - 1) * 100, 2),
        "final_holdings": led["holdings"].iloc[-1],
        "tag": a.tag, "start": a.start,
        "end": a.end or str(P.index[-1].date()),
        "min_turnover_thb_day": a.min_turnover,
    }
    if a.min_turnover is not None:
        s["turnover_def"] = (f"median daily close*volume, "
                             f"{TURNOVER_WIN}d window "
                             f"(min_periods={TURNOVER_MIN_PERIODS}), "
                             f"THB; gate at rebalance selection only")
    with open(OUT / f"summary_{a.tag}_{a.score}.json",
              "w") as f:
        json.dump(s, f, indent=2)
    print(json.dumps(s, indent=2))


if __name__ == "__main__":
    main()
