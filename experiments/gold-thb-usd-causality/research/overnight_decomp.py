#!/usr/bin/env python3
"""Overnight vs intraday return decomposition for SET indexes —
sibling of signal_screen_intraday.py, run on tony-dell.

For each index 1h series: split each trading day into overnight gap
(prev day last close -> today first open) and intraday session
(today open -> today close). Reports per index: cumulative + mean
contribution of each component, hit rates, and year-by-year split —
the classic "where do index returns live" check.

Run on tony-dell:
  .venv/bin/python research/overnight_decomp.py \
      --data experiments/gold-thb-usd-causality/data/set_intraday
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

SERIES = ["set_bk_1h", "set50_bk_1h", "set100_bk_1h", "mai_bk_1h"]


def load(path):
    df = pd.read_csv(path)
    df["ts"] = pd.to_datetime(df["ts"], unit="s", utc=True)
    df["date"] = df["ts"].dt.tz_convert("Asia/Bangkok").dt.date
    df["tod"] = df["ts"].dt.tz_convert("Asia/Bangkok").dt.hour \
        + df["ts"].dt.tz_convert("Asia/Bangkok").dt.minute / 60
    return df.sort_values("ts")


def decompose(df):
    """-> DataFrame indexed by trading date with on/oc/idx returns."""
    days = []
    for d, g in df.groupby("date"):
        g = g.sort_values("ts")
        if len(g) < 2:
            continue
        days.append({
            "date": pd.Timestamp(d),
            "open": float(g["open"].iloc[0]),
            "close": float(g["close"].iloc[-1]),
            "n_bars": len(g),
        })
    day = pd.DataFrame(days).set_index("date").sort_index()
    day["on_ret"] = day["open"] / day["close"].shift(1) - 1
    day["oc_ret"] = day["close"] / day["open"] - 1
    day["tot_ret"] = day["close"] / day["close"].shift(1) - 1
    return day.dropna(subset=["on_ret", "oc_ret"])


def summarize(name, day):
    on_cum = (1 + day["on_ret"]).prod() - 1
    oc_cum = (1 + day["oc_ret"]).prod() - 1
    tot_cum = (1 + day["tot_ret"]).prod() - 1
    print(f"\n=== {name} ({len(day)} days, "
          f"{day.index[0].date()}..{day.index[-1].date()}) ===")
    print(f"  cumulative: total {tot_cum*100:+.1f}% | "
          f"overnight {on_cum*100:+.1f}% | intraday {oc_cum*100:+.1f}%")
    print(f"  mean/day : on {day['on_ret'].mean()*1e4:+.1f}bp "
          f"(hit {(day['on_ret']>0).mean():.2f}) | "
          f"oc {day['oc_ret'].mean()*1e4:+.1f}bp "
          f"(hit {(day['oc_ret']>0).mean():.2f})")
    # year split
    day["yr"] = day.index.year
    for yr, g in day.groupby("yr"):
        onc = (1 + g["on_ret"]).prod() - 1
        occ = (1 + g["oc_ret"]).prod() - 1
        print(f"    {yr}: on {onc*100:+6.1f}%  oc {occ*100:+6.1f}%")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    a = ap.parse_args()
    d = Path(a.data)
    for name in SERIES:
        p = d / f"{name}.csv"
        if not p.exists():
            print(f"!! missing {p}")
            continue
        summarize(name.replace("_bk_1h", "").upper(),
                  decompose(load(p)))


if __name__ == "__main__":
    main()
