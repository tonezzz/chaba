#!/usr/bin/env python3
"""DEPRECATED 2027-01-01 — GDELT DOC 2.0 artlist is dead for backfill:
the "Please limit requests to one every 5 seconds" wall persisted
fleet-wide on 2026-12-22 and again on 2027-01-01 (verified from
tony-dell AND idc03 — even a single clean request is refused, a policy
change not our throttle). Use fetch_thb_news_rss.py (Google News RSS
after:/before: idiom, same feeds/gates as news_sentiment.py) for the
thb-news-sentiment-llm-v2 corpus instead. Kept for reference.

Fetch a THB-news article corpus from the GDELT DOC 2.0 API (artlist
mode) for the thb-news-sentiment-llm Colab pack (card OPS-2742).

The live lexicon scorer (news_sentiment.py) only sees ~30h of Google
News RSS; the GDELT tone backfill is per-day aggregate with no titles.
This pulls ARTICLE-level titles so a local LLM on Colab can score them.

GDELT throttles hard (the lab's timeline fetchers document 429 waits of
90-420s) — this reuses their single proven THEME query, ~21-day slices,
and the same escalating backoff. Resumable: each slice writes its own
JSON file under --workdir; re-runs skip non-empty files.

Output: merged JSONL, one article per line:
  {"date": "YYYY-MM-DD", "asset": "thb", "title": str,
   "source": domain, "lang": "en"|"th", "url": str}

Usage (run on tony-dell under nohup — hours, not minutes):
  fetch_thb_news_corpus.py --start 2026-06-01 --end 2026-12-18 \
      --max-per-day 6 --out corpus.jsonl --workdir /tmp/thb_corpus
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.parse
import urllib.request
import urllib.error
from datetime import datetime, timedelta
from pathlib import Path

BASE = "https://api.gdeltproject.org/api/v2/doc/doc"
UA = {"User-Agent": "chaba-research/1.0 (news sentiment backfill)"}

# v2: title-precision fix (2026-12-20). v1 used the lab's broad THEME
# query which matches on FULL TEXT — 1060 articles fetched but only
# ~3% had THB-relevant titles (GDELT artlist has no title-field
# query). Bare "baht"/"บาท" match gold prices, gambling rings,
# unrelated baht mentions. Tightened to phrases that imply FX/macro
# context; "baht" alone kept ONLY inside directional phrases.
THEME = ('("Thai baht" OR "USD/THB" OR "usd thb" OR '
         '"Bank of Thailand" OR "BOT rate" OR "BOT holds" OR '
         '"BOT cuts" OR "baht weakens" OR "baht strengthens" OR '
         '"baht falls" OR "baht rises" OR "baht slides" OR '
         '"baht drops" OR "baht gains" OR "baht outlook" OR '
         '"Thai currency" OR ค่าเงิน OR ค่าเงินบาท)')

THAI_RE = re.compile(r"[ก-๙]")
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
            # GDELT also returns non-JSON error bodies (HTML / plain-text
            # notices) under load — treat them as retryable rate-limits
            # instead of handing garbage to the JSON parser downstream.
            if not body.lstrip()[:1] in "{[":
                raise urllib.error.HTTPError(url, 429, "non-json", {}, None)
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


def slices(start: str, end: str):
    s = datetime.strptime(start, "%Y-%m-%d")
    e = datetime.strptime(end, "%Y-%m-%d") + timedelta(days=1)
    cur = s
    while cur < e:
        nxt = min(cur + timedelta(days=21), e)
        yield (cur.strftime("%Y%m%d000000"), nxt.strftime("%Y%m%d000000"))
        cur = nxt


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--max-per-day", type=int, default=6)
    ap.add_argument("--out", required=True)
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--smoke", action="store_true",
                    help="first slice only, for pipeline testing")
    args = ap.parse_args()

    workdir = Path(args.workdir)
    workdir.mkdir(parents=True, exist_ok=True)

    all_rows = []
    for si, (s, e) in enumerate(slices(args.start, args.end)):
        tag = f"{s[:8]}_{e[:8]}"
        part = workdir / f"slice_{tag}.json"
        if part.exists() and part.stat().st_size > 10:
            print(f"[skip] {tag} already fetched", flush=True)
        else:
            body = get({"query": THEME, "mode": "artlist",
                        "maxrecords": 250, "format": "json",
                        "startdatetime": s, "enddatetime": e})
            if body is None:
                print(f"[fail] {tag} gave up after retries", flush=True)
                continue
            try:
                arts = json.loads(body).get("articles") or []
            except Exception as exc:
                # Do NOT cache a bad-json slice — {"articles": []} would
                # mark it fetched forever (same fix as the SET fetcher,
                # 2026-12-30).
                print(f"[bad json] {tag}: {exc} — slice NOT cached", flush=True)
                time.sleep(30)
                continue
            part.write_text(json.dumps({"articles": arts}))
            print(f"[ok] {tag}: {len(arts)} articles", flush=True)
            time.sleep(30)  # inter-slice pacing on top of retry backoff
        if args.smoke:
            break

    seen = set()
    by_day: dict[str, list] = {}
    for part in sorted(workdir.glob("slice_*.json")):
        try:
            arts = json.loads(part.read_text()).get("articles") or []
        except Exception:
            continue
        for a in arts:
            url = a.get("url") or ""
            if not url or url in seen:
                continue
            seen.add(url)
            title = (a.get("title") or "").strip()
            seendate = a.get("seendate") or ""
            try:
                day = datetime.strptime(seendate[:8], "%Y%m%d").date()
            except ValueError:
                continue
            d = day.isoformat()
            if not (args.start <= d <= args.end):
                continue
            by_day.setdefault(d, []).append({
                "date": d, "asset": "thb", "title": title[:300],
                "source": a.get("domain") or "",
                "lang": "th" if THAI_RE.search(title) else "en",
                "url": url,
            })

    n = 0
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for d in sorted(by_day):
            for r in by_day[d][: args.max_per_day]:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
                n += 1
    print(f"corpus: {n} articles across {len(by_day)} days "
          f"({args.start}..{args.end}) -> {out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
