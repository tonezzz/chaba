#!/usr/bin/env python3
"""Primary-source event feeds for the news-event lane (OPS-2616).

Big investment news (factories, EV plants, data centers, capex) breaks
at primary sources before aggregators. Two legs emit the SAME candidate
schema as news_event_feeds.py (fetched_at/market/feed/tags_hint/
ticker_hint/cid/title/source/pub/url) so the OPS-2607 review surface
(GET /news-candidates) + promote path (POST /news-event) work unchanged:

  boi  — OSOS (One Start One Stop Investment Center,
         osos.boi.go.th) E-NEWS groups. Plain HTTPS, NO Incapsula —
         verified 2026-12-15. The hub /EN/news-group/203/E-NEWS/ links
         per-year groups whose server-rendered news_post_small blocks
         carry (day, Mon, year) + PDF/link + viewCount id. We poll the
         current and previous year groups; each new file becomes a
         candidate (monthly e-news digests today; any future item
         types in the group ride along).
         www.boi.go.th itself IS Incapsula-walled for the whole fleet
         (same household egress IP; headed-Chrome probe from tony-omen
         got an Incapsula incident, contract-intel recon 2026-12-15
         agrees) — the site:boi.go.th Google News RSS feed in
         news_event_feeds.py is the fallback leg for main-site PRs.

  set  — SET newswire / listed-company disclosures via
         GET /api/set/news/search?perPage=20&page=N&fromDate&toDate
         &lang=th with NO symbol param = market-wide feed (~175
         items/day; per-item `symbol` field). set.or.th is
         Incapsula-walled: needs ONE warmed headed-Chrome session
         under xvfb-run — same pattern as
         contract-intel/live/contract_set_news.py. Runs on tony-dell
         (gold-lab .venv has playwright+chrome). Items are filtered to
         the watch universe — SET50+held (fetch_set50_stocks.py
         TICKERS+HELD) UNION sector_map.yml#th basket members — because
         only watch names have price coverage for CARs; non-watch
         disclosures are counted, not stored (--all-symbols disables).

Sink:
  api   — POST {records:[...]} to board-api POST /news-candidates
          (OPS-2616 ingest door). Lands in the SERVED checkout's
          data/news_candidates.jsonl on idc03 where the review surface
          reads it. Default; this is how tony-dell reaches idc03.
  file  — append locally via news_event_store.ingest() — for runs
          inside the served checkout (idc03 BOI job) or debugging.

State: data/primary_source_seen.txt — `leg|stable_id` dedupe
(boi|<abs url>, set|<news id>) so steady-state runs only POST new
items; board-api ingest additionally dedupes on cid (market|title).

Run (tony-dell, from repo root — gold-lab venv has playwright):
  cd experiments/gold-thb-usd-causality && \
    xvfb-run -a .venv/bin/python ../fdi-sector-impact/primary_source_feeds.py \
    [--leg boi|set|all] [--days 2] [--sink api|file] [--dry-run]

Run (idc03 served checkout, BOI leg only — plain stdlib):
  cd ~/CascadeProjects/chaba-tony-dell/experiments/fdi-sector-impact && \
    python3 primary_source_feeds.py --leg boi --sink file
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CAND = DATA / "news_candidates.jsonl"
SEEN = DATA / "primary_source_seen.txt"
REPO = ROOT.parent.parent
GOLD_LIVE = REPO / "experiments" / "gold-thb-usd-causality" / "live"
SET50_SRC = GOLD_LIVE / "fetch_set50_stocks.py"
SECTOR_MAP = ROOT / "sector_map.yml"

sys.path.insert(0, str(ROOT))
try:
    import news_event_store as store  # stdlib-only sibling module
except Exception:  # pragma: no cover - store missing => minimal fallback
    store = None

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) "
                    "chaba-lab-collector"}
BANGKOK = timezone(timedelta(hours=7))

OSOS = "https://osos.boi.go.th"
OSOS_HUB = "/EN/news-group/203/E-NEWS/"
SET_ORIGIN = "https://www.set.or.th"
SET_PER_PAGE = 20
SET_MAX_PAGES = 60
SET_SLEEP = 0.4

BOARD_API_DEFAULT = "https://idc03.taila0626a.ts.net:10000"

# headline keywords that mark a disclosure as investment-relevant —
# rides along as an extra tags_hint so the review surface can sort.
INVEST_KW = re.compile(
    r"ลงทุน|โรงงาน|แผนก|โครงการ|สัญญา|mou|ความร่วมมือ|capex|"
    r"data center|ศูนย์ข้อมูล|ev|battery|semiconductor|"
    r"โรงงานผลิต|ตั้งโรงงาน|ขยายกำลัง|ลงทุนใหม่",
    re.I)


def _get(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _load_module(name, path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def th_stock_tickers():
    """SET50 TICKERS + HELD — canonical list from the gold lab."""
    try:
        mod = _load_module("fetch_set50_stocks", SET50_SRC)
        return set(mod.TICKERS) | set(mod.HELD)
    except Exception as ex:
        print(f"!! SET50 source {SET50_SRC} unreadable "
              f"({type(ex).__name__}: {ex})", flush=True)
        return set()


def sector_map_th():
    """sector_map.yml `th:` basket members — minimal YAML-subset parse
    (the file is `  name: ["A", "B"]` lines; stdlib only)."""
    out = set()
    try:
        in_th = False
        for line in SECTOR_MAP.read_text().splitlines():
            if re.match(r"^th:\s*$", line):
                in_th = True
                continue
            if re.match(r"^\S", line):
                in_th = False
            if not in_th:
                continue
            m = re.match(r"^\s+\w+:\s*\[(.*?)\]", line)
            if m:
                out.update(re.findall(r'"([^"]+)"', m.group(1)))
    except OSError as ex:
        print(f"!! sector_map {SECTOR_MAP} unreadable: {ex}", flush=True)
    return out


def watch_universe():
    return th_stock_tickers() | sector_map_th()


# ---------------------------------------------------------------- BOI leg

_MONTHS = {m: i + 1 for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
     "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}


def _osos_get(path):
    return _get(OSOS + path)


def boi_year_groups():
    """E-NEWS hub -> [(group_id, year)] for current+previous CE year."""
    try:
        html = _osos_get(OSOS_HUB)
    except Exception as ex:
        print(f"[boi] hub {OSOS_HUB} fetch failed: {ex} — trying homepage",
              flush=True)
        html = _osos_get("/EN/home/")
        m = re.search(r'href="(/EN/news-group/\d+/E-NEWS/?)"', html)
        if not m:
            raise RuntimeError("E-NEWS hub link not found on homepage")
        html = _osos_get(m.group(1))
    today = date.today()
    want = {today.year, today.year - 1}
    groups = []
    for gid, yr in re.findall(
            r'/EN/news-group/(\d+)/[Yy]ear-(\d{4})/', html):
        if int(yr) in want:
            groups.append((gid, int(yr)))
    # de-dupe, newest year first
    seen, out = set(), []
    for gid, yr in sorted(groups, key=lambda g: -g[1]):
        if gid not in seen:
            seen.add(gid)
            out.append((gid, yr))
    return out


def _parse_osos_date(day, mon, year):
    try:
        return date(int(year), _MONTHS[mon[:3].title()], int(day))
    except (KeyError, ValueError):
        return None


def parse_osos_group(html, gid, yr):
    """news_post_small blocks -> candidate records (un-deduped)."""
    out = []
    # each item opens a `news_post_small` div; re.split hands us one
    # chunk per item (item markup + inter-item whitespace up to the
    # next item). First date/link match in a chunk = that item.
    for blk in re.split(r'<div class="news_post_small ', html)[1:]:
        dm = re.search(
            r'date_news_index">\s*(\d+)\s*</li>\s*'
            r'<li class="month_news_index">\s*([A-Za-z]+)\s*</li>\s*'
            r'<li>\s*(\d{4})', blk)
        day = _parse_osos_date(*dm.groups()) if dm else None
        # the title link: prefer file hrefs (.pdf etc.), else first href
        href = ""
        for hm in re.finditer(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
                              blk, re.S):
            u, txt = hm.group(1), re.sub(r"<[^>]+>|\s+", " ",
                                         unescape(hm.group(2))).strip()
            if not txt:
                continue
            if re.search(r"\.(pdf|docx?|xlsx?|pptx?|zip)(\?|$)", u, re.I) \
                    or "/images/" in u or "/download/" in u:
                href, title = u, txt
                break
            if not href:
                href, title = u, txt
        if not href or "news-group" in href:
            continue
        vc = re.search(r"viewCount\((\d+)\)", blk)
        url = urllib.parse.urljoin(OSOS + "/", href)
        url = url.replace(" ", "%20")
        pub = ""
        if day:
            pub = format_datetime(
                datetime(day.year, day.month, day.day,
                         tzinfo=BANGKOK))
        out.append({
            "title": title,
            "url": url,
            "pub": pub,
            "source": "OSOS E-NEWS (boi.go.th)",
            "_seen": f"boi|{url}",
            "_day": day.isoformat() if day else "",
        })
    return out


def boi_candidates():
    """All OSOS E-NEWS items from current+previous year groups."""
    recs = []
    for gid, yr in boi_year_groups():
        try:
            html = _osos_get(f"/EN/news-group/{gid}/")
        except Exception as ex:
            print(f"[boi] group {gid} (year {yr}) fetch failed: {ex}",
                  flush=True)
            continue
        items = parse_osos_group(html, gid, yr)
        print(f"[boi] year-{yr} group {gid}: {len(items)} items",
              flush=True)
        recs.extend(items)
        time.sleep(0.5)
    return recs


# ---------------------------------------------------------------- SET leg

FETCH_JS = """async (u) => {
    const x = await fetch(u, {headers: {Accept: "application/json"}});
    const t = await x.text();
    return {s: x.status, ct: x.headers.get("content-type") || "", b: t};
}"""


def _dmy(d):
    return "%02d/%02d/%04d" % (d.day, d.month, d.year)


def _warm(pg):
    pg.goto(SET_ORIGIN + "/th/market", wait_until="domcontentloaded",
            timeout=60000)
    pg.wait_for_timeout(6000)


def _api_get(pg, path, retries=3):
    r = {"s": 0, "ct": "", "b": ""}
    for attempt in range(retries + 1):
        try:
            r = pg.evaluate(FETCH_JS, SET_ORIGIN + path)
        except Exception:
            r = {"s": 0, "ct": "", "b": ""}
        body = r["b"]
        if r["s"] == 200 and ("json" in r["ct"] or body.lstrip()[:1]
                              in "[{"):
            return r["s"], body
        if 400 <= r["s"] < 500:
            return r["s"], body
        if attempt < retries:
            _warm(pg)
            time.sleep(3)
    return r["s"], r["b"]


def fetch_set_items(pg, days):
    """Market-wide SET newswire items for the last `days` days."""
    fd = date.today() - timedelta(days=days)
    td = date.today()
    items, page = [], 0
    while page < SET_MAX_PAGES:
        path = ("/api/set/news/search?perPage=%d&page=%d"
                "&fromDate=%s&toDate=%s&lang=th"
                % (SET_PER_PAGE, page, _dmy(fd), _dmy(td)))
        s, body = _api_get(pg, path)
        if s != 200:
            print(f"[set] page {page} http {s} — stopping", flush=True)
            break
        try:
            d = json.loads(body)
        except ValueError:
            print(f"[set] page {page} non-JSON — stopping", flush=True)
            break
        lst = d.get("newsInfoList") or []
        total = d.get("totalCount") or 0
        if not lst:
            break
        items.extend(lst)
        print(f"[set] page {page}: +{len(lst)} (total={total})",
              flush=True)
        if (page + 1) * SET_PER_PAGE >= total:
            break
        page += 1
        time.sleep(SET_SLEEP)
    return items


def _rfc2822(iso):
    try:
        return format_datetime(datetime.fromisoformat(iso))
    except (TypeError, ValueError):
        return ""


def set_candidates(items, watch):
    """Filter market-wide items to the watch universe -> records.
    watch=None keeps every disclosure (ad-hoc broad pull)."""
    out, skip = [], {"non_watch": 0, "no_symbol": 0, "no_headline": 0}
    for it in items:
        sym = (it.get("symbol") or "").strip().upper()
        headline = (it.get("headline") or "").strip()
        if not headline:
            skip["no_headline"] += 1
            continue
        if not sym:
            skip["no_symbol"] += 1
            continue
        if watch is not None and sym not in watch:
            skip["non_watch"] += 1
            continue
        tags = ["set_disclosure"]
        if INVEST_KW.search(headline):
            tags.append("investment_kw")
        nid = str(it.get("id") or "")
        out.append({
            "title": headline,
            "url": it.get("url") or "",
            "pub": _rfc2822(it.get("datetime") or ""),
            "source": "SET newswire (set.or.th)",
            "_seen": f"set|{nid or it.get('url') or headline}",
            "market": "th", "feed": "set",
            "tags_hint": tags, "ticker_hint": [sym],
        })
    return out, skip


def run_set_leg(days, all_symbols=False):
    from playwright.sync_api import sync_playwright
    watch = None if all_symbols else watch_universe()
    print(f"[set] watch universe: "
          f"{'ALL SYMBOLS' if watch is None else len(watch)}",
          flush=True)
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome",
                              headless=False, args=["--no-sandbox"])
        ctx = b.new_context(locale="th-TH")
        pg = ctx.new_page()
        try:
            _warm(pg)
            items = fetch_set_items(pg, days)
        finally:
            b.close()
    recs, skip = set_candidates(items, watch)
    print(f"[set] {len(items)} wire items -> {len(recs)} watch candidates "
          f"(skipped {skip})", flush=True)
    return recs


# ------------------------------------------------------------- shared sink

def _finalize(rec):
    """Candidate dict -> store schema (drops _-prefixed helpers)."""
    out = {k: v for k, v in rec.items() if not k.startswith("_")}
    out.setdefault("market", "th")
    out.setdefault("feed", "boi")
    out.setdefault("tags_hint", [])
    out.setdefault("ticker_hint", [])
    out["fetched_at"] = datetime.now(timezone.utc) \
        .isoformat(timespec="seconds")
    if store is not None:
        out["cid"] = store.cid_of(out)
    else:
        norm = re.sub(r"\s+", " ", re.sub(
            r"[^a-z0-9ก-๙ ]", " ", (out.get("title") or "").lower())).strip()
        out["cid"] = hashlib.sha1(
            f"{out['market']}|{norm}".encode()).hexdigest()[:12]
    return out


def _load_seen():
    if SEEN.exists():
        return set(SEEN.read_text().splitlines())
    return set()


def _save_seen(seen):
    DATA.mkdir(parents=True, exist_ok=True)
    SEEN.write_text("\n".join(sorted(seen)) + "\n")


def _post_api(records, board_api):
    body = json.dumps({"records": records}).encode()
    req = urllib.request.Request(
        board_api.rstrip("/") + "/news-candidates", data=body,
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"{}")


def sink_records(recs, sink, board_api, dry):
    """Deduped finalize + write. Returns (written_count, detail)."""
    seen = _load_seen()
    fresh = []
    for rec in recs:
        key = rec.get("_seen") or ""
        if key and key in seen:
            continue
        if key:
            seen.add(key)
        fresh.append(rec)
    if dry:
        for rec in fresh:
            print("  DRY", json.dumps(
                {k: rec.get(k) for k in
                 ("market", "feed", "title", "pub", "url")},
                ensure_ascii=False)[:220])
        return len(fresh), {"dry": True}
    DATA.mkdir(parents=True, exist_ok=True)
    if sink == "api":
        # chunk under the endpoint's 500-record cap
        ing = 0
        for i in range(0, len(fresh), 400):
            chunk = [_finalize(r) for r in fresh[i:i + 400]]
            res = _post_api(chunk, board_api)
            ing += res.get("ingested", 0)
            print(f"[sink] api POST {len(chunk)} -> {res}", flush=True)
        _save_seen(seen)
        return ing, {"api": True}
    # file sink — same ingest() the endpoint uses
    rows = [_finalize(r) for r in fresh]
    if store is not None:
        res = store.ingest(rows, path=CAND)
        _save_seen(seen)
        return res["ingested"], {"file": True, "ingest": res}
    with open(CAND, "a", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    _save_seen(seen)
    return len(rows), {"file": True}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--leg", choices=["boi", "set", "all"],
                    default="all")
    ap.add_argument("--days", type=int, default=2,
                    help="SET lookback window in days (default 2)")
    ap.add_argument("--sink", choices=["api", "file"], default="api")
    ap.add_argument("--board-api",
                    default="")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--all-symbols", action="store_true",
                    help="SET leg: keep every disclosure, not just "
                         "watch-universe names")
    a = ap.parse_args()

    import os
    board_api = a.board_api or os.environ.get(
        "BOARD_API", BOARD_API_DEFAULT)

    recs = []
    if a.leg in ("boi", "all"):
        try:
            recs += boi_candidates()
        except Exception as ex:
            print(f"[boi] leg failed: {type(ex).__name__} {ex}",
                  flush=True)
            if a.leg == "boi":
                sys.exit(1)
    if a.leg in ("set", "all"):
        try:
            recs += run_set_leg(a.days, all_symbols=a.all_symbols)
        except Exception as ex:
            print(f"[set] leg failed: {type(ex).__name__} {ex}",
                  flush=True)
            if a.leg == "set":
                sys.exit(1)

    # normalize leg metadata: BOI recs carry no market/feed yet
    for r in recs:
        if "feed" not in r:
            r["feed"] = "boi"
        r.setdefault("market", "th")
        r.setdefault("tags_hint", ["fdi", "boi"])
        r.setdefault("ticker_hint", [])

    n, detail = sink_records(recs, a.sink, board_api, a.dry_run)
    print(f"\n{n} candidates -> {a.sink} {detail}", flush=True)


if __name__ == "__main__":
    main()
