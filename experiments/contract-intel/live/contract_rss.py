#!/usr/bin/env python3
"""contract_rss.py — news-wire contract/project signal collector.

Card contract-intelligence-pipeline-governmen-b10102 (OPS-2449).
Spec source #4: news wires are SECONDARY context (lower priority than
SET disclosures and e-GP) — they catch contract news before/without a
formal filing and cover private projects (malls, hotels, factories)
that never hit procurement portals.

FEEDS (verified reachable 2026-12-15, plain GET, no auth):
  The Standard        https://thestandard.co/feed/          (th)
  Bangkok Post biz    https://www.bangkokpost.com/rss/data/business.xml (en)

Items are keyword-filtered (contract/project/development terms, TH+EN)
and stored as type=news_context — context for the catalog, NOT a
disclosure. Symbol matching happens downstream in contract_scan.py
(English names match RSS text directly; Thai names via the SET names
cache).

Extending coverage = adding a row to FEEDS (Tony's "ever expanding
coverage systematically" — see contract_sources.json for the registry
pattern this follows).

Usage:
  python3 contract_rss.py [--dry-run]
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract_store as store  # noqa: E402

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
PACE = 3.0

FEEDS = [
    {"id": "thestandard", "name": "The Standard RSS",
     "url": "https://thestandard.co/feed/", "lang": "th"},
    {"id": "bangkokpost", "name": "Bangkok Post Business RSS",
     "url": "https://www.bangkokpost.com/rss/data/business.xml",
     "lang": "en"},
]

# contract/project signal keywords — deliberately broad on the
# project side (mall/hotel/factory construction IS in scope per Tony's
# 2026-12-14 scope expansion) but requires a development/contract verb
# or noun so pure market commentary doesn't flood the catalog.
KW_PROJECT = [
    "โครงการ", "project", "construction", "developer", "development",
    "groundbreak", "เปิดตัว", "ก่อสร้าง", "สัญญา", "ประมูล",
    "ลงทุน", "invest", "hotel", "resort", "mall", "คอนโด", "condo",
    "factory", "โรงงาน", "airport", "สนามบิน",
]
KW_CONTRACT = [
    "contract", "award", "win", "bid", "procurement", "ลงนาม",
    "MOU", "memora", "partnership", "ความร่วมมือ", "concession",
    "ผู้รับเหมา", "จัดซื้อจัดจ้าง", "tor", "e-bidding",
]
STRONG = re.compile(
    "|".join(re.escape(k) for k in KW_CONTRACT), re.I)
PROJECTISH = re.compile(
    "|".join(re.escape(k) for k in KW_PROJECT), re.I)

# light EN sector hints for RSS items (govradar/SET carry the Thai
# taxonomy; RSS is mostly English)
EN_SECTOR = [
    (["construction", "contractor", "civil", "infrastructure"],
     ["construction"]),
    (["property", "real estate", "condo", "mall", "hotel", "resort",
      "developer"], ["property"]),
    (["energy", "power", "solar", "utility", "utilities"],
     ["energy", "utilities"]),
    (["airport", "rail", "highway", "motorway", "port", "logistics",
      "transport"], ["transport"]),
    (["hospital", "health", "pharma", "medical"], ["healthcare"]),
    (["factory", "industrial", "manufactur", "estate"], ["industrial"]),
    (["bank", "finance", "insurance", "fintech"], ["finance"]),
    (["it", "software", "digital", "tech", "telecom"], ["it"]),
]

TAG = re.compile(r"<[^>]+>")


def fetch(url: str, timeout: int = 30, retries: int = 2) -> str:
    last = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            last = e
            if attempt < retries:
                time.sleep(5 * (attempt + 1))
                continue
    raise last


def strip_html(s: str) -> str:
    return html.unescape(TAG.sub(" ", s or "")).strip()


def parse_date(s: str):
    if not s:
        return None
    try:
        return parsedate_to_datetime(s).date().isoformat()
    except Exception:
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(s.strip()[:25], fmt).date().isoformat()
        except Exception:
            continue
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    return m.group(0) if m else None


def sectors_for(text: str):
    out = []
    low = text.lower()
    for kws, tags in EN_SECTOR:
        if any(k in low for k in kws):
            out.extend(tags)
    return list(dict.fromkeys(out)) or ["other"]


def items_from_feed(feed: dict, xml_text: str):
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        print(f"  RSS parse fail {feed['id']}: {e}", file=sys.stderr)
        return []
    ns = {"c": "http://purl.org/rss/1.0/modules/content/"}
    out = []
    for it in root.iter("item"):
        g = lambda tag: (it.findtext(tag) or "").strip()  # noqa: E731
        title = strip_html(g("title"))
        link = g("link") or g("{http://purl.org/rss/1.0/modules/content/}"
                               "encoded") or ""
        desc = strip_html(g("description"))
        enc = it.findtext("c:encoded", namespaces=ns) or ""
        body = strip_html(enc) or desc
        date = parse_date(g("pubDate") or g("dc:date") or
                          g("{http://purl.org/dc/elements/1.1/}date"))
        text = f"{title} {desc} {body[:500]}"
        low = text.lower()
        n_proj = sum(1 for k in KW_PROJECT if k.lower() in low)
        # contract/procurement term alone is enough; otherwise require
        # >=2 project-context hits (kills single-word noise like
        # "project" in sports/tech copy)
        if not (STRONG.search(text) or n_proj >= 2):
            continue
        out.append({
            "event_date": date,
            "type": "news_context",
            "issuer": feed["name"],
            "agency": None,
            "sector_tags": sectors_for(text),
            "headline": title[:300],
            "project_type": None,
            "stage": "news",
            "source": f"rss_{feed['id']}",
            "source_name": feed["name"],
            "source_url": link,
            "raw_ref": link,
            "raw": {"feed": feed["id"], "lang": feed["lang"],
                    "desc": desc[:800], "pubDate": g("pubDate")},
        })
    return out


def collect(dry_run=False):
    conn = None if dry_run else store.connect()
    stats = {"feeds": 0, "items": 0, "matched": 0, "new": 0, "merged": 0,
             "errors": []}
    for feed in FEEDS:
        try:
            xml_text = fetch(feed["url"])
        except Exception as e:  # noqa: BLE001
            stats["errors"].append(f"{feed['id']}: {e}")
            print(f"  FEED FAIL {feed['id']}: {e}", file=sys.stderr)
            continue
        stats["feeds"] += 1
        items = items_from_feed(feed, xml_text)
        stats["items"] += len(items)
        stats["matched"] += sum(1 for _ in items)
        for ev in items:
            if dry_run:
                stats["new"] += 1
                continue
            try:
                r = store.upsert(conn, ev)
                stats[r] += 1
            except Exception as e:  # noqa: BLE001
                stats["errors"].append(f"{feed['id']}: {e}")
        print(f"  {feed['id']:14s} matched={len(items)}", flush=True)
        time.sleep(PACE)
    if conn is not None:
        store.export_jsonl()
        conn.close()
    return stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    stats = collect(dry_run=a.dry_run)
    print("RSS DONE", json.dumps(stats, ensure_ascii=False))


if __name__ == "__main__":
    main()
