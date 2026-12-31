#!/usr/bin/env python3
"""THB-news RSS backfill for the thb-news-sentiment-llm Colab pack
(card colab-pack-llm-scored-thb-set-news-senti-6ef514, ref OPS-2742).

GDELT artlist is dead for this use — the "Please limit requests to one
every 5 seconds" wall persisted across the whole fleet on 2026-12-22
AND again on 2027-01-01 (verified from tony-dell AND idc03: even a
single clean request is refused, so it is a policy change, not our
throttle). This is the Google News RSS replacement, using the idiom
verified by experiments/event-news-harvest-th/harvest.py (OPS-2719):
`after:`/`before:` operators reach back years (verified to ~2016,
recall solid for 2024+), ~100-item cap per query -> window bisection,
disk-cached units, paced requests, resumable state.

Feeds mirror news_sentiment.py's thb asset EXACTLY (same query,
hl/gl/ceid, require_any and drop_title_re gates) so the LLM-scored
backfill scores the same pool definition the live construct sees —
construct-consistent history, not a different recall profile.

Output: merged JSONL, one article per line, in the pack's
inputs/corpus.jsonl schema (run_sentiment.py consumes date/title/
lang/source; pub/url kept for provenance):
  {"date": "YYYY-MM-DD", "pub": ISO-8601, "title": str,
   "source": domain, "url": str, "lang": "en"|"th"}

date = Asia/Bangkok calendar date of the article's pubDate — the FX
trading day for THB=X is a Bangkok day, so event-time joins against
usd_thb.csv land on the right session.

Resumable: emitted articles persist to <workdir>/articles.jsonl as
they are found, so a killed run keeps everything scored so far; --out
is rebuilt from that file at the end of EVERY run (not just the rows
this invocation happened to fetch). seen.txt dedupes across runs.

Usage:
  fetch_thb_news_rss.py --from 2024-01-01 --to 2026-12-31 \
      --out corpus.jsonl --workdir /path/to/work
  fetch_thb_news_rss.py --status --workdir /path/to/work
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

RSS = "https://news.google.com/rss/search"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) "
                    "chaba-thb-news-rss/1.0"}
BANGKOK = timezone(timedelta(hours=7))

# ~100-item cap per query — bisect at/above this (harvest.py: 95 leaves
# margin). MIN_SPAN_DAYS floors bisection; deeper saturation truncates
# (documented loss, same tradeoff as the event harvest).
RSS_CAP = 95
MIN_SPAN_DAYS = 14
MAX_DEPTH = 6

# The live scorer's thb feeds verbatim (news_sentiment.py ASSETS.thb)
# for query/hl/gl/ceid + require_any/drop_title_re gates — PLUS a
# corpus-only context_re: the bare require_any lets crime/lifestyle
# "X baht" stories (lottery prizes, porn-site fines, baht buses,
# converter spam) into the pool. The LLM would score them 0 anyway,
# but they dilute the daily mean and inflate n_headlines, so the
# backfill corpus demands FX/macro context the live 30h pool can
# afford to skip. Verified on the 2024-2025 harvest: ~75% of gated en
# titles were non-FX baht mentions before this gate.
FEEDS = [
    {"lang": "en", "hl": "en-US", "gl": "TH", "ceid": "TH:en",
     "query": "USD/THB OR Thai baht OR BOT",
     "drop_title_re": [r"^convert\s+[\d.]",
                       r"convert\b.*\b(eth|btc|usdt|sol|xrp|bnb)\b"],
     "require_any": ["baht", "usd thb", "usd-thb", "usdthb", "bot"],
     "context_re": re.compile(
         r"(thai\s+baht|usd\s*/?\s*thb|usdt\b|bank\s+of\s+thailand"
         r"|\bbot\b|baht\b.{0,50}(fall|rise|weak|strength|slide|drop"
         r"|gain|hit|plunge|soar|surge|tumble|climb|appreciat"
         r"|depreciat|record|high|low|level|outlook|forecast|policy"
         r"|rate|inflation|econom|fiscal|tourism|inflow|outflow)"
         r"|currency|exchange\s+rate|forex|\bfx\b|\bdollar\b"
         r"|interest\s+rate|rate\s+(cut|hike|decision|hold|ease"
         r"|tighten)|inflation|\bgdp\b|\bcpi\b|econom|fiscal"
         r"|tourism|capital\s+(inflow|outflow)|foreign\s+(inflow"
         r"|outflow)|forecast|outlook)", re.I)},
    {"lang": "th", "hl": "th", "gl": "TH", "ceid": "TH:th",
     "query": ("ค่าเงินบาท OR บาท/ดอลลาร์ OR ดอกเบี้ย OR "
               "แบงก์ชาติ OR อัตราแลกเปลี่ยน"),
     "require_any": ["บาท", "ค่าเงิน", "แบงก์ชาติ",
                     "ธนาคารแห่งประเทศไทย", "กนง"],
     # FX/macro context in Thai — kills bare-บาท money mentions
     # (รางวัล/เงินรางวัล prize money, fines, prices) while keeping
     # rate/FX/econ coverage. ค่า+บาท and บาท/ดอลลาร์ already imply
     # FX; the rest anchor on policy/macro vocabulary.
     "context_re": re.compile(
         r"(ค่าเงินบาท|บาท\s*/\s*ดอลลาร์|อัตราแลกเปลี่ยน|ค่าเงิน"
         r"|อัตราดอกเบี้ย|ดอกเบี้ยนโยบายการเงิน|นโยบายการเงิน"
         r"|แบงก์ชาติ|ธนาคารแห่งประเทศไทย|กนง|เงินเฟ้อ|เศรษฐกิจ"
         r"|งบประมาณ|หนี้สาธารณะ|ส่งออก|นำเข้า|การท่องเที่ยว"
         r"|เงินทุน|เงินไหล|อ่อนค่า|แข็งค่า|ผันผวน|คาดการณ์"
         r"|แนวโน้ม)")},
]

RE_DROP = {f["lang"]: [re.compile(p, re.I)
                       for p in f.get("drop_title_re", ())]
           for f in FEEDS}


def norm_title(title: str) -> str:
    """Same reduction as news_sentiment.py norm_title (dedupe key)."""
    return re.sub(r"\W+", " ", (title or "").lower())[:80]


def seen_key(title: str, source: str) -> str:
    return hashlib.sha1(f"{norm_title(title)}|{(source or '').lower()}"
                        .encode()).hexdigest()[:16]


def unit_key(feed: dict, start: str, end: str) -> str:
    return hashlib.sha1(
        f"{feed['lang']}|{feed['query']}|{start}|{end}"
        .encode()).hexdigest()[:16]


def month_windows(d0: date, d1: date):
    """Top-level fetch units: calendar months (bounds RSS saturation —
    a hot month bisects to ~2-week spans, a quiet one is one request).
    """
    y, m = d0.year, d0.month
    while date(y, m, 1) <= d1:
        s = max(date(y, m, 1), d0)
        if m == 12:
            e = min(date(y, 12, 31), d1)
            y, m = y + 1, 1
        else:
            e = min(date(y, m + 1, 1) - timedelta(days=1), d1)
            m += 1
        if s <= e:
            yield s.isoformat(), e.isoformat()


def passes_gates(feed: dict, title: str) -> bool:
    require = feed.get("require_any")
    if require and not any(
            t in re.sub(r"[^a-z\- ]", " ", title.lower())
            or t in title.lower() for t in require):
        return False
    ctx = feed.get("context_re")
    if ctx and not ctx.search(title):
        return False
    if any(rx.search(title) for rx in RE_DROP[feed["lang"]]):
        return False
    return True


def fetch_rss(feed: dict, start: str, end: str, workdir: Path,
              state: dict, interval: float, stats: dict):
    """One RSS page for feed over [start,end] (inclusive ISO dates).
    Disk-cached per unit so reruns/bisect retries don't re-hit Google.
    Returns item dicts or None on hard failure (unit stays undone)."""
    full_q = f"{feed['query']} after:{start} before:{end}"
    ckey = unit_key(feed, start, end)
    cpath = workdir / "rss_cache" / f"{ckey}.json"
    if cpath.exists():
        try:
            d = json.loads(cpath.read_text(encoding="utf-8"))
            stats["cache_hits"] += 1
            return d.get("items") or []
        except Exception:
            pass
    url = (RSS + "?q=" + urllib.parse.quote(full_q)
           + f"&hl={feed['hl']}&gl={feed['gl']}&ceid={feed['ceid']}")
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
                src_el = it.find("source")
                source = (src_el.text or "").strip() \
                    if src_el is not None else ""
                # Google appends " - <Source>" to <title>
                if source and title.endswith(" - " + source):
                    title = title[: -(len(source) + 3)].strip()
                if title:
                    items.append({"title": title,
                                  "url": (it.findtext("link") or "")
                                  .strip(),
                                  "pub": (it.findtext("pubDate") or "")
                                  .strip(),
                                  "source": source})
            stats["requests"] += 1
            cpath.parent.mkdir(parents=True, exist_ok=True)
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


def parse_pub(pub: str):
    """RFC-822 pubDate -> (bangkok_date, iso_utc). None if unparseable."""
    try:
        dt = parsedate_to_datetime(pub)
    except Exception:
        return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (dt.astimezone(BANGKOK).date().isoformat(),
            dt.astimezone(timezone.utc).isoformat())


def fetch_span(feed: dict, start: str, end: str, depth: int,
               workdir: Path, counters: dict, state: dict,
               interval: float, stats: dict, persist):
    """Fetch [start,end]; bisect on RSS-cap saturation. Returns True if
    the unit completed (done or legitimately truncated)."""
    key = unit_key(feed, start, end)
    if key in counters["done"]:
        return True
    items = fetch_rss(feed, start, end, workdir, state, interval, stats)
    if items is None:
        counters["failed"][key] = {"lang": feed["lang"],
                                   "q": feed["query"], "start": start,
                                   "end": end,
                                   "at": datetime.now(timezone.utc)
                                   .isoformat(timespec="seconds")}
        return False
    gated = [it for it in items if passes_gates(feed, it["title"])]
    new_rows = []
    for it in gated:
        pp = parse_pub(it["pub"])
        if pp is None:
            continue
        d_bkk, iso = pp
        sk = seen_key(it["title"], it["source"])
        if sk in counters["seen"]:
            continue
        counters["seen"].add(sk)
        # titles feed a numbered list prompt on the scorer — flatten
        # whitespace and cap length so one headline can't break the
        # batch layout or blow the context window.
        clean = re.sub(r"\s+", " ", it["title"]).strip()[:300]
        new_rows.append({"date": d_bkk, "pub": iso,
                         "title": clean, "source": it["source"],
                         "url": it["url"], "lang": feed["lang"]})
    stats["items"] += len(items)
    stats["gated"] += len(gated)
    stats["new"] += len(new_rows)
    persist(new_rows)
    span = (date.fromisoformat(end)
            - date.fromisoformat(start)).days
    if len(items) >= RSS_CAP and span > MIN_SPAN_DAYS and depth < MAX_DEPTH:
        mid = date.fromisoformat(start) + timedelta(days=span // 2)
        m1 = mid.isoformat()
        m2 = (mid + timedelta(days=1)).isoformat()
        ok1 = fetch_span(feed, start, m1, depth + 1, workdir, counters,
                         state, interval, stats, persist)
        ok2 = fetch_span(feed, m2, end, depth + 1, workdir, counters,
                         state, interval, stats, persist)
        if ok1 and ok2:
            counters["done"][key] = {
                "n": len(items), "gated": len(gated), "bisected": True,
                "at": datetime.now(timezone.utc)
                .isoformat(timespec="seconds")}
            return True
        return False
    counters["done"][key] = {
        "n": len(items), "gated": len(gated), "new": len(new_rows),
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    return True


def load_state(workdir: Path):
    p = workdir / "state.json"
    if p.exists():
        try:
            return json.loads(p.read_text())
        except Exception:
            pass
    return {"done": {}, "failed": {}}


def save_state(workdir: Path, st: dict):
    workdir.mkdir(parents=True, exist_ok=True)
    tmp = workdir / "state.tmp"
    tmp.write_text(json.dumps(st, ensure_ascii=False))
    tmp.replace(workdir / "state.json")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="dfrom", default="2024-01-01",
                    help="start date YYYY-MM-DD (default 2024-01-01 — "
                         "the card's leg-attribution window)")
    ap.add_argument("--to", dest="dto", default="",
                    help="end date YYYY-MM-DD (default today)")
    ap.add_argument("--out", required=True,
                    help="merged corpus.jsonl output path")
    ap.add_argument("--workdir", required=True,
                    help="resumable state dir (state.json, rss_cache/, "
                         "articles.jsonl, seen.txt)")
    ap.add_argument("--interval", type=float, default=3.0,
                    help="min seconds between request starts")
    ap.add_argument("--budget-min", type=float, default=0,
                    help="wall-clock budget; 0 = no limit")
    ap.add_argument("--max-units", type=int, default=0,
                    help="stop after N top-level month units (smoke)")
    ap.add_argument("--dry-run", action="store_true",
                    help="fetch+count but don't write state/seen/"
                         "articles/corpus")
    ap.add_argument("--status", action="store_true")
    args = ap.parse_args()

    workdir = Path(args.workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    st = load_state(workdir)
    seen_path = workdir / "seen.txt"
    seen = set(seen_path.read_text().splitlines()) \
        if seen_path.exists() else set()
    articles_path = workdir / "articles.jsonl"

    if args.status:
        n_art = sum(1 for _ in open(articles_path, encoding="utf-8")) \
            if articles_path.exists() else 0
        print(f"done units: {len(st['done'])}  "
              f"failed: {len(st['failed'])}  seen keys: {len(seen)}  "
              f"articles: {n_art}")
        return 0

    d0 = date.fromisoformat(args.dfrom)
    d1 = date.fromisoformat(args.dto) if args.dto else date.today()
    t0 = time.time()
    budget_s = args.budget_min * 60 if args.budget_min else 0
    state = {"last_req": 0.0}
    stats = {"requests": 0, "cache_hits": 0, "items": 0, "gated": 0,
             "new": 0, "units": 0}
    counters = {"done": st["done"], "failed": st.setdefault("failed", {}),
                "seen": seen}

    if args.dry_run:
        def persist(rows):
            stats["new"] += 0  # counted in fetch_span; nothing written
            stats.setdefault("dry_rows", []).extend(rows)
    else:
        articles_path.touch(exist_ok=True)
        _af = articles_path.open("a", encoding="utf-8")

        def persist(rows):
            for r in rows:
                _af.write(json.dumps(r, ensure_ascii=False) + "\n")
            _af.flush()

    for feed in FEEDS:
        for ys, ye in month_windows(d0, d1):
            if args.max_units and stats["units"] >= args.max_units:
                break
            if budget_s and time.time() - t0 > budget_s:
                print("budget exhausted", flush=True)
                break
            stats["units"] += 1
            ok = fetch_span(feed, ys, ye, 0, workdir, counters, state,
                            args.interval, stats, persist)
            print(f"[{'ok ' if ok else 'FAIL'}] {feed['lang']} "
                  f"{ys}..{ye} {feed['query'][:50]}", flush=True)
            if not args.dry_run:
                save_state(workdir, st)
        if (args.max_units and stats["units"] >= args.max_units) \
                or (budget_s and time.time() - t0 > budget_s):
            break

    if not args.dry_run:
        _af.close()
        save_state(workdir, st)
        with seen_path.open("w", encoding="utf-8") as f:
            for k in sorted(counters["seen"]):
                f.write(k + "\n")
        # merged corpus output rebuilt from ALL persisted articles —
        # correct on resume, not just this invocation's fetches.
        rows = []
        with articles_path.open(encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rows.append(json.loads(line))
        rows.sort(key=lambda r: (r["date"], r["lang"], r["title"]))
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"corpus: {len(rows)} articles -> {out}", flush=True)
    else:
        print(f"dry-run: {len(stats.get('dry_rows', []))} new articles "
              f"(not written)", flush=True)

    print(f"harvest done: units={stats['units']} "
          f"requests={stats['requests']} cache_hits={stats['cache_hits']} "
          f"items={stats['items']} gated={stats['gated']} "
          f"new={stats['new']} "
          f"wall={round(time.time() - t0, 1)}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
