#!/usr/bin/env python3
"""Probe SET news/disclosure endpoints for pre-2023 filing enumeration.

Card set-fundamentals-pre2023-backfill STEP 1. Runs on tony-dell under
xvfb-run (Incapsula). Two modes:

  capture  - load /th/market/news-and-alert/news, record every /api/
             request the page makes (XHR/fetch), incl. after scrolling
             and clicking pagination/load-more. Prints + saves JSON.
  fetch    - warmed-page fetch() of candidate endpoint paths (variants
             of /api/set/news etc.), prints status/ctype/body head.

Usage (from experiments/gold-thb-usd-causality/):
  xvfb-run -a .venv/bin/python live/probe_set_news_enum.py capture
  xvfb-run -a .venv/bin/python live/probe_set_news_enum.py fetch path1 path2 ...
"""
import json
import sys
import time
from playwright.sync_api import sync_playwright

ORIGIN = "https://www.set.or.th"
NEWS_PAGE = "/th/market/news-and-alert/news"
OUT = "/tmp/set_news_probe.json"

FETCH_JS = """async (u) => {
    const x = await fetch(u, {headers: {Accept: "application/json"}});
    const t = await x.text();
    return {s: x.status, ct: x.headers.get("content-type") || "", b: t.slice(0, 6000)};
}"""


def warm(pg):
    pg.goto(ORIGIN + "/th/market", wait_until="domcontentloaded",
            timeout=60000)
    pg.wait_for_timeout(5000)


def capture():
    calls = []
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome",
                              headless=False, args=["--no-sandbox"])
        ctx = b.new_context(locale="th-TH", viewport={"width": 1400,
                                                    "height": 900})
        pg = ctx.new_page()

        def on_request(req):
            u = req.url
            if "/api/" in u or "weblink" in u:
                calls.append({"method": req.method, "url": u,
                              "resource": req.resource_type,
                              "headers": {k: v for k, v in
                                          req.headers.items()
                                          if not k.startswith(":")},
                              "post": (req.post_data or "")[:500]})

        def on_response(resp):
            u = resp.url
            if "/api/" in u:
                try:
                    body = resp.text()
                except Exception:
                    body = ""
                for c in calls:
                    if c["url"] == u and "body_head" not in c:
                        c["status"] = resp.status
                        c["ctype"] = resp.headers.get("content-type", "")
                        c["body_head"] = body[:800]
                        break

        pg.on("request", on_request)
        pg.on("response", on_response)
        warm(pg)
        pg.goto(ORIGIN + NEWS_PAGE, wait_until="domcontentloaded",
                timeout=60000)
        pg.wait_for_timeout(8000)
        # scroll to trigger lazy loads / infinite scroll
        for _ in range(6):
            pg.mouse.wheel(0, 3000)
            pg.wait_for_timeout(1500)
        # try clicking pagination / load-more candidates
        for sel in ["text=โหลดเพิ่มเติม", "text=Load more", ".pagination button",
                    "button:has-text('ถัดไป')", "a:has-text('ถัดไป')"]:
            try:
                el = pg.query_selector(sel)
                if el:
                    el.click()
                    pg.wait_for_timeout(4000)
                    print("clicked", sel, flush=True)
            except Exception:
                pass
        pg.wait_for_timeout(4000)
        # click period presets to learn the ranged-query param shape
        n_calls = len(calls)
        for sel in ["text=5D", "text=1M", "text=3M", "text=ข่าววันนี้"]:
            try:
                el = pg.query_selector(sel)
                if el:
                    el.click()
                    pg.wait_for_timeout(5000)
                    print("clicked period", sel, flush=True)
            except Exception:
                pass
        # dump any api calls made by the preset clicks
        for c in calls[n_calls:]:
            if "cms" in c["url"] or "/api/set/" in c["url"]:
                print("PRESET-CALL", c["method"], c["url"], flush=True)
        b.close()
    with open(OUT, "w") as f:
        json.dump(calls, f, ensure_ascii=False, indent=1)
    print("captured %d api calls -> %s" % (len(calls), OUT))
    for c in calls:
        print(json.dumps({k: c.get(k) for k in
                          ("method", "url", "status", "post")},
                         ensure_ascii=False))


def fetch(paths, referer=ORIGIN + "/th/market"):
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome",
                              headless=False, args=["--no-sandbox"])
        ctx = b.new_context(locale="th-TH")
        pg = ctx.new_page()
        pg.goto(referer, wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(5000)
        for path in paths:
            u = path if path.startswith("http") else ORIGIN + path
            try:
                r = pg.evaluate(FETCH_JS, u)
                print("=== %s -> %s %s" % (path, r["s"], r["ct"]))
                print(r["b"][:1200])
            except Exception as e:
                print("=== %s -> ERR %s" % (path, str(e)[:200]))
            time.sleep(0.5)
        b.close()


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "capture"
    if mode == "capture":
        capture()
    elif mode == "fetch":
        fetch(sys.argv[2:])
    elif mode == "fetchnews":
        fetch(sys.argv[2:], referer=ORIGIN + NEWS_PAGE)
