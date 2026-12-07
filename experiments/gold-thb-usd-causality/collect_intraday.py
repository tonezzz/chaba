#!/usr/bin/env python3
"""Intraday collector for the gold lab — GC=F 5m + 1h bars.

Appends to data/gc_f_5m.csv / data/gc_f_1h.csv (dedupe on epoch ts).
Stdlib only, Yahoo chart API (no key). Same pattern as collect.py.

Yahoo limits (verified 2026-12-07): 5m -> ~30d, 1h -> ~2y.
Schema: ts,open,high,low,close,volume  (ts = epoch seconds UTC)
"""
import csv
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parent
DATA = ROOT / "data"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-lab-collector"}
SYMBOL = "GC=F"

# file -> (interval, period1_days_back)
SERIES = {
    "gc_f_5m.csv": ("5m", 29),    # Yahoo caps 5m near ~30d
    "gc_f_1h.csv": ("1h", 730),   # 1h goes back ~2y
}


def fetch_bars(interval: str, days: int) -> list[list]:
    """Return [[ts,o,h,l,c,v], ...] or raise."""
    p2 = int(time.time()) + 3600
    p1 = p2 - days * 86400
    sym = urllib.parse.quote(SYMBOL)
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
           f"?period1={p1}&period2={p2}&interval={interval}")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.loads(r.read())
    res = d["chart"]["result"][0]
    ts = res.get("timestamp") or []
    q = res["indicators"]["quote"][0]
    out = []
    for i, t in enumerate(ts):
        o, h, l, c = (q[k][i] for k in ("open", "high", "low", "close"))
        v = q.get("volume", [None] * len(ts))[i]
        if c is None:
            continue
        out.append([t, o or c, h or c, l or c, c, v or 0])
    return out


def merge_csv(path: Path, rows: list[list]) -> tuple[int, int]:
    """Dedupe-append on ts. Returns (added, total)."""
    existing = set()
    if path.exists():
        with path.open() as f:
            for r in csv.reader(f):
                if r:
                    existing.add(r[0])
    new = [r for r in rows if str(r[0]) not in existing]
    path.parent.mkdir(parents=True, exist_ok=True)
    newfile = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="") as f:
        w = csv.writer(f)
        if newfile:
            w.writerow(["ts", "open", "high", "low", "close", "volume"])
        for r in new:
            w.writerow(r)
    # count total lines (cheap enough at this size)
    total = sum(1 for _ in path.open()) - 1
    return len(new), total


def main() -> int:
    for fname, (iv, days) in SERIES.items():
        try:
            rows = fetch_bars(iv, days)
        except Exception as e:
            print(f"{fname}: fetch failed: {e}", file=sys.stderr)
            continue
        added, total = merge_csv(DATA / fname, rows)
        print(f"{fname}: +{added} bars (total {total}) [{iv}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
