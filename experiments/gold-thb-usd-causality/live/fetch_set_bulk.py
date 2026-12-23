#!/usr/bin/env python3
"""Bulk-harvest SET factsheet API + weblink filing zips for SET50 stocks.

Two phases (run under xvfb-run for Incapsula):
  api    - for each ticker, page-context fetch of /api/set/* endpoints ->
           data/set50_factsheets/api/<T>/<slug>.json (resumable)
  files  - collect downloadUrls from saved API JSON -> weblink.set.or.th
           zips -> data/set50_factsheets/filings/<T>/<file> (resumable)
  all    - api then files

Incapsula notes:
  - www.set.or.th: one warmed page session covers all /api/set/* fetches.
    If a response is HTML (challenge), reload the page and retry.
  - weblink.set.or.th: needs its own challenge solve; we navigate to the
    first zip URL once, wait ~8s, then context.request.get() shares the
    cookie jar for all subsequent downloads (no CORS on APIRequestContext).

Usage:
  xvfb-run -a .venv/bin/python live/fetch_set_bulk.py api [--tickers A,B]
  xvfb-run -a .venv/bin/python live/fetch_set_bulk.py files
  xvfb-run -a .venv/bin/python live/fetch_set_bulk.py all
"""
import json, os, re, sys, time, argparse, datetime

ROOT = os.path.join(os.path.dirname(__file__), "..")
DATA = os.path.join(ROOT, "data", "set50_factsheets")
API_DIR = os.path.join(DATA, "api")
FIL_DIR = os.path.join(DATA, "filings")
MANIFEST = os.path.join(DATA, "filing_manifest.jsonl")
PRICE_DIR = os.path.join(ROOT, "data", "set50_stocks")
INDEX_TICKERS = {"SET", "SET50", "SET100", "SETHD"}
ORIGIN = "https://www.set.or.th"

ENDPOINTS = [
    ("factsheet_fin_bs",    "/api/set/factsheet/{t}/financialstatement?accountType=balance_sheet&lang=th"),
    ("factsheet_fin_is",    "/api/set/factsheet/{t}/financialstatement?accountType=income_statement&lang=th"),
    ("factsheet_fin_cf",    "/api/set/factsheet/{t}/financialstatement?accountType=cash_flow&lang=th"),
    ("factsheet_submission","/api/set/factsheet/{t}/financialstatement-submission?lang=th"),
    ("factsheet_ratio",     "/api/set/factsheet/{t}/financial-ratio?lang=th"),
    ("factsheet_highlight", "/api/set/factsheet/{t}/highlight-data?lang=th"),
    ("factsheet_growth",    "/api/set/factsheet/{t}/financial-growth?lang=th"),
    ("factsheet_priceperf", "/api/set/factsheet/{t}/price-performance?lang=th"),
    ("factsheet_trading",   "/api/set/factsheet/{t}/trading-stat?lang=th"),
    ("stock_overview",      "/api/set/stock/{t}/overview?lang=th"),
    ("stock_info",          "/api/set/stock/{t}/info?lang=th"),
    ("stock_shareholder",   "/api/set/stock/{t}/shareholder?lang=th"),
    ("stock_corpaction",    "/api/set/stock/{t}/corporate-action?lang=th"),
    ("stock_divhist",       "/api/set/stock/{t}/corporate-action/historical?caType=XD&lang=th"),
    ("stock_chart5y",       "/api/set/stock/{t}/chart-comparison?period=5Y&lang=th"),
    ("company_board",       "/api/set/company/{t}/board-of-director?lang=th"),
    ("stock_latest_full",   "/api/set/stock/{t}/financialstatement/latest-full-financialstatement?lang=th"),
]

FETCH_JS = """async (u) => {
    const x = await fetch(u, {headers: {Accept: "application/json"}});
    const t = await x.text();
    return {s: x.status, ct: x.headers.get("content-type") || "", b: t};
}"""


def tickers(arg=None):
    if arg:
        return [t.strip().upper() for t in arg.split(",") if t.strip()]
    out = []
    for f in sorted(os.listdir(PRICE_DIR)):
        if f.endswith(".csv"):
            t = f[:-4].upper()
            if t not in INDEX_TICKERS:
                out.append(t)
    return out


def slug_path(t, slug):
    return os.path.join(API_DIR, t, slug + ".json")


def is_json_body(ct, body):
    return "json" in ct or body.lstrip()[:1] in "[{"


def warm_set_page(pg):
    pg.goto(ORIGIN + "/th/market", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(5000)


def api_fetch(pg, path, retries=2):
    """Same-origin fetch via the warmed page. Returns (status, ctype, text)."""
    r = {"s": 0, "ct": "", "b": ""}
    for attempt in range(retries + 1):
        try:
            r = pg.evaluate(FETCH_JS, ORIGIN + path)
            if r["s"] == 200 and is_json_body(r["ct"], r["b"]):
                return r["s"], r["ct"], r["b"]
            if attempt < retries:
                warm_set_page(pg)
                time.sleep(3)
        except Exception:
            if attempt < retries:
                warm_set_page(pg)
                time.sleep(3)
            else:
                raise
    return r["s"], r["ct"], r["b"]


def phase_api(tickers_arg, refresh=False):
    from playwright.sync_api import sync_playwright
    ts = tickers(tickers_arg)
    stats = {"ok": 0, "skip": 0, "fail": 0}
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome",
                              headless=False, args=["--no-sandbox"])
        ctx = b.new_context(locale="th-TH")
        pg = ctx.new_page()
        warm_set_page(pg)
        for i, t in enumerate(ts):
            tdir = os.path.join(API_DIR, t)
            os.makedirs(tdir, exist_ok=True)
            tl = t.lower()
            for slug, tpl in ENDPOINTS:
                fp = slug_path(t, slug)
                if not refresh and os.path.exists(fp) and os.path.getsize(fp) > 4:
                    stats["skip"] += 1
                    continue
                path = tpl.format(t=tl)
                try:
                    s, ct, body = api_fetch(pg, path)
                    if s == 200 and is_json_body(ct, body):
                        with open(fp, "w") as f:
                            f.write(body)
                        stats["ok"] += 1
                    else:
                        stats["fail"] += 1
                        print("[%d/%d] %s %s: HTTP %s non-JSON" % (i + 1, len(ts), t, slug, s), flush=True)
                except Exception as e:
                    stats["fail"] += 1
                    print("[%d/%d] %s %s: %s %s" % (i + 1, len(ts), t, slug, type(e).__name__, str(e)[:80]), flush=True)
                time.sleep(0.3)
            print("[%d/%d] %s done" % (i + 1, len(ts), t), flush=True)
        b.close()
    print("API phase:", json.dumps(stats), flush=True)


def find_urls(o):
    if isinstance(o, dict):
        for k, v in o.items():
            if k == "downloadUrl" and isinstance(v, str) and "weblink.set.or.th" in v:
                yield v
            else:
                yield from find_urls(v)
    elif isinstance(o, list):
        for v in o:
            yield from find_urls(v)


ISO_DATE = re.compile(r"20\d{2}-\d{2}-\d{2}")
DMY_DATE = re.compile(r"(\d{2})/(\d{2})/(20\d{2})")

# files-phase scope (card set-all-universe-expand): tier-1 price-dir
# tickers unconditionally + any other api/<T>/ whose
# factsheet_submission.json shows a filing date within the last 10 days.
# Without this gate the ~900-ticker universe sweep would make the files
# phase try to download weblink zips for every listed company (many GB).
FILES_RECENT_DAYS = 10


def newest_submission_date(t):
    """Newest ISO-ish date found in api/<T>/factsheet_submission.json."""
    try:
        raw = open(slug_path(t, "factsheet_submission"),
                   encoding="utf-8", errors="replace").read()
    except OSError:
        return None
    dates = ISO_DATE.findall(raw)
    dates += ["%s-%s-%s" % (m.group(3), m.group(2), m.group(1))
              for m in DMY_DATE.finditer(raw)]
    return max(dates) if dates else None


def files_scope():
    """Tickers allowed into manifest scan + files phase."""
    scope = set(tickers())          # tier-1: set50_stocks csvs
    cutoff = (datetime.date.today()
              - datetime.timedelta(days=FILES_RECENT_DAYS)).isoformat()
    if os.path.isdir(API_DIR):
        for t in os.listdir(API_DIR):
            tdir = os.path.join(API_DIR, t)
            if t in scope or not os.path.isdir(tdir):
                continue
            d = newest_submission_date(t)
            if d and d >= cutoff:
                scope.add(t)
    return scope


def collect_manifest(scope=None):
    """Scan saved API JSONs for weblink downloadUrls -> manifest jsonl.

    scope=None scans every api/<T>/ (legacy); pass files_scope() to
    restrict to tier-1 + new filers.
    """
    if scope is None:
        scope = set(os.listdir(API_DIR))
    seen = set()
    n = 0
    if os.path.exists(MANIFEST):
        for line in open(MANIFEST):
            try:
                seen.add(json.loads(line)["url"])
            except Exception:
                pass
    with open(MANIFEST, "a") as mf:
        for t in sorted(scope):
            tdir = os.path.join(API_DIR, t)
            if not os.path.isdir(tdir):
                continue
            for fn in sorted(os.listdir(tdir)):
                if not fn.endswith(".json"):
                    continue
                try:
                    d = json.load(open(os.path.join(tdir, fn)))
                except Exception:
                    continue
                for url in find_urls(d):
                    if url in seen:
                        continue
                    seen.add(url)
                    mf.write(json.dumps({
                        "ticker": t, "endpoint": fn[:-5], "url": url,
                        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                    }, ensure_ascii=False) + "\n")
                    n += 1
    print("manifest: +%d new urls (total %d)" % (n, len(seen)), flush=True)


def phase_files():
    scope = files_scope()
    collect_manifest(scope)
    entries = []
    for line in open(MANIFEST):
        try:
            entries.append(json.loads(line))
        except Exception:
            pass
    by_ticker = {}
    for e in entries:
        if e.get("ticker") in scope:
            by_ticker.setdefault(e["ticker"], []).append(e["url"])
    done = {"ok": 0, "skip": 0, "fail": 0}
    todo = [(t, u) for t, urls in sorted(by_ticker.items()) for u in sorted(set(urls))]
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome",
                              headless=False, args=["--no-sandbox"])
        ctx = b.new_context(accept_downloads=True, locale="th-TH")
        pg = ctx.new_page()
        pg.goto(ORIGIN + "/th/market", wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(4000)
        warmed = False
        for i, (t, url) in enumerate(todo):
            name = os.path.basename(url.split("?")[0]) or "download.bin"
            tdir = os.path.join(FIL_DIR, t)
            os.makedirs(tdir, exist_ok=True)
            fp = os.path.join(tdir, name)
            if os.path.exists(fp) and os.path.getsize(fp) > 100:
                done["skip"] += 1
                continue
            if not warmed:
                try:
                    pg.goto(url, wait_until="domcontentloaded", timeout=30000)
                except Exception:
                    pass
                pg.wait_for_timeout(8000)
                warmed = True
            try:
                resp = ctx.request.get(url, timeout=90000)
                body = resp.body()
                if resp.status == 200 and len(body) > 100:
                    with open(fp, "wb") as f:
                        f.write(body)
                    done["ok"] += 1
                else:
                    done["fail"] += 1
                    print("[%d/%d] %s %s: HTTP %s %dB" % (i + 1, len(todo), t, name, resp.status, len(body)), flush=True)
                    if resp.status in (401, 403, 503):
                        warmed = False
                        pg.wait_for_timeout(5000)
            except Exception as e:
                done["fail"] += 1
                print("[%d/%d] %s %s: %s %s" % (i + 1, len(todo), t, name, type(e).__name__, str(e)[:80]), flush=True)
            if (i + 1) % 25 == 0:
                print("[%d/%d] progress %s" % (i + 1, len(todo), done), flush=True)
            time.sleep(0.4)
        b.close()
    print("Files phase:", json.dumps(done), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=["api", "files", "all"])
    ap.add_argument("--tickers", default=None)
    ap.add_argument("--refresh", action="store_true",
                    help="re-fetch API JSONs even if already saved (files phase "
                         "still dedups by URL)")
    a = ap.parse_args()
    if a.phase in ("api", "all"):
        phase_api(a.tickers, refresh=a.refresh)
    if a.phase in ("files", "all"):
        phase_files()
