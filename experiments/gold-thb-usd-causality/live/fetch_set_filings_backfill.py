#!/usr/bin/env python3
"""Download SET filing zips enumerated by enum_set_filings.py.

Card set-fundamentals-pre2023-backfill STEP 2. Runs on tony-dell under
xvfb-run (Incapsula on weblink.set.or.th — same cookie-jar technique as
fetch_set_weblink.py / fetch_set_bulk.py phase_files).

Input : data/set50_factsheets/filing_urls_pre2023.jsonl
        (rows with a .zip downloadUrl; type fin_zip|zip|other-zip)
Skip  : URLs already in filing_manifest.jsonl (banked by the daily
        collector) or files already on disk under filings/<T>/.
Output: data/set50_factsheets/filings/<T>/<basename>  (same layout as
        the daily files phase; parse_set_filings_xlsx.py picks them up
        automatically via xlsx_panel.done resume).

Resume-safe: existing files >100B are skipped; rerun continues where it
stopped. Polite: ~0.35s between downloads, re-warm on 401/403/503.

Usage (from experiments/gold-thb-usd-causality/):
  xvfb-run -a .venv/bin/python live/fetch_set_filings_backfill.py
      [--manifest-only] [--limit N] [--sleep 0.35]
"""
import json
import os
import sys
import time
import argparse
import urllib.parse
from playwright.sync_api import sync_playwright

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DATA = os.path.join(ROOT, "data", "set50_factsheets")
ENUM = os.path.join(DATA, "filing_urls_pre2023.jsonl")
MANIFEST = os.path.join(DATA, "filing_manifest.jsonl")
FIL_DIR = os.path.join(DATA, "filings")
ORIGIN = "https://www.set.or.th"


def is_zip_url(url):
    path = urllib.parse.urlparse(url).path.lower()
    return path.endswith(".zip")


def load_known_urls():
    """URLs already banked via the API manifest."""
    known = set()
    if os.path.exists(MANIFEST):
        for line in open(MANIFEST):
            try:
                known.add(json.loads(line)["url"])
            except Exception:
                pass
    return known


def collect_todo(known):
    todo = []
    seen = set()
    for line in open(ENUM):
        try:
            r = json.loads(line)
        except Exception:
            continue
        url = r.get("url") or ""
        if not is_zip_url(url) or url in known or url in seen:
            continue
        seen.add(url)
        todo.append(r)
    return todo


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--sleep", type=float, default=0.35)
    ap.add_argument("--manifest-only", action="store_true",
                    help="just print the todo list stats, no downloads")
    a = ap.parse_args()

    known = load_known_urls()
    todo = collect_todo(known)
    print("todo: %d zip urls (%d already in api manifest)"
          % (len(todo), len(known)), flush=True)
    if a.manifest_only:
        from collections import Counter
        print(Counter(r["ticker"] for r in todo).most_common())
        return
    if a.limit:
        todo = todo[:a.limit]

    stats = {"ok": 0, "skip": 0, "fail": 0}
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome",
                              headless=False, args=["--no-sandbox"])
        ctx = b.new_context(accept_downloads=True, locale="th-TH")
        pg = ctx.new_page()
        pg.goto(ORIGIN + "/th/market", wait_until="domcontentloaded",
                timeout=60000)
        pg.wait_for_timeout(4000)
        warmed = False
        for i, r in enumerate(todo):
            t = r["ticker"]
            url = r["url"]
            name = r.get("file_name") or \
                os.path.basename(url.split("?")[0]) or "download.bin"
            tdir = os.path.join(FIL_DIR, t)
            os.makedirs(tdir, exist_ok=True)
            fp = os.path.join(tdir, name)
            if os.path.exists(fp) and os.path.getsize(fp) > 100:
                stats["skip"] += 1
                continue
            if not warmed:
                try:
                    pg.goto(url, wait_until="domcontentloaded",
                            timeout=30000)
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
                    stats["ok"] += 1
                else:
                    stats["fail"] += 1
                    print("[%d/%d] %s %s: HTTP %s %dB" % (
                        i + 1, len(todo), t, name, resp.status,
                        len(body)), flush=True)
                    if resp.status in (401, 403, 503):
                        warmed = False
                        pg.wait_for_timeout(5000)
            except Exception as e:
                stats["fail"] += 1
                print("[%d/%d] %s %s: %s %s" % (
                    i + 1, len(todo), t, name, type(e).__name__,
                    str(e)[:80]), flush=True)
            if (i + 1) % 25 == 0:
                print("[%d/%d] progress %s" % (i + 1, len(todo), stats),
                      flush=True)
            time.sleep(a.sleep)
        b.close()
    print("DOWNLOAD DONE", json.dumps(stats), flush=True)


if __name__ == "__main__":
    main()
