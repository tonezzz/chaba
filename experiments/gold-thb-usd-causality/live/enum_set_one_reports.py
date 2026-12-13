#!/usr/bin/env python3
"""Enumerate SET 'One Report' (F56-1 annual report) zip URLs per ticker.

Card set-fundamentals-pre2023-backfill — SIDE LANE discovered 2026-12-13:
  GET /api/set/company/<T>/report/one?lang=th
      -> [{symbol, receiveDate, year, url, remark, showGenAI}, ...]
returns the latest ~5 annual One-Report filings per company
(urls under weblink.set.or.th/dat/f56/...). The endpoint ignores
limit/page/year params — 5 rows is a hard cap.

IMPORTANT: these zips contain the annual report as PDFs
(ONE_REPORT_*.PDF / FINANCIAL_*.PDF), NOT FINANCIAL_STATEMENTS.{XLSX,XLS}
— parse_set_filings_xlsx.py yields no_xlsx for them. Kept in a SEPARATE
manifest (one_report_urls.jsonl) so fetch_set_filings_backfill.py does
not pull ~50MB PDF zips that produce zero panel rows. Value: URL list
for a future PDF/XBRL lane + confirms which fiscal years exist.

Bonus finding (same session): old-scheme One-Report zips are
guessable — dat/f56/F<company4>T<ccyy>.zip serves FY<ccyy> reports back
to ~2013 (verified ADVANC F0268T19..T13 = 200; F0268T20 = 403 exists-
but-denied). Company code = first 4 chars of any f56/news FIN zip name.
Not harvested here (PDF-only), documented in dispatch outcome.

Output: data/set50_factsheets/one_report_urls.jsonl
Resumable: (ticker, year) rows already present are skipped.

Usage (from experiments/gold-thb-usd-causality/):
  xvfb-run -a .venv/bin/python live/enum_set_one_reports.py [--tickers A,B]
"""
import json
import os
import sys
import time
import argparse
from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from enum_set_filings import (DATA, api_get, warm,
                              default_tickers)  # noqa: E402

OUT = os.path.join(DATA, "one_report_urls.jsonl")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tickers", default=None)
    a = ap.parse_args()
    ts = ([t.strip().upper() for t in a.tickers.split(",") if t.strip()]
          if a.tickers else default_tickers())

    seen = set()
    if os.path.exists(OUT):
        for line in open(OUT):
            try:
                r = json.loads(line)
                seen.add((r["ticker"], r.get("year")))
            except Exception:
                pass
    out = open(OUT, "a")

    stats = {"tickers": 0, "rows": 0, "errors": 0}
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome",
                              headless=False, args=["--no-sandbox"])
        ctx = b.new_context(locale="th-TH")
        pg = ctx.new_page()
        warm(pg)
        for t in ts:
            before = stats["rows"]
            try:
                s, body = api_get(
                    pg, "/api/set/company/%s/report/one?lang=th" % t)
                if s != 200:
                    stats["errors"] += 1
                    print("%s HTTP %s" % (t, s), flush=True)
                else:
                    for r in json.loads(body):
                        key = (t, r.get("year"))
                        if key in seen:
                            continue
                        out.write(json.dumps({
                            "ticker": t,
                            "year": r.get("year"),
                            "receive_date": (r.get("receiveDate")
                                             or "")[:10],
                            "url": r.get("url"),
                            "file_name": os.path.basename(
                                (r.get("url") or "").split("?")[0]),
                            "enum_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                        }, ensure_ascii=False) + "\n")
                        seen.add(key)
                        stats["rows"] += 1
            except Exception as e:
                stats["errors"] += 1
                print("%s ERR %s" % (t, str(e)[:80]), flush=True)
            out.flush()
            stats["tickers"] += 1
            print("[%d/%d] %s +%d (cum %d)"
                  % (stats["tickers"], len(ts), t,
                     stats["rows"] - before, stats["rows"]), flush=True)
            time.sleep(0.35)
        b.close()
    out.close()
    print("ONE-REPORT ENUM DONE", json.dumps(stats), flush=True)


if __name__ == "__main__":
    main()
