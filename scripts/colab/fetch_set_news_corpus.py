#!/usr/bin/env python3
"""Fetch a SET-news article corpus from the GDELT DOC 2.0 API (artlist
mode) for the set-news-sentiment-llm Colab pack (card KNB-3724 wave,
SET leg of OPS-2742's THB/SET backfill).

Same proven shape as fetch_thb_news_corpus.py: ~21-day slices, escalating
429 backoff, per-slice resumable JSON under --workdir, merged JSONL out.

SET needs tighter title precision than THB: bare หุ้น/ตลาดหุ้น/ดัชนีหุ้น
match foreign-market wraps (ตลาดหุ้นยุโรป, ดัชนีหุ้นเอเชีย) and bare "SET"
matches unrelated words — GDELT artlist has no title-field query, so the
query uses anchored phrases and every title is post-filtered against
REQUIRE_ANY (Thailand-anchored terms only). Recall is deliberately
conservative; precision beats volume for a sentiment backfill.

Output: merged JSONL, one article per line:
  {"date": "YYYY-MM-DD", "asset": "set", "title": str,
   "source": domain, "lang": "en"|"th", "url": str}

Usage (run on tony-dell under nohup — hours, not minutes):
  fetch_set_news_corpus.py --start 2026-06-01 --end 2026-12-18 \
      --max-per-day 6 --out corpus.jsonl --workdir /tmp/set_corpus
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

# Anchored phrases only — bare หุ้น/ตลาดหุ้น/ดัชนี pull foreign wraps and
# bare "SET" pulls noise. Mirrors the RSS scorer's require_any anchors
# in experiments/gold-thb-usd-causality/news_sentiment.py ASSETS.set.
THEME = (r'("SET index" OR "SET50" OR "SET 50" OR '
         r'"Stock Exchange of Thailand" OR "Thai stock market" OR '
         r'"Thai shares" OR "Thai bourse" OR "set.co.th" OR '
         r'หุ้นไทย OR ดัชนีหุ้นไทย OR ตลาดหุ้นไทย OR '
         r'ตลาดหลักทรัพย์ไทย OR หุ้นในประเทศ OR ตลาด\.set)')

# Title post-filter: at least one Thailand-anchored term must appear.
# Anything matching only generic market words (หุ้น, ดัชนี, SET bare)
# is dropped — those are foreign-market wraps.
REQUIRE_ANY = [
    "set50", "set index", "set 50", "stock exchange of thailand",
    "thai stock", "thai share", "thai bourse", "set.co.th",
    "ตลาด.set", "หุ้นไทย", "ดัชนีหุ้นไทย", "ตลาดหุ้นไทย",
    "ตลาดหลักทรัพย์ไทย", "หุ้นในประเทศ",
]
REQUIRE_RE = [re.compile(p, re.IGNORECASE) for p in REQUIRE_ANY]

# Belt-and-suspenders: titles that DO anchor but are clearly foreign
# wraps get dropped (e.g. "หุ้นไทยในตลาดญี่ปุ่น" style strays are rare;
# the require list already excludes pure-foreign titles).
DROP_RE = re.compile(
    r"ตลาดหุ้น(?!ไทย)|ดัชนีหุ้น(?!ไทย)|หุ้นต่างประเทศ", re.IGNORECASE)

THAI_RE = re.compile(r"[ก-๙]")
CALLS = {"n": 0}


def title_ok(title: str) -> bool:
    t = title.lower()
    if DROP_RE.search(t):
        return False
    return any(r.search(t) for r in REQUIRE_RE)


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
                # Do NOT cache a bad-json slice — writing {"articles": []}
                # marks it fetched forever and silently zeroes the window
                # (hit live 2026-12-30: GDELT returned a non-JSON body
                # after 7x429 retries). Leave the slice absent so the
                # next run retries it.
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
    dropped = kept = 0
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
            if not title_ok(title):
                dropped += 1
                continue
            kept += 1
            seendate = a.get("seendate") or ""
            try:
                day = datetime.strptime(seendate[:8], "%Y%m%d").date()
            except ValueError:
                continue
            d = day.isoformat()
            if not (args.start <= d <= args.end):
                continue
            by_day.setdefault(d, []).append({
                "date": d, "asset": "set", "title": title[:300],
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
          f"({args.start}..{args.end}); title-filter kept {kept} "
          f"dropped {dropped} -> {out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
