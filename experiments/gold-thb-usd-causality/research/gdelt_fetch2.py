#!/usr/bin/env python3
"""GDELT DOC 2.0 timeline fetch v2 — theme-scoped, chunked fallback.

Per theme (arg), tries ONE full-range call per mode (2021->now, daily
resolution — timeline modes reach 2017-01-01 per GDELT docs). If the
full-range response is missing/invalid, falls back to YEARLY chunks
(6 chunks x 2 modes = 12 calls max per theme).

Writes /tmp/gdelt_full/{theme}.{mode}[.yYYYY].json — valid JSON only.
Resumable: skips files that exist with data. Heavy 429 backoff; meant
to run under nohup for hours on a clean-ish IP.

Usage: python3 gdelt_fetch2.py <theme>     # xau|thb|set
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
YEARS = [(2021, 2022), (2022, 2023), (2023, 2024), (2024, 2025),
         (2025, 2026), (2026, 2027)]
FULL = ("20210101000000", "20261214000000")

CALLS = {"n": 0}


def get(params, tries=40):
    url = BASE + "?" + urllib.parse.urlencode(params)
    for i in range(tries):
        CALLS["n"] += 1
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=180) as r:
                body = r.read().decode("utf-8", "replace")
            if body.lstrip().startswith("Please limit"):
                raise urllib.error.HTTPError(url, 429, "rate", {}, None)
            return body
        except urllib.error.HTTPError as e:
            if e.code == 429:
                wait = min(90 + 20 * i, 400)
                print(f"  429 c{CALLS['n']} try{i+1} sleep {wait}s",
                      flush=True)
                time.sleep(wait)
                continue
            print(f"  HTTP {e.code}: {e.read()[:200]}", flush=True)
            return None
        except Exception as e:
            print(f"  err {e} sleep 60s", flush=True)
            time.sleep(60)
    return None


def valid(body):
    """JSON with a non-empty timeline payload."""
    if not body:
        return False
    try:
        d = json.loads(body)
    except Exception:
        return False
    tl = d.get("timeline")
    if isinstance(tl, list):
        return any((s.get("data") or []) for s in tl if isinstance(s, dict))
    if isinstance(tl, dict):
        return bool(tl.get("data"))
    return False


def parses(body):
    """Body is JSON with a timeline structure (data may be empty —
    a legitimately quiet period is still a valid answer)."""
    if not body:
        return False
    try:
        d = json.loads(body)
    except Exception:
        return False
    tl = d.get("timeline")
    return isinstance(tl, (list, dict))


def fetch_one(theme, mode, start, end, tag, need_data=False):
    out = OUT / f"{theme}.{mode}{tag}.json"
    if out.exists() and out.stat().st_size > 100:
        try:
            if parses(out.read_text()) and (
                    not need_data or valid(out.read_text())):
                print(f"skip {out.name}", flush=True)
                return True
        except Exception:
            pass
    body = get(dict(query=THEMES[theme], mode=mode, format="json",
                    startdatetime=start, enddatetime=end))
    good = valid(body) if need_data else parses(body)
    if good:
        out.write_text(body)
        print(f"OK {out.name} {len(body)}B", flush=True)
        return True
    print(f"bad/empty {tag or 'full'} {mode} "
          f"({(body or '')[:80]!r})", flush=True)
    return False


def main():
    theme = sys.argv[1] if len(sys.argv) > 1 else "xau"
    if theme not in THEMES:
        print("theme must be one of", list(THEMES), flush=True)
        return
    # pass 1: full-range per mode (need non-empty data to count as OK)
    for mode in MODES:
        ok = fetch_one(theme, mode, *FULL, "", need_data=True)
        time.sleep(15)
        if not ok:
            # pass 2 for this mode: yearly chunks (parseable JSON is
            # enough — an empty year is a real answer, not a failure)
            for y0, y1 in YEARS:
                s = f"{y0}0101000000"
                e = f"{y1}0101000000" if y1 < 2027 else "20261214000000"
                fetch_one(theme, mode, s, e, f".y{y0}")
                time.sleep(15)
    print(f"DONE theme={theme} calls={CALLS['n']}", flush=True)


if __name__ == "__main__":
    main()
