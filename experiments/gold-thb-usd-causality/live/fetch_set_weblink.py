#!/usr/bin/env python3
"""Download files from weblink.set.or.th (Incapsula-walled SET document host).

Technique: headed Chrome under xvfb-run auto-solves the Incapsula JS challenge
in ~5s, setting visid_incap/incap_ses cookies. playwright context.request then
shares the cookie jar -> clean 200, no CORS (APIRequestContext is not a page
fetch). curl/python-requests get a 403 challenge page.

Usage:
  xvfb-run -a .venv/bin/python live/fetch_set_weblink.py <url> [<url> ...]
  # saves to data/set50_factsheets/filings/<basename> ; prints JSON lines

Requires: playwright + google-chrome + xvfb-run (all present on tony-dell).
"""
import json, os, sys
from playwright.sync_api import sync_playwright

OUT = os.path.join(os.path.dirname(__file__), "..", "data",
                   "set50_factsheets", "filings")
WARM = "https://www.set.or.th/th/market"


def main(urls):
    os.makedirs(OUT, exist_ok=True)
    results = []
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome",
                              headless=False, args=["--no-sandbox"])
        ctx = b.new_context(accept_downloads=True, locale="th-TH")
        pg = ctx.new_page()
        pg.goto(WARM, wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(4000)
        for url in urls:
            rec = {"url": url}
            try:
                # touch the weblink host so Incapsula issues cookies for it
                try:
                    pg.goto(url, wait_until="domcontentloaded", timeout=30000)
                except Exception:
                    pass
                pg.wait_for_timeout(8000)
                resp = ctx.request.get(url, timeout=90000)
                body = resp.body()
                rec.update(status=resp.status,
                           ctype=resp.headers.get("content-type", ""),
                           bytes=len(body))
                if resp.status == 200 and len(body) > 100:
                    name = os.path.basename(url.split("?")[0]) or "download.bin"
                    path = os.path.join(OUT, name)
                    with open(path, "wb") as f:
                        f.write(body)
                    rec["saved"] = path
                else:
                    rec["head"] = body[:120].decode("utf-8", "replace")
            except Exception as e:
                rec["error"] = str(e)[:200]
            results.append(rec)
            print(json.dumps(rec, ensure_ascii=False), flush=True)
        b.close()
    return 0 if all(r.get("status") == 200 for r in results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
