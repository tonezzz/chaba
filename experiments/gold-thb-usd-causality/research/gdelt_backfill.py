#!/usr/bin/env python3
"""GDELT DOC 2.0 timeline backfill — runs on a clean-IP host (omen).

Fetches daily article-count (timelinevolraw) and average-tone
(timelinetone) series per theme for 2021-01 -> now, in monthly chunks,
resumable via a state file. Raw JSON per chunk lands in OUTDIR; a local
post-step (gdelt_build_hist.py) turns them into the lab's
news_sentiment_<asset>_hist.csv files.

Construct NOTE (honesty): this is GDELT's own tone/volume over its
translated global news index — NOT the Google-News-RSS + finance-lexicon
construct of the live collector. See card sentiment-backfill-backtest.

Usage: python3 gdelt_backfill.py [--chunk-days 31] [--themes xau,thb,set]
"""
import argparse
import json
import sys
import time
import urllib.parse
import urllib.request
import urllib.error
from datetime import datetime, timedelta
from pathlib import Path

BASE = "https://api.gdeltproject.org/api/v2/doc/doc"
UA = {"User-Agent": "chaba-research/1.0 (news sentiment backfill; "
                    "contact: chaba lab)"}
OUTDIR = Path("/tmp/gdelt_raw")
STATE = Path("/tmp/gdelt_state.json")

# GDELT DOC query language: OR/AND/parens/quotes. Terms chosen to mirror
# news_sentiment.py ASSETS queries + market-news-feeds.json, tightened
# where a bare word is ambiguous in global news ("bot"->robot, "set"->
# noun). Thai terms included per card spec; GDELT machine-translates
# 65 languages so they mostly reinforce the English matches.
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
PACE_S = 12          # base spacing between successful calls
BACKOFF_429 = [60, 120, 240, 480]   # escalating sleeps on 429
START = datetime(2021, 1, 1)
END = datetime(2026, 12, 13)        # exclusive-ish; last chunk clamps to now


def gdelt(params, tries=8):
    url = BASE + "?" + urllib.parse.urlencode(params)
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=120) as r:
                body = r.read().decode("utf-8", "replace")
            if body.lstrip().startswith("Please limit"):
                raise urllib.error.HTTPError(url, 429, "rate", {}, None)
            return body
        except urllib.error.HTTPError as e:
            if e.code == 429:
                wait = BACKOFF_429[min(i, len(BACKOFF_429) - 1)]
                print(f"    429 try{i+1} sleep {wait}s", flush=True)
                time.sleep(wait)
                continue
            print(f"    HTTP {e.code}: {e.read()[:200]}", flush=True)
            return None
        except Exception as e:
            print(f"    err {e} sleep 45s", flush=True)
            time.sleep(45)
    return None


def chunks(start, end, days):
    cur = start
    while cur < end:
        nxt = min(cur + timedelta(days=days), end)
        yield cur, nxt
        cur = nxt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chunk-days", type=int, default=31)
    ap.add_argument("--themes", default=",".join(THEMES))
    ap.add_argument("--end", default=None,
                    help="YYYY-MM-DD override for last chunk end")
    a = ap.parse_args()
    end = datetime.strptime(a.end, "%Y-%m-%d") if a.end else END
    OUTDIR.mkdir(parents=True, exist_ok=True)
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    themes = [t.strip() for t in a.themes.split(",") if t.strip() in THEMES]

    todo = []
    for theme in themes:
        for c0, c1 in chunks(START, end, a.chunk_days):
            tag = f"{theme}_{c0:%Y%m%d}_{c1:%Y%m%d}"
            if state.get(tag):
                continue
            todo.append((theme, c0, c1, tag))
    print(f"{len(todo)} chunk-fetches pending "
          f"({len(themes)} themes, chunk={a.chunk_days}d)", flush=True)

    for n, (theme, c0, c1, tag) in enumerate(todo, 1):
        rec = {"theme": theme, "start": c0.strftime("%Y%m%d%H%M%S"),
               "end": c1.strftime("%Y%m%d%H%M%S"), "modes": {}}
        for mode in MODES:
            params = dict(query=THEMES[theme], mode=mode, format="json",
                          startdatetime=rec["start"], enddatetime=rec["end"])
            body = gdelt(params)
            (OUTDIR / f"{tag}.{mode}.json").write_text(body or "")
            rec["modes"][mode] = "ok" if body else "fail"
            print(f"[{n}/{len(todo)}] {tag} {mode}: "
                  f"{'ok' if body else 'FAIL'}", flush=True)
            time.sleep(PACE_S)
        state[tag] = rec
        STATE.write_text(json.dumps(state, indent=1))
    print("BACKFILL DONE", flush=True)


if __name__ == "__main__":
    main()
