#!/usr/bin/env python3
"""Enumerate SET filing attachment URLs per ticker via the news API.

Card set-fundamentals-pre2023-backfill STEP 1. Runs on tony-dell under
xvfb-run (Incapsula on www.set.or.th).

Endpoints (discovered 2026-12-13 from the Nuxt bundle + live probe):
  GET /api/set/news/search?symbol=<T>&perPage=20&page=<N>
      &fromDate=DD/MM/YYYY&toDate=DD/MM/YYYY&lang=th
      -> {"totalCount":N,"newsInfoList":[{id,datetime,symbol,headline,
         url,...}]}   perPage>20 silently returns an empty list; `page`
      is ZERO-indexed (page=0 = newest items; page>=ceil(total/perPage)
      returns an empty list); the server enforces a rolling ~5y window
      ("Date not allowed" beyond).
  GET /api/set/news/<id>/detail?symbol=<T>&lang=th
      -> {id,datetime,symbol,headline,downloadUrl,fileType,content,...}
      downloadUrl points at weblink.set.or.th/dat/{news,report,...}/...
      The detail endpoint has NO date cap — only the search window does.

Zip naming has TWO generations:
  old (<=~2023-04): dat/news/YYYYMM/<8-digit seq>.zip  e.g. 22012323.zip
  new (>=~2023-05): dat/news/YYYYMM/NNNN<TYPE><DDMMYYYY><hhmmss><seq>T.zip
                   e.g. 0268FIN080520231759560378T.zip  (FIN = FS filing)
Both are financial-statement zips; classify() tags fin_zip only for the
new FIN* scheme, old ones land as "zip" — treat type in {fin_zip,zip}
as filing candidates downstream.

Output: data/set50_factsheets/filing_urls_pre2023.jsonl — one row per
news item that carries a downloadUrl:
  {ticker, news_id, filing_date, type, file_name, url, headline,
   file_type, enum_at}
Plus data/set50_factsheets/news_index_pre2023.jsonl — EVERY news item
seen (audit trail for the headline pre-filter).
Resumable: rows already present (ticker+news_id) are skipped.

Usage (from experiments/gold-thb-usd-causality/):
  xvfb-run -a .venv/bin/python live/enum_set_filings.py [--tickers A,B]
      [--detail-all] [--max-items N]
"""
import json
import os
import sys
import time
import argparse
import urllib.parse
from datetime import date, timedelta
from playwright.sync_api import sync_playwright

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

DATA = os.path.join(ROOT, "data", "set50_factsheets")
PRICE_DIR = os.path.join(ROOT, "data", "set50_stocks")
INDEX_TICKERS = {"SET", "SET50", "SET100", "SETHD"}


def default_tickers():
    """Same universe as fetch_set_bulk.py: set50_stocks CSVs minus
    index tickers (52 = 51 SET50 names + MAI)."""
    out = []
    for f in sorted(os.listdir(PRICE_DIR)):
        if f.endswith(".csv"):
            t = f[:-4].upper()
            if t not in INDEX_TICKERS:
                out.append(t)
    return out
OUT = os.path.join(DATA, "filing_urls_pre2023.jsonl")
IDX = os.path.join(DATA, "news_index_pre2023.jsonl")
ORIGIN = "https://www.set.or.th"
PER_PAGE = 20
MAX_PAGES = 40
SLEEP = 0.35

FETCH_JS = """async (u) => {
    const x = await fetch(u, {headers: {Accept: "application/json"}});
    const t = await x.text();
    return {s: x.status, ct: x.headers.get("content-type") || "", b: t};
}"""


def dmy(d):
    return "%02d/%02d/%04d" % (d.day, d.month, d.year)


def warm(pg):
    pg.goto(ORIGIN + "/th/market", wait_until="domcontentloaded",
            timeout=60000)
    pg.wait_for_timeout(5000)


def api_get(pg, path, retries=3):
    """Same-origin JSON fetch; re-warms on challenge/HTML/5xx.
    4xx app rejections (400 'Date not allowed', 404) return immediately —
    re-warming cannot fix them."""
    r = {"s": 0, "ct": "", "b": ""}
    for attempt in range(retries + 1):
        try:
            r = pg.evaluate(FETCH_JS, ORIGIN + path)
        except Exception:
            r = {"s": 0, "ct": "", "b": ""}
        body = r["b"]
        if r["s"] == 200 and ("json" in r["ct"] or body.lstrip()[:1]
                              in "[{"):
            return r["s"], body
        if 400 <= r["s"] < 500:
            return r["s"], body
        if attempt < retries:
            warm(pg)
            time.sleep(3)
    return r["s"], r["b"]


def classify(url, file_type):
    b = os.path.basename(urllib.parse.urlparse(url).path).upper()
    if ".ZIP" in b or "ZIP" in (file_type or "").upper():
        if "FIN" in b:
            return "fin_zip"
        # old-scheme <seq>.zip — in practice these ARE the FS filings
        # (verified 2026-12-13: 22012323.zip = 'งบการเงิน ประจำปี 2564')
        return "zip"
    if "NWS" in b:
        return "news_pdf"
    if "AR" in b or "ANNUAL" in b:
        return "annual_report"
    return (file_type or "other").lower()


def search_page(pg, t, fd, td, page):
    path = ("/api/set/news/search?symbol=%s&perPage=%d&page=%d"
            "&fromDate=%s&toDate=%s&lang=th"
            % (t, PER_PAGE, page, dmy(fd), dmy(td)))
    s, body = api_get(pg, path)
    if s != 200:
        return None, s, body[:200]
    try:
        return json.loads(body), s, ""
    except Exception:
        return None, s, "bad json"


def collect_ticker(pg, t, window_start, today, idx, idx_seen, out, seen,
                   detail_all, max_items, stats):
    """Walk year chunks across the allowed window; returns rows written."""
    written = 0
    y = window_start.year
    while date(y, 1, 1) <= today:
        fd = max(date(y, 1, 1), window_start)
        td = min(date(y, 12, 31), today)
        if fd > td:
            y += 1
            continue
        # first page (page=0, zero-indexed) gives totalCount + items
        d, s, err = search_page(pg, t, fd, td, 0)
        if d is None:
            print("  %s %d search HTTP %s %s" % (t, y, s, err), flush=True)
            stats["errors"] += 1
            y += 1
            continue
        total = d.get("totalCount") or 0
        items = list(d.get("newsInfoList") or [])
        npages = min(MAX_PAGES, (total + PER_PAGE - 1) // PER_PAGE)
        empty_streak = 0
        # page is 0-indexed: page 0 already fetched above
        for page in range(1, npages):
            time.sleep(SLEEP)
            d, s, err = search_page(pg, t, fd, td, page)
            if d is None:
                # retry once before giving up on the page
                time.sleep(2)
                d, s, err = search_page(pg, t, fd, td, page)
            lst = (d or {}).get("newsInfoList") or []
            if not lst:
                empty_streak += 1
                if empty_streak >= 2:
                    break
                continue
            empty_streak = 0
            items.extend(lst)
            if len(items) >= total:
                break
        # dedupe preserving order
        uniq, seen_ids = [], set()
        for it in items:
            if it.get("id") not in seen_ids:
                seen_ids.add(it.get("id"))
                uniq.append(it)

        # index every item
        for it in uniq:
            nid = str(it.get("id") or "")
            if not nid or (t, nid) in idx_seen:
                continue
            idx.write(json.dumps({
                "ticker": t, "news_id": nid,
                "datetime": it.get("datetime"),
                "headline": it.get("headline"),
                "page_url": it.get("url"),
            }, ensure_ascii=False) + "\n")
            idx_seen.add((t, nid))
        idx.flush()

        # detail-fetch plausible filings
        n_file = 0
        yr_written = 0
        for it in uniq:
            nid = str(it.get("id") or "")
            if not nid or (t, nid) in seen:
                continue
            if not detail_all and not _likely_filing(it):
                continue
            try:
                ds, db = api_get(
                    pg, "/api/set/news/%s/detail?symbol=%s&lang=th"
                    % (nid, t))
                if ds != 200:
                    continue
                det = json.loads(db)
            except Exception:
                stats["errors"] += 1
                continue
            url = det.get("downloadUrl") or ""
            if not url:
                continue
            row = {
                "ticker": t,
                "news_id": nid,
                "filing_date": (det.get("datetime")
                                or it.get("datetime") or "")[:10],
                "type": classify(url, det.get("fileType")),
                "file_name": os.path.basename(
                    urllib.parse.urlparse(url).path),
                "url": url,
                "headline": det.get("headline")
                or it.get("headline"),
                "file_type": det.get("fileType"),
                "enum_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            out.flush()
            seen.add((t, nid))
            written += 1
            yr_written += 1
            n_file += 1
            if max_items and stats["rows"] + written >= max_items:
                break
            time.sleep(SLEEP)
        stats["items"] += len(uniq)
        stats["rows"] += yr_written
        print("  %s %d: items=%d file_rows=%d total=%d"
              % (t, y, len(uniq), n_file, total), flush=True)
        if max_items and stats["rows"] >= max_items:
            return written
        y += 1
    return written


def resolve_window_start(pg, probe_symbol="ADVANC"):
    """Earliest fromDate the server accepts (~today-5y, rolling)."""
    today = date.today()
    fd = today - timedelta(days=1820)
    for _ in range(15):
        d, s, err = search_page(pg, probe_symbol, fd, today, 0)
        if s == 400 and "Date not allowed" in (err or ""):
            fd += timedelta(days=14)
            continue
        if d is not None:
            return fd
        fd += timedelta(days=14)
    return today - timedelta(days=365)


# headline hints that a news item is likely a periodic filing/attachment
# worth a detail fetch. Kept broad — misses are worse than extra calls.
FILING_HINTS = ("งบการเงิน", "ผลประกอบการ", "ผลการดำเนินงาน", "ไตรมาส",
                "ประจำปี", "F45", "F50", "F55", "F86", "F22", "F23",
                "annual", "financial", "audited", "ตรวจสอบ", "แบบแสดง",
                "six-months", "งวด")


def _likely_filing(it):
    h = (it.get("headline") or "")
    return any(k in h for k in FILING_HINTS)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tickers", default=None)
    ap.add_argument("--detail-all", action="store_true",
                    help="fetch detail for every news item, not just "
                         "likely-filing headlines")
    ap.add_argument("--max-items", type=int, default=0)
    a = ap.parse_args()
    ts = ([t.strip().upper() for t in a.tickers.split(",") if t.strip()]
          if a.tickers else default_tickers())

    os.makedirs(DATA, exist_ok=True)
    seen = set()
    if os.path.exists(OUT):
        for line in open(OUT):
            try:
                r = json.loads(line)
                seen.add((r["ticker"], str(r["news_id"])))
            except Exception:
                pass
    out = open(OUT, "a")
    idx_seen = set()
    if os.path.exists(IDX):
        for line in open(IDX):
            try:
                r = json.loads(line)
                idx_seen.add((r["ticker"], str(r["news_id"])))
            except Exception:
                pass
    idx = open(IDX, "a")

    stats = {"tickers": 0, "items": 0, "rows": 0, "errors": 0}
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome",
                              headless=False, args=["--no-sandbox"])
        ctx = b.new_context(locale="th-TH")
        pg = ctx.new_page()
        warm(pg)
        today = date.today()
        window_start = resolve_window_start(pg)
        print("window_start=%s (rolling ~5y cap)" % window_start,
              flush=True)

        for ti, t in enumerate(ts):
            before = stats["rows"]
            collect_ticker(pg, t, window_start, today, idx, idx_seen,
                           out, seen, a.detail_all, a.max_items, stats)
            stats["tickers"] += 1
            print("[%d/%d] %s +%d rows (cum %d)"
                  % (ti + 1, len(ts), t, stats["rows"] - before,
                     stats["rows"]), flush=True)
            if a.max_items and stats["rows"] >= a.max_items:
                break
        b.close()
    out.close()
    idx.close()
    print("ENUM DONE", json.dumps(stats), flush=True)


if __name__ == "__main__":
    main()
