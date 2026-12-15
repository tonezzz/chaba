#!/usr/bin/env python3
"""News-event candidate feeder for the event-study lane (OPS-2596).

Fetches Google News RSS per sector/market query, dedupes, tags each
headline with sector hints, and appends candidates to
data/news_candidates.jsonl for REVIEW — nothing auto-enters
catalog/news_events_*.jsonl. Promotion is a human/agent decision:
pick a candidate, set date/direction/baskets, append to the catalog,
rerun news_event_study.py.

Stdlib only — runs on any host with python3.

Run: python3 news_event_feeds.py [--hours N] [--dry-run]
State: data/news_candidates_seen.txt (normalized-title dedupe,
persists across runs on the job host).
"""
import json
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data"
CAND = OUT / "news_candidates.jsonl"
SEEN = OUT / "news_candidates_seen.txt"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-lab-collector"}

# market -> list of {name, q, hl, gl, ceid, tags}
# tags are FDI sector_tags / event-study hints, NOT final baskets.
FEEDS = {
    "th": [
        {"name": "set-index", "q": "หุ้นไทย OR SET50 OR ดัชนีหุ้น",
         "hl": "th", "gl": "TH", "ceid": "TH:th", "tags": ["set_index"]},
        {"name": "auto", "q": "ยอดจองรถยนต์ OR มอเตอร์ไซค์ OR Motor Expo",
         "hl": "th", "gl": "TH", "ceid": "TH:th",
         "tags": ["auto_assembly"]},
        {"name": "fdi", "q": "BOI OR การลงทุนต่างชาติ OR FDI ไทย",
         "hl": "th", "gl": "TH", "ceid": "TH:th", "tags": ["fdi"]},
        {"name": "macro", "q": "ดอกเบี้ย OR ธนาคารแห่งประเทศไทย OR เศรษฐกิจไทย",
         "hl": "th", "gl": "TH", "ceid": "TH:th", "tags": ["macro_thb"]},
        {"name": "property", "q": "อสังหาริมทรัพย์ OR ก่อสร้าง OR โรงงาน",
         "hl": "th", "gl": "TH", "ceid": "TH:th",
         "tags": ["construction", "estates"]},
        {"name": "tourism", "q": "การท่องเที่ยว OR โรงแรม OR นักท่องเที่ยว",
         "hl": "th", "gl": "TH", "ceid": "TH:th", "tags": ["tourism"]},
        {"name": "energy", "q": "น้ำมัน OR พลังงาน OR ก๊าซ",
         "hl": "th", "gl": "TH", "ceid": "TH:th",
         "tags": ["petrochemical", "utilities"]},
        {"name": "fx-gold", "q": "ค่าเงินบาท OR ราคาทอง",
         "hl": "th", "gl": "TH", "ceid": "TH:th",
         "tags": ["fx_thb", "gold_thb"]},
    ],
    "us": [
        {"name": "macro", "q": "Federal Reserve OR interest rates OR inflation",
         "hl": "en-US", "gl": "US", "ceid": "US:en",
         "tags": ["macro_us"]},
        {"name": "auto", "q": "auto sales OR EV sales OR motor show bookings",
         "hl": "en-US", "gl": "US", "ceid": "US:en",
         "tags": ["autos_us"]},
        {"name": "gold-cb", "q": "gold price OR bullion OR central bank gold",
         "hl": "en-US", "gl": "US", "ceid": "US:en",
         "tags": ["gold", "cb_policy"]},
        {"name": "tech-ai", "q": "semiconductor OR AI data center OR capex",
         "hl": "en-US", "gl": "US", "ceid": "US:en",
         "tags": ["tech"]},
        {"name": "trade", "q": "tariff OR trade war OR sanctions",
         "hl": "en-US", "gl": "US", "ceid": "US:en",
         "tags": ["trade"]},
    ],
}


def norm(title):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9ก-๙ ]", " ",
                                      title.lower())).strip()


def fetch_rss(feed):
    url = ("https://news.google.com/rss/search?q="
           + urllib.request.quote(feed["q"])
           + f"&hl={feed['hl']}&gl={feed['gl']}&ceid={feed['ceid']}")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        root = ET.fromstring(r.read())
    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        pub = (it.findtext("pubDate") or "").strip()
        src = ""
        for s in it.iter("source"):
            src = (s.text or "").strip()
        if title:
            items.append({"title": title, "url": link, "pub": pub,
                          "source": src})
    return items


def main():
    dry = "--dry-run" in sys.argv
    OUT.mkdir(parents=True, exist_ok=True)
    seen = set(SEEN.read_text().splitlines()) if SEEN.exists() else set()
    n_new = 0
    for market, feeds in FEEDS.items():
        for feed in feeds:
            try:
                items = fetch_rss(feed)
            except Exception as ex:
                print(f"[{market}/{feed['name']}] fetch failed: "
                      f"{type(ex).__name__} {ex}", flush=True)
                continue
            for it in items:
                key = norm(it["title"])
                if not key or key in seen:
                    continue
                seen.add(key)
                rec = {"fetched_at": datetime.now(timezone.utc)
                       .isoformat(timespec="seconds"),
                       "market": market, "feed": feed["name"],
                       "tags_hint": feed["tags"], **it}
                if not dry:
                    with open(CAND, "a") as f:
                        f.write(json.dumps(rec, ensure_ascii=False)
                                + "\n")
                n_new += 1
                print(f"[{market}/{feed['name']}] {it['title'][:90]}",
                      flush=True)
            time.sleep(0.5)
    if not dry:
        SEEN.write_text("\n".join(sorted(seen)) + "\n")
    print(f"\n{n_new} new candidates -> {CAND}"
          + (" (dry-run)" if dry else ""))


if __name__ == "__main__":
    main()
