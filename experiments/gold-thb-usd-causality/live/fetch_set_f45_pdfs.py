#!/usr/bin/env python3
"""Download SET F45 (สรุปผลการดำเนินงาน) quarterly PDFs per bank.

Card per-bank-credit-detail-harvest-segment-l-657a13. Runs on tony-dell
under xvfb-run (Incapsula on weblink.set.or.th — same cookie-jar
technique as fetch_set_filings_backfill.py).

Input : data/set50_factsheets/filing_urls_pre2023.jsonl
        rows with a .pdf downloadUrl whose headline carries "(F45)".
Output: data/set50_factsheets/f45_pdfs/<T>/<basename>
Resume-safe: existing files >100B skipped; ~0.35s between downloads,
re-warm on 401/403/503.

Usage (from experiments/gold-thb-usd-causality/):
  xvfb-run -a .venv/bin/python live/fetch_set_f45_pdfs.py
      [--tickers BBL,KBANK] [--limit N] [--sleep 0.35]
"""
import json
import os
import sys
import time
import argparse
from playwright.sync_api import sync_playwright

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DATA = os.path.join(ROOT, "data", "set50_factsheets")
ENUM = os.path.join(DATA, "filing_urls_pre2023.jsonl")
OUT = os.path.join(DATA, "f45_pdfs")
ORIGIN = "https://www.set.or.th"


def collect(known_tickers, pattern):
    todo = []
    seen = set()
    for line in open(ENUM):
        try:
            r = json.loads(line)
        except Exception:
            continue
        if r.get("ticker") not in known_tickers:
            continue
        if pattern not in (r.get("headline") or ""):
            continue
        url = r.get("url") or ""
        if not url.lower().split("?")[0].endswith(".pdf"):
            continue
        if url in seen:
            continue
        seen.add(url)
        todo.append(r)
    return todo


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tickers", default="BBL,KBANK")
    ap.add_argument("--pattern", default="(F45)",
                    help="substring match on news headline")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--sleep", type=float, default=0.35)
    a = ap.parse_args()

    todo = collect(set(a.tickers.split(",")), a.pattern)
    todo.sort(key=lambda r: (r["ticker"], r.get("filing_date") or ""))
    print("todo: %d f45 pdf urls" % len(todo), flush=True)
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
                url.split("/")[-1].split("?")[0] or "download.pdf"
            tdir = os.path.join(a.out, t)
            os.makedirs(tdir, exist_ok=True)
            fp = os.path.join(tdir, name)
            if os.path.exists(fp) and os.path.getsize(fp) > 100 \
                    and open(fp, "rb").read(5) == b"%PDF-":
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
                if resp.status == 200 and body[:5] == b"%PDF-":
                    with open(fp, "wb") as f:
                        f.write(body)
                    stats["ok"] += 1
                else:
                    stats["fail"] += 1
                    print("[%d/%d] %s %s: HTTP %s %dB head=%r" % (
                        i + 1, len(todo), t, name, resp.status,
                        len(body), body[:30]), flush=True)
                    if resp.status in (401, 403, 503):
                        warmed = False
                        pg.wait_for_timeout(5000)
            except Exception as e:
                stats["fail"] += 1
                print("[%d/%d] %s %s: %s %s" % (
                    i + 1, len(todo), t, name, type(e).__name__,
                    str(e)[:80]), flush=True)
            if (i + 1) % 10 == 0:
                print("[%d/%d] progress %s" % (i + 1, len(todo), stats),
                      flush=True)
            time.sleep(a.sleep)
        b.close()
    print("DOWNLOAD DONE", json.dumps(stats), flush=True)


if __name__ == "__main__":
    main()
