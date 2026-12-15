#!/usr/bin/env python3
"""Harvest Yahoo Finance dividend + split events for SET symbols.

Deep-history companion to the SET factsheet API CA harvest (card
trading-corporate-action-total-return): the SET
/api/set/stock/<t>/corporate-action* endpoints only reach ~2021, while
Yahoo's chart `events=div,splits` carries cash dividends back to ~2004
and share-multiplier events (splits AND Thai stock dividends, which
Yahoo reports as splits — e.g. COM7 2022-03-11 "2:1" == SET XD(ST)
"1:1") back to listing. Stdlib only, no Incapsula.

Output: data/set_yahoo_events/<T>.json
  {"symbol","fetched_at","dividends":[{date,amount}],
   "splits":[{date,numerator,denominator,ratio}]}
Resumable: existing non-empty files are skipped unless --refresh.

Usage (from experiments/gold-thb-usd-causality/):
  python3 live/fetch_yahoo_events.py --symbols-dir data/set_pit_stocks
  python3 live/fetch_yahoo_events.py --tickers CPALL,KBANK --refresh
"""
import argparse
import json
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "set_yahoo_events"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-lab-collector"}
INDEX_TICKERS = {"SET", "SET50", "SET100", "SETHD", "MAI"}


def iso_date(epoch):
    return datetime.fromtimestamp(int(epoch), tz=timezone.utc) \
        .date().isoformat()


def fetch(symbol, retries=3):
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           f"{symbol}.BK?interval=1d&range=max&events=div,splits")
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=60) as r:
                d = json.load(r)
            res = ((d.get("chart") or {}).get("result") or [None])[0]
            if res is None:
                err = ((d.get("chart") or {}).get("error") or {})
                last = f"yahoo error {err.get('code')}: {err.get('description')}"
                if err.get("code") == "Not Found":
                    return None, last
                time.sleep(2 * (attempt + 1))
                continue
            ev = res.get("events") or {}
            divs = [
                {"date": iso_date(v["date"]), "amount": v.get("amount")}
                for v in sorted((ev.get("dividends") or {}).values(),
                                key=lambda x: x["date"])
            ]
            splits = [
                {"date": iso_date(v["date"]),
                 "numerator": v.get("numerator"),
                 "denominator": v.get("denominator"),
                 "ratio": v.get("splitRatio")}
                for v in sorted((ev.get("splits") or {}).values(),
                                key=lambda x: x["date"])
            ]
            return {"symbol": symbol,
                    "fetched_at": datetime.now(timezone.utc)
                    .isoformat(timespec="seconds"),
                    "dividends": divs, "splits": splits}, None
        except Exception as e:
            last = f"{type(e).__name__}: {str(e)[:120]}"
            time.sleep(2 * (attempt + 1))
    return None, last


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols-dir", default=None)
    ap.add_argument("--tickers", default=None)
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--sleep", type=float, default=0.4)
    args = ap.parse_args()

    if args.tickers:
        ts = [t.strip().upper() for t in args.tickers.split(",")
              if t.strip()]
    elif args.symbols_dir:
        ts = sorted(p.stem.upper()
                    for p in Path(args.symbols_dir).glob("*.csv")
                    if p.stem.upper() not in INDEX_TICKERS)
    else:
        raise SystemExit("need --symbols-dir or --tickers")

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    stats = {"ok": 0, "skip": 0, "empty": 0, "fail": 0}
    fails = []
    for i, t in enumerate(ts):
        fp = outdir / f"{t}.json"
        if not args.refresh and fp.exists() and fp.stat().st_size > 10:
            stats["skip"] += 1
            continue
        payload, err = fetch(t)
        if payload is None:
            stats["fail"] += 1
            fails.append(f"{t}({err})")
            print(f"[{i+1}/{len(ts)}] {t}: FAIL {err}", flush=True)
        else:
            if not payload["dividends"] and not payload["splits"]:
                stats["empty"] += 1
            else:
                stats["ok"] += 1
            fp.write_text(json.dumps(payload))
        if (i + 1) % 25 == 0 or i + 1 == len(ts):
            print(f"[{i+1}/{len(ts)}] stats={json.dumps(stats)}",
                  flush=True)
        time.sleep(args.sleep)
    print("yahoo events:", json.dumps(stats), flush=True)
    if fails:
        print("failures:", "; ".join(fails[:40]), flush=True)


if __name__ == "__main__":
    main()
