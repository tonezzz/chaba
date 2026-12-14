#!/usr/bin/env python3
"""SET intraday forward collector — Yahoo chart API, stdlib only.

Collects 5m/15m/1h bars for SET50 constituents, TDEX.BK, and the SET/SET50
index feeds. Yahoo only exposes a trailing intraday window, so the value of
this script is forward accumulation: append/dedupe every day and history
survives after Yahoo forgets it.

Default output:
  experiments/gold-thb-usd-causality/data/set_intraday/<symbol>_<interval>.csv

Schema: ts,open,high,low,close,volume — ts is epoch seconds UTC.
"""
import argparse
import csv
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent.parent
DEFAULT_OUT = REPO / "experiments" / "gold-thb-usd-causality" / "data" / "set_intraday"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-set-intraday-collector"}

SET50 = """ADVANC AOT AWC BANPU BBL BCP BDMS BEM BH BJC BTS CBG CCET COM7
CPALL CPF CPN CRC DELTA EGCO GPSC GULF HMPRO IVL KBANK KCE KKP KTB KTC
LH MINT MTC OR OSP PTT PTTEP PTTGC RATCH SCB SCC SCGP TCAP TIDLOR TISCO
TLI TOP TRUE TTB TU VGI WHA""".split()
DEFAULT_SYMBOLS = ["^SET.BK", "^SET50.BK", "TDEX.BK"] + [f"{t}.BK" for t in SET50]
INTERVAL_DAYS = {"5m": 29, "15m": 59, "1h": 730}


def safe_symbol(symbol):
    return symbol.replace("^", "").replace(".", "_").replace("-", "_").lower()


def fetch_bars(symbol, interval, days):
    p2 = int(time.time()) + 3600
    p1 = p2 - days * 86400
    sym = urllib.parse.quote(symbol)
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
           f"?period1={p1}&period2={p2}&interval={interval}")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.loads(r.read())
    err = (d.get("chart") or {}).get("error")
    if err:
        raise RuntimeError(str(err)[:180])
    result = ((d.get("chart") or {}).get("result") or [None])[0]
    if not result:
        return []
    ts = result.get("timestamp") or []
    q = result["indicators"]["quote"][0]
    out = []
    volumes = q.get("volume") or [0] * len(ts)
    for i, t in enumerate(ts):
        try:
            o, h, l, c = (q[k][i] for k in ("open", "high", "low", "close"))
        except (KeyError, IndexError, TypeError):
            continue
        if c is None:
            continue
        out.append([int(t), o if o is not None else c,
                    h if h is not None else c, l if l is not None else c,
                    c, volumes[i] or 0])
    return out


def merge_csv(path, rows):
    existing = set()
    if path.exists():
        with path.open() as f:
            for r in csv.reader(f):
                if r and r[0] != "ts":
                    existing.add(r[0])
    new = [r for r in rows if str(r[0]) not in existing]
    path.parent.mkdir(parents=True, exist_ok=True)
    newfile = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="") as f:
        w = csv.writer(f)
        if newfile:
            w.writerow(["ts", "open", "high", "low", "close", "volume"])
        w.writerows(new)
    total = 0
    with path.open() as f:
        total = max(0, sum(1 for _ in f) - 1)
    return len(new), total


def one(symbol, interval, outdir):
    days = INTERVAL_DAYS[interval]
    rows = fetch_bars(symbol, interval, days)
    path = Path(outdir) / f"{safe_symbol(symbol)}_{interval}.csv"
    added, total = merge_csv(path, rows)
    first = datetime.fromtimestamp(rows[0][0], timezone.utc).isoformat() if rows else None
    last = datetime.fromtimestamp(rows[-1][0], timezone.utc).isoformat() if rows else None
    return {"symbol": symbol, "interval": interval, "rows_fetched": len(rows),
            "rows_added": added, "rows_total": total, "first_ts": first,
            "last_ts": last, "path": str(path)}


def write_manifest(outdir, results, started):
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "started_at": started,
        "source": "yahoo chart API",
        "schema": "ts,open,high,low,close,volume; ts epoch seconds UTC",
        "results": results,
        "errors": [r for r in results if r.get("error")],
        "series_ok": sum(1 for r in results if not r.get("error") and r.get("rows_fetched")),
        "series_attempted": len(results),
    }
    path = Path(outdir) / "_manifest.json"
    path.write_text(json.dumps(payload, indent=2) + "\n")
    return payload


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default=str(DEFAULT_OUT))
    ap.add_argument("--symbols", default=",".join(DEFAULT_SYMBOLS),
                    help="comma-separated Yahoo symbols")
    ap.add_argument("--intervals", default="5m,15m,1h")
    ap.add_argument("--sleep", type=float, default=0.12)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    symbols = [s.strip() for s in args.symbols.split(",") if s.strip()]
    intervals = [s.strip() for s in args.intervals.split(",") if s.strip()]
    bad_iv = [iv for iv in intervals if iv not in INTERVAL_DAYS]
    if bad_iv:
        raise SystemExit(f"unsupported intervals: {bad_iv}; choose {sorted(INTERVAL_DAYS)}")
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    results = []
    for sym in symbols:
        for iv in intervals:
            if args.dry_run:
                results.append({"symbol": sym, "interval": iv, "dry_run": True})
                continue
            try:
                res = one(sym, iv, args.outdir)
                print(f"{sym} {iv}: +{res['rows_added']} / total {res['rows_total']}")
            except Exception as e:
                res = {"symbol": sym, "interval": iv, "error": str(e)[:240]}
                print(f"{sym} {iv}: ERROR {res['error']}", file=sys.stderr)
            results.append(res)
            time.sleep(args.sleep)
    payload = write_manifest(args.outdir, results, started)
    print(json.dumps({"series_ok": payload["series_ok"],
                      "series_attempted": payload["series_attempted"],
                      "errors": len(payload["errors"]),
                      "outdir": args.outdir}, indent=2))
    return 1 if payload["errors"] and payload["series_ok"] == 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
