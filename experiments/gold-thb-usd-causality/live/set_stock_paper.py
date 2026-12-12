#!/usr/bin/env python3
"""SET50 stock basket paper-trade — OPS-2222 stock-level OOS evidence.

Equal-weight basket of per-stock signals on the SET50 universe
(data/set50_stocks/<T>.csv, refreshed daily by set-stock-screen).

Per-stock position (signal at close -> earns next day's return):
  trend   : enter LONG when px > SMA200 AND r5 <= 0;
            exit when r5 > +3% OR px < SMA200
  dualmom : enter LONG when mom6m(px) > 0 AND mom6m(usd_thb) < 0;
            exit when px < SMA200

Portfolio: each day, capital splits equally across stocks currently
LONG (daily equal-weight rebalance among actives; cash when none).
Cost 0.15% per side approximated as COST * |position flips| / N_active
per day (entries+exits trade ~1/N of book each; drift-rebalance ignored
— slightly optimistic, noted).

Position starts FLAT at --from for every stock (fresh-window
convention). Indicators computed on each stock's native dates, then
mapped to the SET50 calendar with ffill (suspension = flat price,
position held).

Run:  .venv/bin/python live/set_stock_paper.py --strategy trend \
          --from 2016-01-01 --tag insample
      .venv/bin/python live/set_stock_paper.py --strategy trend \
          --from 2026-12-12 --tag oos
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
STOCKS = DATA / "set50_stocks"
OUT = Path.home() / "set-eval" / "paper"
COST = 0.0015
SPIKE = 0.03
SMA_N = 200
MOM_N = 126
BENCH = "SET50"
INDEX_TICKERS = {"SET", "SET50", "SET100", "SETHD", "MAI"}


def load_cal():
    idx = pd.read_csv(DATA / "set50.csv", parse_dates=["date"]
                      ).set_index("date")["close"].astype(float)
    return idx.sort_index()


def stock_positions(t, cal, thb_mom6m, strategy):
    """Return (pos_series_on_cal, px_series_on_cal)."""
    f = STOCKS / f"{t}.csv"
    if not f.exists():
        return None, None
    df = pd.read_csv(f, parse_dates=["date"]).set_index("date")
    px = df["close"].astype(float).sort_index()
    if len(px) < SMA_N + 10:
        return None, None
    sma = px.rolling(SMA_N).mean()
    r5 = px.pct_change(5)
    mom6 = px.pct_change(MOM_N)
    pos = pd.Series(0.0, index=px.index)
    cur = False
    for i, d in enumerate(px.index):
        s, r, m = sma.iloc[i], r5.iloc[i], mom6.iloc[i]
        if np.isnan(s) or np.isnan(r):
            continue
        if not cur:
            if strategy == "trend":
                ok = px.iloc[i] > s and r <= 0
            else:  # dualmom
                tm = thb_mom6m.get(d, np.nan)
                ok = (not np.isnan(m) and m > 0
                      and not np.isnan(tm) and tm < 0)
            if ok:
                cur = True
        elif strategy == "trend":
            if r > SPIKE or px.iloc[i] < s:
                cur = False
        else:
            if px.iloc[i] < s:
                cur = False
        pos.iloc[i] = 1.0 if cur else 0.0
    pos_cal = pos.reindex(cal.index, method="ffill").fillna(0.0)
    px_cal = px.reindex(cal.index, method="ffill")
    return pos_cal, px_cal


def run(cal, strategy, start, end=None):
    thb = pd.read_csv(DATA / "usd_thb.csv", parse_dates=["date"]
                      ).set_index("date")["close"].astype(float).sort_index()
    thb_cal = thb.reindex(cal.index, method="ffill")
    thb_mom6m = thb_cal.pct_change(MOM_N)

    pos_map, px_map = {}, {}
    for f in sorted(STOCKS.glob("*.csv")):
        t = f.stem
        if t in INDEX_TICKERS:
            continue
        p, x = stock_positions(t, cal, thb_mom6m, strategy)
        if p is not None:
            pos_map[t] = p
            px_map[t] = x
    names = sorted(pos_map)
    P = pd.DataFrame(pos_map)          # cal x stocks, 0/1 target at close
    PX = pd.DataFrame(px_map)
    RET = PX.pct_change()

    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end) if end else None
    rows = []
    eq = 1.0
    prev_pos = pd.Series(0.0, index=names)   # position earning today
    bench_px = cal.copy()
    bench_ret = bench_px.pct_change()

    for d in cal.index:
        if end_ts is not None and d > end_ts:
            break
        if d < start_ts:
            # keep position state warm? No — fresh FLAT at start, but
            # signals before start must not leak: evaluate below only
            # for d >= start. prev_pos stays 0 -> FLAT at start.
            continue
        today_pos = P.loc[d]
        # day return earned by yesterday's positions
        active = prev_pos > 0
        n_act = int(active.sum())
        port_ret = 0.0
        if n_act:
            w = prev_pos[active] / n_act
            port_ret = float((RET.loc[d, active] * w).sum())
        # costs: flips decided at yesterday's close trade today
        flips = (today_pos - prev_pos).abs()
        cost = float((flips / max(n_act, 1)).sum()) * COST \
            if flips.sum() else 0.0
        eq *= (1 + port_ret - cost)
        rows.append(dict(
            date=str(d.date()), n_active=n_act,
            port_ret=round(port_ret * 100, 4),
            cost_bps=round(cost * 1e4, 2),
            eq=round(eq, 6),
            bench=round(float(bench_px.loc[d]), 2),
            active=",".join(names[i] for i in np.where(
                today_pos.values > 0)[0])[:200]))
        prev_pos = today_pos

    led = pd.DataFrame(rows)
    return led, names, eq


def summarize(led, names, final_eq):
    if led.empty:
        return {"note": "empty ledger"}
    eq = led["eq"].astype(float)
    dr = eq.pct_change().dropna()
    yrs = (pd.Timestamp(led["date"].iloc[-1])
           - pd.Timestamp(led["date"].iloc[0])).days / 365.25
    bh = led["bench"].iloc[-1] / led["bench"].iloc[0] - 1
    sharpe = float(dr.mean() / dr.std() * np.sqrt(252)) \
        if len(dr) > 2 and dr.std() else None
    return {
        "universe": f"{len(names)} SET50 stocks",
        "window": [led["date"].iloc[0], led["date"].iloc[-1]],
        "total_ret_pct": round((final_eq - 1) * 100, 2),
        "cagr_pct": round(((final_eq) ** (1 / yrs) - 1) * 100, 2)
        if yrs > 0 else None,
        "sharpe": round(sharpe, 2) if sharpe is not None else None,
        "maxdd_pct": round(float((eq / eq.cummax() - 1).min()) * 100, 2),
        "bench_ret_pct": round(float(bh * 100), 2),
        "mean_n_active": round(float(led["n_active"].mean()), 1),
        "final_n_active": int(led["n_active"].iloc[-1]),
        "final_active": led["active"].iloc[-1],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--strategy", choices=["trend", "dualmom"],
                    default="trend")
    ap.add_argument("--from", dest="start", default="2026-12-12")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--tag", default="oos")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    cal = load_cal()
    led, names, eq = run(cal, a.strategy, a.start, a.end)
    if led.empty:
        print(json.dumps({"tag": a.tag, "strategy": a.strategy,
                          "note": "no rows >= --from yet"}, indent=2))
        return
    led.to_csv(OUT / f"ledger_{a.tag}_{a.strategy}.csv", index=False)
    s = summarize(led, names, eq)
    s.update(tag=a.tag, strategy=a.strategy, start=a.start,
             end=a.end or str(cal.index[-1].date()))
    with open(OUT / f"summary_{a.tag}_{a.strategy}.json", "w") as f:
        json.dump(s, f, indent=2)
    print(json.dumps(s, indent=2))


if __name__ == "__main__":
    main()
