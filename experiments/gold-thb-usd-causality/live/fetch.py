#!/usr/bin/env python3
"""Fetch THB=X + DX-Y.NYB intraday/daily history from Yahoo for hypothesis eval."""
import csv, json, sys, time, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path

DATA = Path("data")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-gold-eval"}

def fetch(sym, interval, p1, p2):
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}"
           f"?period1={p1}&period2={p2}&interval={interval}")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.load(r)
    res = d["chart"]["result"][0]
    ts = res.get("timestamp") or []
    q = res["indicators"]["quote"][0]
    out = []
    for i, t in enumerate(ts):
        o,h,l,c = (q[k][i] for k in ("open","high","low","close"))
        v = (q.get("volume") or [None]*len(ts))[i]
        if c is None: continue
        out.append([t, o if o is not None else c, h if h is not None else c,
                    l if l is not None else c, c, v or 0])
    return out

def save(fname, rows):
    p = DATA / fname
    exist = set()
    if p.exists():
        with p.open() as f:
            for r in csv.reader(f):
                if r: exist.add(r[0])
    new = [r for r in rows if str(r[0]) not in exist]
    with p.open("a", newline="") as f:
        w = csv.writer(f)
        if not p.exists() or p.stat().st_size == 0:
            w.writerow(["ts","open","high","low","close","volume"])
        for r in new: w.writerow(r)
    print(f"{fname}: +{len(new)} (fetched {len(rows)})")

now = int(time.time()) + 3600
jobs = [
    ("thb_x_1h.csv",  "THB=X",     "1h",  now - 200*86400),
    ("thb_x_15m.csv", "THB=X",     "15m", now - 29*86400),
    ("dxy_1h.csv",    "DX-Y.NYB",  "1h",  now - 200*86400),
    ("dxy_1d.csv",    "DX-Y.NYB",  "1d",  now - 4000*86400),
]
for fname, sym, iv, p1 in jobs:
    try:
        rows = fetch(sym, iv, p1, now)
        if rows:
            t0 = datetime.fromtimestamp(rows[0][0], timezone.utc)
            t1 = datetime.fromtimestamp(rows[-1][0], timezone.utc)
            print(f"  {sym} {iv}: {len(rows)} bars {t0:%Y-%m-%d %H:%M} -> {t1:%Y-%m-%d %H:%M} UTC")
        save(fname, rows)
        time.sleep(0.5)
    except Exception as e:
        print(f"ERR {fname}: {e}", file=sys.stderr)
