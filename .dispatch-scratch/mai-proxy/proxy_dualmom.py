#!/usr/bin/env python3
"""Run MAI dual-momentum exact_rules on proxy price series.

Same rules as score_wave1.evaluate_mai / live/set_paper_trade.py
D_dual_mom: enter long when mom6m(proxy)>0 AND mom6m(USD/THB)<0;
exit when proxy close < SMA200(proxy). 0.15% per side, close fills,
long/flat only.

Usage: proxy_dualmom.py <price_csv> [<price_csv> ...]
Each CSV: date,close(,...) — close column required.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

MOM_N = 126
SMA_N = 200
COST = 0.0015


def load_px(path):
    df = pd.read_csv(path, parse_dates=["date"])
    df = df.set_index("date")
    col = "close" if "close" in df.columns else df.columns[0]
    return df[col].astype(float).sort_index()


def run(px, thb_close, start="2015-06-01", end=None):
    df = pd.DataFrame(index=px.index)
    df["px"] = px
    df["sma200"] = px.rolling(SMA_N).mean()
    df["mom6m"] = px.pct_change(MOM_N)
    t = thb_close.reindex(df.index, method="ffill")
    df["thb_mom6m"] = t.pct_change(MOM_N)
    df = df.dropna(subset=["mom6m", "thb_mom6m", "sma200"])
    if end:
        df = df[df.index <= pd.Timestamp(end)]

    start_ts = pd.Timestamp(start)
    rows, trades = [], []
    pos, entry_px, entry_date = "FLAT", None, None
    equity, prev_px = 1.0, None
    bench0 = None
    for d, row in df.iterrows():
        p = float(row["px"])
        if bench0 is None and d >= start_ts:
            bench0 = p
        if prev_px is not None and pos == "LONG":
            equity *= p / prev_px
        if d < start_ts:
            prev_px = p
            continue
        action = ""
        if pos == "FLAT":
            if row["mom6m"] > 0 and row["thb_mom6m"] < 0:
                pos, entry_px, entry_date = "LONG", p, d
                equity *= 1 - COST
                action = "BUY"
                trades.append((str(d.date()), "BUY", round(p, 4)))
        elif p < row["sma200"]:
            pnl = p / entry_px - 1 - 2 * COST
            equity *= 1 - COST
            action = "SELL"
            trades.append((str(d.date()), "SELL", round(p, 4),
                           round(pnl * 100, 2)))
            pos, entry_px, entry_date = "FLAT", None, None
        bench_eq = p / bench0 if bench0 else np.nan
        rows.append({"date": str(d.date()), "eq": equity,
                     "bench_eq": bench_eq, "pos": pos, "px": p})
        prev_px = p
    led = pd.DataFrame(rows)
    sells = [t for t in trades if t[1] == "SELL"]
    pnls = [t[3] for t in sells]
    eq = led["eq"].astype(float)
    daily = eq.pct_change().dropna()
    yrs = len(led) / 252.0
    total_ret = eq.iloc[-1] - 1
    cagr = eq.iloc[-1] ** (1 / yrs) - 1 if yrs > 0 else np.nan
    sharpe = (daily.mean() / daily.std() * np.sqrt(252)
              if daily.std() else np.nan)
    dd = (eq / eq.cummax() - 1).min()
    bench_ret = led["bench_eq"].iloc[-1] - 1 if bench0 else np.nan
    out = {
        "window": f"{led['date'].iloc[0]}..{led['date'].iloc[-1]}",
        "total_ret_pct": round(total_ret * 100, 2),
        "bench_ret_pct": round(bench_ret * 100, 2),
        "excess_pct": round((total_ret - bench_ret) * 100, 2),
        "cagr_pct": round(cagr * 100, 2),
        "sharpe": round(sharpe, 3),
        "maxdd_pct": round(dd * 100, 2),
        "n_buys": sum(1 for t in trades if t[1] == "BUY"),
        "n_sells": len(sells),
        "win_rate_pct": round(np.mean([p > 0 for p in pnls]) * 100, 1)
        if pnls else None,
        "mean_rt_pct": round(np.mean(pnls), 2) if pnls else None,
        "final_pos": led["pos"].iloc[-1],
        "pct_days_long": round((led["pos"] == "LONG").mean() * 100, 1),
    }
    return out, led, trades


def main():
    data = Path("experiments/gold-thb-usd-causality/data")
    thb = load_px(data / "usd_thb.csv") if (data / "usd_thb.csv").exists() \
        else None
    if thb is None:
        thb = pd.read_csv("experiments/gold-thb-usd-causality/data/usd_thb.csv",
                          parse_dates=["date"]).set_index("date")["close"] \
            .astype(float).sort_index()
    results = {}
    for arg in sys.argv[1:]:
        name = Path(arg).stem
        px = load_px(arg)
        out, led, trades = run(px, thb)
        results[name] = out
        led.to_csv(f"/tmp/led_{name}.csv", index=False)
        print(f"== {name} ==")
        for k, v in out.items():
            print(f"  {k}: {v}")
        print("  trades:", trades[:5], "..." if len(trades) > 5 else "")
    import json
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
