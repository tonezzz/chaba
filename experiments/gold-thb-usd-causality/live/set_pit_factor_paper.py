#!/usr/bin/env python3
"""PIT-universe momentum basket — true point-in-time stock-level
backtest (OPS-2289 follow-on, parent OPS-2222).

Same rules as live/set_factor_paper.py (mom6 = pct_change(126),
month-end rebalance, top-N equal weight, drift, 0.15% x turnover), but
the eligible universe at each rebalance is the index membership
AS OF THAT DATE from data/set_constituents_pit.csv (via
live/set_constituents.py members_on) instead of today's constituents.
Prices come from data/set_pit_stocks/ — the siamchart archive keeps
delisted names for the days they traded, so series simply END at
delisting.

Delisting/suspension convention (v1, documented):
  - eligibility: a name is buyable at rebalance d only if it is a
    member on d AND its raw series has a row within the last
    --live-days calendar days (default 45) — dead series can't be
    bought and can't be momentum-scored meaningfully.
  - held names whose series ends freeze at last close via ffill
    (return 0/day) until the next rebalance drops them — i.e. exit
    at last price. --delist-haircut PCT instead applies a one-time
    -PCT% return on the first day after the series ends (terminal
    loss approximation); the position then stays frozen at the
    haircut level until the next rebalance drops it.

Factors (--score): mom6, mom12, mom12m1, momvol (mom12/vol60),
lowvol (low-vol60 — score = -vol60 so nlargest picks the calmest).
Same definitions as research/factor_test.py.

Run (on tony-dell, after fetch_set_pit_stocks.py):
  .venv/bin/python live/set_pit_factor_paper.py --index SET50 \
      --from 2016-01-01 --to 2026-12-11 --tag pit-set50
  .venv/bin/python live/set_pit_factor_paper.py --index SET100 \
      --bench set100.csv --from 2016-01-01 --to 2026-12-11 \
      --tag pit-set100
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import set_factor_paper as sf          # noqa: E402
import set_constituents as sc         # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
COST = sf.COST


def last_raw_dates(data_dir, stocks_sub):
    """Per-ticker last RAW row date (before bench-calendar ffill)."""
    out = {}
    for f in sorted((data_dir / stocks_sub).glob("*.csv")):
        if f.stem in sf.IDX:
            continue
        df = pd.read_csv(f, usecols=["date"])
        out[f.stem] = pd.Timestamp(df["date"].iloc[-1])
    return out


def scores_pit(P, kind):
    """factor_test.py factor suite, all as 'higher = better' frames."""
    if kind in ("mom6", "mom12", "mom12m1"):
        return sf.scores(P, kind)
    if kind == "momvol":
        mom12 = P.pct_change(252)
        vol60 = P.pct_change().rolling(60).std()
        return mom12 / (vol60 + 1e-9)
    if kind == "lowvol":
        return -P.pct_change().rolling(60).std()
    raise ValueError(kind)


def run_pit(P, bench, last_date, index, score_kind, topn, start, end=None,
            min_turnover=None, turnover=None, live_days=45,
            delist_haircut=None):
    """sf.run() + PIT membership/liveness gates at each rebalance."""
    S = scores_pit(P, score_kind)
    haircut_hit = set()   # names already charged a terminal haircut
    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end) if end else None
    rebal = set(P.loc[P.index >= start_ts].resample("ME").last().index)
    eq = 1.0
    cur_w = pd.Series(0.0, index=P.columns)
    bidx = bench.index[bench.index >= start_ts]
    bench_b0 = float(bench.loc[bidx[0]]) if len(bidx) \
        else float(bench.iloc[-1])
    prev_px = None
    rows = []
    members_cache = {}
    for d in P.index:
        if end_ts is not None and d > end_ts:
            break
        if prev_px is not None and d >= start_ts:
            r = (P.loc[d] / prev_px - 1).fillna(0.0)
            if delist_haircut is not None:
                # one-time terminal loss on the first day a held
                # name's series is known dead (d > its last raw row)
                for t in cur_w.index[cur_w > 0]:
                    ld = last_date.get(t)
                    if ld is not None and d > ld and t not in haircut_hit:
                        r[t] = -delist_haircut / 100.0
                        haircut_hit.add(t)
            eq *= 1 + float((cur_w * r).sum())
            rows.append(dict(
                date=str(d.date()), eq=round(eq, 6),
                bench_eq=round(float(bench.loc[d] / bench_b0), 6),
                n_hold=int((cur_w > 0).sum()),
                holdings=",".join(cur_w[cur_w > 0].index)[:200]))
        prev_px = P.loc[d]
        if d in rebal:
            ds = str(d.date())
            if ds not in members_cache:
                members_cache[ds] = set(sc.members_on(index, ds))
            mem = members_cache[ds]
            # live = raw series has a row within live_days of d
            live = {t for t, ld in last_date.items()
                    if t in mem and (d - ld).days <= live_days}
            sc_ = S.loc[:d].iloc[-1].dropna()
            sc_ = sc_[sc_.index.isin(live)]
            if min_turnover is not None:
                med_to = turnover.loc[:d].iloc[-1]
                sc_ = sc_[med_to.reindex(sc_.index).ge(min_turnover)]
            pick = sc_.nlargest(topn).index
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
    ap.add_argument("--index", choices=["SET50", "SET100", "MAI"],
                    required=True)
    ap.add_argument("--score",
                    choices=["mom6", "mom12", "mom12m1", "momvol",
                             "lowvol"],
                    default="mom6")
    ap.add_argument("--topn", type=int, default=10)
    ap.add_argument("--from", dest="start", default="2016-01-01")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--tag", default="pit")
    ap.add_argument("--stocks", default="set_pit_stocks")
    ap.add_argument("--bench", default="set50.csv")
    ap.add_argument("--out", default=str(Path.home() / "set-eval"
                                          / "paper"))
    ap.add_argument("--min-turnover", type=float, default=None)
    ap.add_argument("--live-days", type=int, default=45,
                    help="max calendar days since a stock's last raw "
                         "price row for it to be buyable (delist/"
                         "suspension liveness gate)")
    ap.add_argument("--delist-haircut", type=float, default=None,
                    help="one-time terminal loss %% applied to a held "
                         "name on the first day after its price series "
                         "ends (default: freeze at last close, 0%%)")
    a = ap.parse_args()
    OUT = Path(a.out)
    OUT.mkdir(parents=True, exist_ok=True)
    data = DATA
    P, bench, L = sf.load(data, a.stocks, a.bench,
                          want_turnover=a.min_turnover is not None)
    last_date = last_raw_dates(data, a.stocks)
    warm = pd.DateOffset(years=2)
    P = P[P.index >= pd.Timestamp(a.start) - warm]
    bench = bench[bench.index >= pd.Timestamp(a.start) - warm]
    if L is not None:
        L = L[L.index >= pd.Timestamp(a.start) - warm]
    led, eq = run_pit(P, bench, last_date, a.index, a.score, a.topn,
                      a.start, a.end, min_turnover=a.min_turnover,
                      turnover=L, live_days=a.live_days,
                      delist_haircut=a.delist_haircut)
    if led.empty:
        print(json.dumps({"tag": a.tag, "note": "no rows >= --from"},
                         indent=2))
        return
    led.to_csv(OUT / f"ledger_{a.tag}_{a.score}.csv", index=False)
    eqs = led["eq"].astype(float)
    dr = eqs.pct_change().dropna()
    yrs = (pd.Timestamp(led["date"].iloc[-1])
           - pd.Timestamp(led["date"].iloc[0])).days / 365.25
    s = {
        "universe": f"PIT top{a.topn} of {a.index} "
                    f"({a.stocks}, live<={a.live_days}d)",
        "score": a.score, "rebal": "monthly", "cost": COST,
        "window": [led["date"].iloc[0], led["date"].iloc[-1]],
        "total_ret_pct": round((eq - 1) * 100, 2),
        "cagr_pct": round((eq ** (1 / yrs) - 1) * 100, 2) if yrs else None,
        "sharpe": round(float(dr.mean() / dr.std() * np.sqrt(252)), 2)
        if len(dr) > 2 and dr.std() else None,
        "maxdd_pct": round(float((eqs / eqs.cummax() - 1).min()) * 100, 2),
        "bench_ret_pct": round(float(
            led["bench_eq"].iloc[-1] / led["bench_eq"].iloc[0] - 1)
            * 100, 2),
        "final_holdings": led["holdings"].iloc[-1],
        "tag": a.tag, "start": a.start,
        "end": a.end or str(P.index[-1].date()),
        "min_turnover_thb_day": a.min_turnover,
        "delist_convention": ("exit at last close via ffill freeze; "
                              "no terminal-loss haircut"
                              if a.delist_haircut is None else
                              f"one-time -{a.delist_haircut}% terminal "
                              "loss on series end, then freeze"),
        "delist_haircut_pct": a.delist_haircut,
    }
    with open(OUT / f"summary_{a.tag}_{a.score}.json", "w") as f:
        json.dump(s, f, indent=2)
    print(json.dumps(s, indent=2))


if __name__ == "__main__":
    main()
