#!/usr/bin/env python3
"""Full-range GDELT DOC 2.0 timeline fetch — one call per theme x mode.

Timeline modes reach back to 2017-01-01 (GDELT docs + live-verified);
a single call can span the whole 2021->now window at daily resolution.
Runs on whatever host it's invoked on; writes /tmp/gdelt_full/*.json.
Heavy backoff for the aggressive 429 throttle. Resumable: skips chunks
already saved non-empty.
"""
import json
import sys
import time
import urllib.parse
import urllib.request
import urllib.error
from pathlib import Path

BASE = "https://api.gdeltproject.org/api/v2/doc/doc"
UA = {"User-Agent": "chaba-research/1.0 (news sentiment backfill)"}
OUT = Path("/tmp/gdelt_full")
OUT.mkdir(parents=True, exist_ok=True)

THEMES = {
    "xau": '("gold price" OR "spot gold" OR "gold futures" OR bullion '
           'OR xau OR "gold rate" OR ราคาทอง)',
    "thb": '("USD/THB" OR "usd thb" OR "Thai baht" OR baht OR '
           '"Bank of Thailand" OR "BOT rate" OR ค่าเงินบาท)',
    "set": '("SET index" OR SET50 OR "set50" OR "Stock Exchange of '
           'Thailand" OR "Thai stock market" OR "Thai shares" OR '
            'หุ้นไทย)',
}
MODES = ["timelinevolraw", "timelinetone"]
START = "20210101000000"
END = "20261214000000"


def get(params, tries=30):
    url = BASE + "?" + urllib.parse.urlencode(params)
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=180) as r:
                body = r.read().decode("utf-8", "replace")
            if body.lstrip().startswith("Please limit"):
                raise urllib.error.HTTPError(url, 429, "rate", {}, None)
            return body
        except urllib.error.HTTPError as e:
            if e.code == 429:
                wait = min(90 + 30 * i, 420)
                print(f"  429 try{i+1} sleep {wait}s", flush=True)
                time.sleep(wait)
                continue
            print(f"  HTTP {e.code}: {e.read()[:200]}", flush=True)
            return None
        except Exception as e:
            print(f"  err {e} sleep 60s", flush=True)
            time.sleep(60)
    return None


def main():
    only = sys.argv[1].split(",") if len(sys.argv) > 1 else None
    for theme, q in THEMES.items():
        if only and theme not in only:
            continue
        for mode in MODES:
            out = OUT / f"{theme}.{mode}.json"
            if out.exists() and out.stat().st_size > 100:
                print(f"skip {out.name} (exists)", flush=True)
                continue
            print(f">>> {theme} {mode}", flush=True)
            body = get(dict(query=q, mode=mode, format="json",
                            startdatetime=START, enddatetime=END))
            if body:
                out.write_text(body)
                print(f"  saved {len(body)}B", flush=True)
            else:
                print(f"  FAILED {theme} {mode}", flush=True)
            time.sleep(20)
    print("FULL FETCH DONE", flush=True)


if __name__ == "__main__":
    main()
