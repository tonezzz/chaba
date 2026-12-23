#!/usr/bin/env python3
"""Thai-language news harvest for event-study catalog v2 (OPS-2719).

GDELT artlist replacement: the 2026-12-19 GDELT backfill for
OPS-2696/2697/2698 catalog v2 died on GDELT's ~1req/few-min/IP throttle
(hours of 429 backoff, 0 articles). This script harvests the same event
classes from Google News RSS instead — verified 2026-12-20 to reach
back to at least 2016 via after:/before: operators (2020 layoffs=44
hits, 2024 contracts=54 hits on yearly windows).

Feeds catalog v2 for:
  layoffs   -> experiments/event-layoffs-th   (OPS-2698)
  eia       -> experiments/event-eia-th       (OPS-2696)
  boi       -> experiments/event-contracts-th (OPS-2697, BOI leg)
  contracts -> experiments/event-contracts-th (OPS-2697)

Output: data/news_harvest_th.jsonl, one record per article:
  {date, source, headline, url, tickers[], class, catalog, query,
   window{start,end}, fetched_at}
(`tickers` = SET-universe symbols matched in the headline; the spec's
optional `ticker?` field — list form because one headline can name
several companies.)

Resumable + paced:
  - data/state.json   completed/failed fetch units (query x window,
                      auto-bisected under the ~100-item RSS cap)
  - data/seen.txt     normalized headline|source dedupe, appended live
  - --interval s      min seconds between request starts (default 3)
  - HTTP 429/5xx/timeout -> exponential backoff, unit stays un-done
    and is retried on the next run
  - --budget-min N    wall-clock stop (finished units stay done)

Run:
  python3 harvest.py                          # full plan 2018->now
  python3 harvest.py --from 2024-01-01 --classes layoffs,contracts
  python3 harvest.py --status                 # progress only
  python3 harvest.py --max-units 5 --dry-run  # smoke test
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data"
OUT_JSONL = OUT / "news_harvest_th.jsonl"
STATE = OUT / "state.json"
SEEN = OUT / "seen.txt"

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) "
                    "chaba-event-harvest/1.0"}
RSS = "https://news.google.com/rss/search"
CACHE = OUT / "rss_cache"

# Google News RSS returns ~100 items max per query — at/above this we
# bisect the window. Measured cap is 100; 95 leaves margin.
RSS_CAP = 95
MIN_SPAN_DAYS = 14

# Query plan. lang th -> ceid TH:th (Thai-language Thai news);
# lang en -> ceid TH:en (English-language Thai news, Bangkok Post /
# The Nation / Reuters TH). class -> catalog dir it feeds.
QUERIES = [
    # --- layoffs -> event-layoffs-th (factory closure / layoffs /
    #     strikes; labor events are NOT SET disclosures so news is the
    #     only systematic source)
    {"class": "layoffs", "lang": "th",
     "q": "ปิดโรงงาน เลิกจ้าง"},
    {"class": "layoffs", "lang": "th",
     "q": "(ส่งเลิกจ้าง OR เลิกจ้าง) (พนักงาน OR ลูกจ้าง OR คนงาน)"},
    {"class": "layoffs", "lang": "th",
     "q": "(นัดหยุดงาน OR สไตร์ก) (สหภาพ OR พนักงาน OR โรงงาน) ไทย"},
    {"class": "layoffs", "lang": "th",
     "q": "ปิดกิจการ โรงงาน"},
    {"class": "layoffs", "lang": "en",
     "q": "(factory closure OR plant closure OR mass layoff) Thailand"},
    # --- eia -> event-eia-th (EIA/EHIA approvals+rejections, court
    #     rulings, pollution enforcement; Map Ta Phut cluster incl.)
    {"class": "eia", "lang": "th",
     "q": "(EIA OR EHIA) (เห็นชอบ OR อนุมัติ OR ไม่ผ่าน OR รายงาน)"},
    {"class": "eia", "lang": "th",
     "q": "รายงาน EIA"},
    {"class": "eia", "lang": "th",
     "q": "(ศาลปกครอง OR ศาลฎีกา) (EIA OR EHIA OR สิ่งแวดล้อม)"},
    {"class": "eia", "lang": "th",
     "q": "(มลพิษ OR น้ำเสีย OR อากาศเสีย) โรงงาน"},
    {"class": "eia", "lang": "th",
     "q": "มาบตาพุด"},
    {"class": "eia", "lang": "en",
     "q": "(EIA OR EHIA OR \"environmental impact\") Thailand "
          "(approval OR rejected OR court)"},
    # --- boi -> event-contracts-th BOI leg (government approvals,
    #     not company filings — OSOS feed covers recent; this backfills)
    {"class": "boi", "lang": "th",
     "q": "BOI ส่งเสริมการลงทุน"},
    {"class": "boi", "lang": "th",
     "q": "(คณะกรรมการส่งเสริมการลงทุน OR บอร์ด BOI) "
          "(อนุมัติ OR เห็นชอบ OR โครงการ)"},
    {"class": "boi", "lang": "th",
     "q": "สิทธิประโยชน์ BOI"},
    {"class": "boi", "lang": "en",
     "q": "(\"Board of Investment\" OR BOI) Thailand "
          "(promotion OR incentive OR approval)"},
    # --- contracts -> event-contracts-th (contract wins, bid wins,
    #     signing ceremonies — industrial scope to stay off generic
    #     M&A/finance noise)
    {"class": "contracts", "lang": "th",
     "q": "(ได้สัญญา OR คว้าสัญญา) "
          "(โรงงาน OR โครงการ OR ก่อสร้าง OR ผลิต)"},
    {"class": "contracts", "lang": "th",
     "q": "(เซ็นสัญญา OR ลงนามสัญญา) "
          "(โรงงาน OR โครงการ OR ก่อสร้าง OR ผลิตภัณฑ์)"},
    {"class": "contracts", "lang": "th",
     "q": "(ชนะประมูล OR ได้รับสิทธิ์ประมูล) "
          "(โรงงาน OR โครงการ OR ก่อสร้าง)"},
    {"class": "contracts", "lang": "en",
     "q": "(contract win OR wins contract OR signs contract) Thailand "
          "(factory OR plant OR construction OR EPC)"},
]

CLASS_CATALOG = {
    "layoffs": "event-layoffs-th",
    "eia": "event-eia-th",
    "boi": "event-contracts-th",
    "contracts": "event-contracts-th",
}

LANGS = {
    "th": {"hl": "th", "gl": "TH", "ceid": "TH:th"},
    "en": {"hl": "en", "gl": "TH", "ceid": "TH:en"},
}

# All-caps Latin tokens that collide with tickers but are almost never
# the company in news text (SET index, regulator, event jargon).
TICKER_STOP = {"SET", "BOI", "EIA", "EHIA", "PPA", "ESG", "GDP", "CPI",
               "URL", "API", "FAQ", "CEO", "CFO", "IR", "PR", "TV",
               "PM", "AD", "GO", "IT", "GS", "TRUE"}
# NOTE: TRUE is a real SET ticker — kept in stop only for bare-token
# matching; explicit [(TRUE)] bracket mentions still resolve.
TICKER_BRACKET_STOP = TICKER_STOP - {"TRUE"}

RE_BRACKET = re.compile(r"[\(\[]\s*([A-Za-z]{2,5})\s*[\)\]]")
RE_TOKEN = re.compile(r"\b[A-Z]{2,5}\b")
RE_NORM_STRIP = re.compile(r"[^a-z0-9ก-๙ ]+")

DRY_RUN = False


def norm(text):
    return re.sub(r"\s+", " ", RE_NORM_STRIP.sub(
        " ", (text or "").lower())).strip()


def seen_key(headline, source):
    return hashlib.sha1(f"{norm(headline)}|{(source or '').lower()}"
                        .encode()).hexdigest()[:16]


def unit_key(q, start, end):
    return hashlib.sha1(f"{q['lang']}|{q['class']}|{q['q']}|"
                        f"{start}|{end}".encode()).hexdigest()[:16]


def load_tickers():
    """SET ticker universe for headline->ticker hints.

    Preferred: $DATA_DIR/gold-thb-usd-causality/data/set_pit_sectors.csv
    (323 symbols, nightly-mirrored tier). Fallback: SET50+held list from
    the gold lab's fetch_set50_stocks.py. Empty set = hints disabled."""
    data_dir = os.environ.get("DATA_DIR", "")
    cand = []
    if data_dir:
        cand.append(Path(data_dir) / "gold-thb-usd-causality" / "data"
                    / "set_pit_sectors.csv")
    cand.append(ROOT.parent / "gold-thb-usd-causality" / "data"
                / "set_pit_sectors.csv")
    for p in cand:
        try:
            import csv
            with open(p, newline="", encoding="utf-8") as f:
                syms = {r["symbol"].strip().upper()
                        for r in csv.DictReader(f) if r.get("symbol")}
            if syms:
                print(f"tickers: {len(syms)} symbols from {p}",
                      flush=True)
                return syms
        except Exception as e:
            print(f"tickers: {p} unreadable ({e})", flush=True)
    # fallback: SET50+held python list
    try:
        src = (ROOT.parent / "gold-thb-usd-causality" / "live"
               / "fetch_set50_stocks.py")
        spec = __import__("importlib.util").util \
            .spec_from_file_location("f50", src)
        mod = __import__("importlib.util").util \
            .module_from_spec(spec)
        spec.loader.exec_module(mod)
        syms = {t.upper() for t in
                set(getattr(mod, "TICKERS", [])) |
                set(getattr(mod, "HELD", []))}
        print(f"tickers: {len(syms)} symbols from {src.name} fallback",
              flush=True)
        return syms
    except Exception as e:
        print(f"!! ticker universe unavailable ({e}) — hints off",
              flush=True)
        return set()


def extract_tickers(text, universe):
    if not universe:
        return []
    hits = set()
    # explicit [(XXX)] / (XXX) — nearly always the ticker in TH news
    for m in RE_BRACKET.finditer(text or ""):
        t = m.group(1).upper()
        if t in universe and t not in TICKER_BRACKET_STOP:
            hits.add(t)
    # bare all-caps tokens, len>=3, in universe, minus jargon stop
    for m in RE_TOKEN.finditer(text or ""):
        t = m.group(0)
        if len(t) >= 3 and t in universe and t not in TICKER_STOP:
            hits.add(t)
    return sorted(hits)


def rss_url(q):
    lang = LANGS[q["lang"]]
    return (RSS + "?q=" + urllib.parse.quote(q["q"])
            + f"&hl={lang['hl']}&gl={lang['gl']}&ceid={lang['ceid']}")


def fetch_rss(q, start, end, state, interval, stats):
    """One RSS page for query q over [start,end] (ISO dates).
    Disk-cached per (lang,class,q,start,end) so reruns/bisect retries
    don't re-hit Google. Returns item dicts or None on hard failure
    (unit stays undone, retried next run)."""
    # Verified 2026-12-20: Google News RSS after:/before: are INCLUSIVE
    # of both boundary dates (probe: after:06-01 before:06-08 returned
    # 06-01..06-08). Adjacent windows still overlap by construction of
    # the bisect split ([s,mid] [mid+1,e] does not) — no widening needed.
    full_q = f"{q['q']} after:{start} before:{end}"
    ckey = unit_key(q, start, end)
    cpath = CACHE / f"{ckey}.json"
    if cpath.exists():
        try:
            d = json.loads(cpath.read_text(encoding="utf-8"))
            stats["cache_hits"] += 1
            return d.get("items") or []
        except Exception:
            pass
    url = rss_url({**q, "q": full_q})
    for attempt in range(6):
        wait = interval - (time.time() - state["last_req"])
        if wait > 0:
            time.sleep(wait)
        state["last_req"] = time.time()
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read()
            root = ET.fromstring(body)
            items = []
            for it in root.iter("item"):
                title = (it.findtext("title") or "").strip()
                link = (it.findtext("link") or "").strip()
                pub = (it.findtext("pubDate") or "").strip()
                src = ""
                for s in it.iter("source"):
                    src = (s.text or "").strip()
                # Google appends " - <Source>" to <title>
                if src and title.endswith(" - " + src):
                    title = title[: -(len(src) + 3)].strip()
                if title:
                    items.append({"title": title, "url": link,
                                  "pub": pub, "source": src})
            stats["requests"] += 1
            CACHE.mkdir(parents=True, exist_ok=True)
            tmp = cpath.with_suffix(".tmp")
            tmp.write_text(json.dumps({"items": items},
                                      ensure_ascii=False),
                           encoding="utf-8")
            tmp.replace(cpath)
            return items
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504):
                nap = min(30 * (2 ** attempt), 300)
                print(f"    HTTP {e.code} sleep {nap}s", flush=True)
                time.sleep(nap)
                continue
            print(f"    HTTP {e.code} — give up unit", flush=True)
            return None
        except Exception as e:
            nap = min(30 * (2 ** attempt), 300)
            print(f"    {type(e).__name__} {e} sleep {nap}s",
                  flush=True)
            time.sleep(nap)
    return None


def parse_pub(pub):
    try:
        return parsedate_to_datetime(pub).date().isoformat()
    except Exception:
        return ""


def emit(items, q, start, end, tickers, counters):
    """Dedupe + append new records. Returns n_new."""
    n = 0
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    fout = None if DRY_RUN else open(OUT_JSONL, "a",
                                     encoding="utf-8")
    fseen = None if DRY_RUN else open(SEEN, "a", encoding="utf-8")
    try:
        for it in items:
            k = seen_key(it["title"], it["source"])
            if k in counters["seen"]:
                continue
            counters["seen"].add(k)
            if fseen:
                fseen.write(k + "\n")
            rec = {
                "date": parse_pub(it["pub"]),
                "pub": it["pub"],
                "source": it["source"],
                "headline": it["title"],
                "url": it["url"],
                "tickers": extract_tickers(
                    it["title"], tickers),
                "class": q["class"],
                "catalog": CLASS_CATALOG[q["class"]],
                "lang": q["lang"],
                "query": q["q"],
                "window": {"start": start, "end": end},
                "fetched_at": now,
            }
            if fout:
                fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
            else:
                print(f"    + {rec['date']} [{rec['source']}] "
                      f"{rec['headline'][:80]}", flush=True)
            n += 1
    finally:
        if fout:
            fout.close()
        if fseen:
            fseen.close()
    return n


def fetch_span(q, start, end, depth, state, counters, tickers,
               interval, stats):
    """Fetch [start,end]; bisect on RSS-cap saturation. Returns True if
    the unit completed (done or legitimately truncated)."""
    key = unit_key(q, start, end)
    if key in counters["done"]:
        return True
    items = fetch_rss(q, start, end, state, interval, stats)
    if items is None:
        counters["failed"][key] = {"q": q["q"], "start": start,
                                   "end": end,
                                   "at": datetime.now(
                                       timezone.utc).isoformat(
                                       timespec="seconds")}
        return False
    n_new = emit(items, q, start, end, tickers, counters)
    stats["items"] += len(items)
    stats["new"] += n_new
    span = (date.fromisoformat(end) - date.fromisoformat(start)).days
    if len(items) >= RSS_CAP and span > MIN_SPAN_DAYS and depth < 6:
        # saturated — bisect into [start,mid] [mid+1,end]
        mid = date.fromisoformat(start) + timedelta(days=span // 2)
        m1 = mid.isoformat()
        m2 = (mid + timedelta(days=1)).isoformat()
        ok1 = fetch_span(q, start, m1, depth + 1, state, counters,
                         tickers, interval, stats)
        ok2 = fetch_span(q, m2, end, depth + 1, state, counters,
                         tickers, interval, stats)
        if ok1 and ok2:
            counters["done"][key] = {
                "n": len(items), "bisected": True,
                "at": datetime.now(timezone.utc)
                .isoformat(timespec="seconds")}
            return True
        return False
    counters["done"][key] = {
        "n": len(items), "new": n_new,
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    return True


def year_windows(d0, d1):
    y = d0.year
    while date(y, 1, 1) <= d1:
        s = max(date(y, 1, 1), d0)
        e = min(date(y, 12, 31), d1)
        if s <= e:
            yield s.isoformat(), e.isoformat()
        y += 1


def load_state():
    if STATE.exists():
        try:
            return json.loads(STATE.read_text())
        except Exception:
            pass
    return {"done": {}, "failed": {}}


def save_state(st):
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False))
    tmp.replace(STATE)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="dfrom",
                    default="2018-01-01",
                    help="start date YYYY-MM-DD (default 2018-01-01; "
                         "RSS reaches ~2016 but recall thins pre-2018)")
    ap.add_argument("--to", dest="dto", default="",
                    help="end date YYYY-MM-DD (default today)")
    ap.add_argument("--classes", default="",
                    help="comma list: layoffs,eia,boi,contracts")
    ap.add_argument("--lang", default="",
                    help="th|en filter")
    ap.add_argument("--interval", type=float, default=3.0,
                    help="min seconds between request starts")
    ap.add_argument("--budget-min", type=float, default=0,
                    help="wall-clock budget; 0 = no limit")
    ap.add_argument("--max-units", type=int, default=0,
                    help="stop after N top-level units (smoke test)")
    ap.add_argument("--dry-run", action="store_true",
                    help="fetch+count but don't write jsonl/seen/state")
    ap.add_argument("--status", action="store_true")
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    st = load_state()
    counters = {"done": st["done"], "failed": st.setdefault("failed", {}),
                "seen": set()}
    if SEEN.exists():
        counters["seen"] = set(SEEN.read_text().splitlines())
    tickers = load_tickers()

    if args.status:
        print(f"done units: {len(counters['done'])}  "
              f"failed: {len(counters['failed'])}  "
              f"seen keys: {len(counters['seen'])}")
        if OUT_JSONL.exists():
            n = sum(1 for _ in open(OUT_JSONL, encoding="utf-8"))
            print(f"records: {n} -> {OUT_JSONL}")
        return

    classes = set(args.classes.split(",")) if args.classes else None
    d0 = date.fromisoformat(args.dfrom)
    d1 = date.fromisoformat(args.dto) if args.dto else date.today()
    t0 = time.time()
    budget_s = args.budget_min * 60 if args.budget_min else 0

    queries = [q for q in QUERIES
               if (not classes or q["class"] in classes)
               and (not args.lang or q["lang"] == args.lang)]
    # deterministic order: class plan order, then query, then year
    stats = {"requests": 0, "cache_hits": 0, "items": 0, "new": 0,
             "units": 0}
    state = {"last_req": 0.0}

    global DRY_RUN
    DRY_RUN = bool(args.dry_run)
    if DRY_RUN:
        # in-memory dedupe only; state files untouched
        st = {"done": {}, "failed": {}}
        counters = {"done": st["done"], "failed": st["failed"],
                    "seen": counters["seen"]}

    for q in queries:
        for ys, ye in year_windows(d0, d1):
            if args.max_units and stats["units"] >= args.max_units:
                break
            if budget_s and time.time() - t0 > budget_s:
                print("budget exhausted", flush=True)
                break
            stats["units"] += 1
            ok = fetch_span(q, ys, ye, 0, state, counters, tickers,
                            args.interval, stats)
            tag = "ok " if ok else "FAIL"
            print(f"[{tag}] {q['class']}/{q['lang']} {ys}..{ye} "
                  f"{q['q'][:60]}", flush=True)
            if not DRY_RUN:
                save_state(st)
        if args.max_units and stats["units"] >= args.max_units:
            break
        if budget_s and time.time() - t0 > budget_s:
            break

    if not DRY_RUN:
        save_state(st)
    print(f"\nharvest done: units={stats['units']} "
          f"requests={stats['requests']} cache_hits={stats['cache_hits']} "
          f"items={stats['items']} "
          f"new={stats['new']} done_total={len(counters['done'])} "
          f"failed={len(counters['failed'])} "
          f"elapsed={time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
