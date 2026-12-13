#!/usr/bin/env python3
"""Probe weblink.set.or.th for listing/search endpoints (Incapsula via
Playwright cookie jar — same technique as fetch_set_weblink.py).

Run on tony-dell: xvfb-run -a .venv/bin/python /tmp/probe_weblink_enum.py
"""
import json
import time
from playwright.sync_api import sync_playwright

PATHS = [
    "/", "/robots.txt", "/sitemap.xml",
    "/dat/", "/dat/news/", "/dat/news/202201/", "/dat/news/202212/",
    "/dat/news/201501/", "/dat/2022/", "/news/", "/search",
    "/api/", "/dat/news/index.json", "/dat/news/202211/index.json",
]
WARM_URL = ("https://weblink.set.or.th/dat/news/202611/"
            "0268FIN031120261746500613T.zip")


def main():
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome",
                              headless=False, args=["--no-sandbox"])
        ctx = b.new_context(locale="th-TH")
        pg = ctx.new_page()
        # warm weblink Incapsula cookie by navigating to a real file URL
        try:
            pg.goto(WARM_URL, wait_until="domcontentloaded", timeout=30000)
        except Exception:
            pass
        pg.wait_for_timeout(8000)
        for path in PATHS:
            url = "https://weblink.set.or.th" + path
            try:
                resp = ctx.request.get(url, timeout=30000)
                body = resp.body()
                head = body[:300].decode("utf-8", "replace")
                print("=== %s -> %s %s %dB ct=%s" % (
                    path, resp.status,
                    resp.headers.get("content-type", ""), len(body),
                    resp.headers.get("content-type", "")))
                print(head.replace("\n", " ")[:280])
            except Exception as e:
                print("=== %s -> ERR %s" % (path, str(e)[:150]))
            time.sleep(0.5)
        b.close()


if __name__ == "__main__":
    main()
