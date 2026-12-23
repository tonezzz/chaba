#!/usr/bin/env python3
"""News-event candidate feeder for the event-study lane (OPS-2596/2607).

Fetches Google News RSS per sector/market query AND per watch ticker,
dedupes, tags each headline with sector/ticker hints, and appends
candidates to data/news_candidates.jsonl for REVIEW — nothing
auto-enters catalog/news_events_*.jsonl. Promotion goes through
news_event_promote.py (CLI) or board-api POST /news-event; the review
surface is GET /news-candidates + the optional --digest card comms.

Feed universe:
  theme feeds  — sector/macro queries (FEEDS below)
  stock feeds  — one query per SET50+held TH ticker (canonical list
                 imported from gold-thb-usd-causality/live/
                 fetch_set50_stocks.py — single source, no copy) and
                 per US instrument in fetch_us_prices.py TICKERS
                 (sector SPDRs + SPY + GLD + AUDUSD=X) with
                 instrument-level queries (bare ETF tickers are noise
                 in news text).

Candidate record adds (OPS-2607):
  cid          sha1("<market>|<norm(title)>")[:12] — promote handle
  ticker_hint  instruments the candidate likely maps to; promote uses
               it to pre-fill catalog baskets

Run: python3 news_event_feeds.py [--dry-run]
     [--market th|us] [--no-stocks] [--digest]
State: data/news_candidates_seen.txt (normalized-title dedupe,
persists across runs on the job host).
"""
import hashlib
import importlib.util
import json
import os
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

REPO = ROOT.parent.parent
SET50_SRC = (REPO / "experiments" / "gold-thb-usd-causality" /
             "live" / "fetch_set50_stocks.py")

# market -> list of {name, q, hl, gl, ceid, tags, tickers?}
# tags are FDI sector_tags / event-study hints, NOT final baskets.
# tickers (optional) are instrument hints -> catalog baskets at promote.
FEEDS = {
    "th": [
        {"name": "set-index", "q": "หุ้นไทย OR SET50 OR ดัชนีหุ้น",
         "hl": "th", "gl": "TH", "ceid": "TH:th", "tags": ["set_index"]},
        {"name": "auto", "q": "ยอดจองรถยนต์ OR มอเตอร์ไซค์ OR Motor Expo",
         "hl": "th", "gl": "TH", "ceid": "TH:th",
         "tags": ["auto_assembly"]},
        {"name": "fdi", "q": "BOI OR การลงทุนต่างชาติ OR FDI ไทย",
         "hl": "th", "gl": "TH", "ceid": "TH:th", "tags": ["fdi"]},
        # OPS-2616: main BOI site is Incapsula-walled for scripted
        # access — site: query is the sanctioned fallback leg; the
        # primary OSOS feed lives in primary_source_feeds.py.
        {"name": "boi", "q": "site:boi.go.th",
         "hl": "th", "gl": "TH", "ceid": "TH:th",
         "tags": ["fdi", "boi"]},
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

# Per-instrument US feeds — query text is the sector/asset name (bare
# ETF tickers like "XLF" are noise in news copy). ticker_hint carries
# the instrument so promote can set baskets directly.
US_STOCK_QUERIES = {
    "SPY": "S&P 500 OR stock market today",
    "XLK": "technology stocks OR semiconductor OR chip stocks",
    "XLE": "oil prices OR energy stocks OR OPEC",
    "XLF": "bank stocks OR interest rates OR Federal Reserve",
    "XLI": "industrial stocks OR aerospace OR infrastructure",
    "XLY": "consumer spending OR retail sales OR auto sales",
    "XLP": "consumer staples OR grocery OR household products",
    "XLV": "healthcare stocks OR FDA OR pharmaceutical",
    "XLB": "materials stocks OR metals OR mining",
    "XLU": "utility stocks OR power grid OR electricity",
    "XLRE": "real estate OR housing market OR REITs",
    "XLC": "media stocks OR telecom OR streaming",
    "GLD": "gold price OR gold ETF OR bullion",
    "AUDUSD=X": "AUD/USD OR Australian dollar OR RBA",
}


def norm(title):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9ก-๙ ]", " ",
                                      (title or "").lower())).strip()


def cid_of(market, title):
    return hashlib.sha1(f"{market}|{norm(title)}".encode()) \
        .hexdigest()[:12]


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def th_stock_tickers():
    """SET50 + held names — canonical list from the gold lab's
    fetch_set50_stocks.py (TICKERS + HELD; indexes excluded)."""
    try:
        mod = _load_module("fetch_set50_stocks", SET50_SRC)
        return sorted(set(mod.TICKERS) | set(mod.HELD))
    except Exception as ex:
        print(f"!! SET50 source {SET50_SRC} unreadable "
              f"({type(ex).__name__}: {ex}) — TH stock feeds skipped",
              flush=True)
        return []


def stock_feeds():
    """Per-ticker feed specs appended onto FEEDS markets.

    TH queries are '<ticker> หุ้น' — bare tickers like OR/TOP/BH return
    celebrity/consumer noise on Google News TH; requiring หุ้น keeps the
    stock context (verified 2026-12-15: 'OR หุ้น' -> OR company coverage,
    bare 'OR' -> variety/lifestyle)."""
    for t in th_stock_tickers():
        yield "th", {"name": f"stock-{t.lower()}", "q": f"{t} หุ้น",
                     "hl": "th", "gl": "TH", "ceid": "TH:th",
                     "tags": [], "tickers": [t]}
    for t, q in US_STOCK_QUERIES.items():
        yield "us", {"name": f"stock-{t.lower().replace('=', '-')}",
                     "q": q, "hl": "en-US", "gl": "US", "ceid": "US:en",
                     "tags": [], "tickers": [t]}


def all_feeds(include_stocks=True):
    """market -> [feed dicts] (theme + optional stock feeds)."""
    out = {m: list(fs) for m, fs in FEEDS.items()}
    if include_stocks:
        for m, f in stock_feeds():
            out.setdefault(m, []).append(f)
    return out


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


def post_digest(board_api, card, records, counts):
    """Card comms digest of this run's new candidates (OPS-2607)."""
    lines = [f"news-event feeds: {len(records)} new candidates "
             f"(th {counts.get('th', 0)}, us {counts.get('us', 0)})"]
    for rec in records[:10]:
        lines.append(f"• [{rec['market']}/{rec['feed']}] "
                     f"{rec['title'][:90]}  cid={rec['cid']}")
    if len(records) > 10:
        lines.append(f"… +{len(records) - 10} more — "
                     "GET /news-candidates?state=unreviewed")
    lines.append("promote: POST /news-event {op:promote,cid,direction,"
                 "baskets?} — direction/baskets human-confirmed")
    text = "\n".join(lines)[:3900]
    body = json.dumps({"id": card, "from": "chaba",
                       "text": text}).encode()
    req = urllib.request.Request(
        board_api.rstrip("/") + "/comment", data=body,
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or b"{}")


def main():
    dry = "--dry-run" in sys.argv
    stocks = "--no-stocks" not in sys.argv
    digest = "--digest" in sys.argv
    market_filter = ""
    if "--market" in sys.argv:
        i = sys.argv.index("--market")
        market_filter = sys.argv[i + 1] if i + 1 < len(sys.argv) else ""
    OUT.mkdir(parents=True, exist_ok=True)
    seen = set(SEEN.read_text().splitlines()) if SEEN.exists() else set()
    feeds = all_feeds(include_stocks=stocks)
    if market_filter:
        feeds = {market_filter: feeds.get(market_filter, [])}
    n_new = 0
    new_records = []
    counts = {}
    for market, flist in feeds.items():
        for feed in flist:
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
                       "tags_hint": feed.get("tags", []),
                       "ticker_hint": feed.get("tickers", []),
                       "cid": cid_of(market, it["title"]), **it}
                if not dry:
                    with open(CAND, "a") as f:
                        f.write(json.dumps(rec, ensure_ascii=False)
                                + "\n")
                n_new += 1
                counts[market] = counts.get(market, 0) + 1
                new_records.append(rec)
                print(f"[{market}/{feed['name']}] {it['title'][:90]}",
                      flush=True)
            time.sleep(0.5)
    if not dry:
        SEEN.write_text("\n".join(sorted(seen)) + "\n")
    print(f"\n{n_new} new candidates -> {CAND}"
          + (" (dry-run)" if dry else ""))
    if digest and not dry and new_records:
        board_api = os.environ.get(
            "BOARD_API", "https://idc03.taila0626a.ts.net:10000")
        card = os.environ.get("NEWS_EVENT_DIGEST_CARD",
                              "lab-news-event-stock-study")
        try:
            res = post_digest(board_api, card, new_records, counts)
            print(f"digest -> {card}: {res.get('message', res)}",
                  flush=True)
        except Exception as ex:
            print(f"!! digest post failed: {type(ex).__name__} {ex}",
                  flush=True)


if __name__ == "__main__":
    main()
