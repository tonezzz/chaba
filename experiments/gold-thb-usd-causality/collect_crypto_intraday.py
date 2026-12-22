#!/usr/bin/env python3
"""Crypto 1h collector — Yahoo chart API via collect_set_intraday.fetch_chart.
One-shot backfill (~730d of 1h) for major USD pairs -> data/crypto_intraday/.
Run on tony-dell."""
import sys, os, csv, time
from pathlib import Path

REPO = os.path.expanduser("~/CascadeProjects/chaba")
sys.path.insert(0, f"{REPO}/experiments/trading-strategy-eval")
from collect_set_intraday import fetch_chart, safe_symbol

OUT = Path(os.path.expanduser(
    "~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/crypto_intraday"))
OUT.mkdir(parents=True, exist_ok=True)

SYMBOLS = ["BTC-USD", "ETH-USD", "SOL-USD", "BNB-USD",
           "XRP-USD", "DOGE-USD", "ADA-USD", "LINK-USD"]

def merge_csv(path, rows):
    existing = set()
    if path.exists():
        with path.open() as f:
            for r in csv.reader(f):
                if r and r[0] != "ts":
                    existing.add(r[0])
    new = [r for r in rows if str(r[0]) not in existing]
    newfile = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="") as f:
        w = csv.writer(f)
        if newfile:
            w.writerow(["ts", "open", "high", "low", "close", "volume"])
        w.writerows(new)
    return len(new)

for sym in SYMBOLS:
    try:
        rows, meta = fetch_chart(sym, "1h", 730)
        path = OUT / f"{safe_symbol(sym)}_1h.csv"
        added = merge_csv(path, rows)
        print(sym, "fetched", len(rows), "added", added, flush=True)
    except Exception as e:
        print(sym, "FAIL", str(e)[:120], flush=True)
    time.sleep(1)
print("done ->", OUT)
