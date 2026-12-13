#!/usr/bin/env python3
"""Dump set.or.th news page HTML + _nuxt JS asset URLs, then fetch each
JS and grep for the news API call construction (fromDate/cms/v1/news).

Run on tony-dell: xvfb-run -a .venv/bin/python /tmp/dump_set_js.py
Writes /tmp/set_news_page.html and /tmp/set_js/*.js + hits.txt
"""
import os
import re
import sys
import time
from playwright.sync_api import sync_playwright

ORIGIN = "https://www.set.or.th"
PAGE = "/th/market/news-and-alert/news"
OUTDIR = "/tmp/set_js"


def main():
    os.makedirs(OUTDIR, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome",
                              headless=False, args=["--no-sandbox"])
        ctx = b.new_context(locale="th-TH")
        pg = ctx.new_page()
        pg.goto(ORIGIN + "/th/market", wait_until="domcontentloaded",
                timeout=60000)
        pg.wait_for_timeout(4000)
        pg.goto(ORIGIN + PAGE, wait_until="domcontentloaded",
                timeout=60000)
        pg.wait_for_timeout(6000)
        html = pg.content()
        with open("/tmp/set_news_page.html", "w") as f:
            f.write(html)
        srcs = re.findall(r'<script[^>]+src="([^"]+)"', html)
        srcs += re.findall(r'<link[^>]+href="([^"]+\.js[^"]*)"', html)
        print("scripts:", len(srcs))
        hits = []
        for i, s in enumerate(dict.fromkeys(srcs)):
            if not s.startswith("http"):
                s = ORIGIN + s
            try:
                r = ctx.request.get(s, timeout=60000)
                body = r.body()
                if r.status != 200:
                    print(i, r.status, s)
                    continue
                name = os.path.join(OUTDIR, "js%03d.js" % i)
                with open(name, "wb") as f:
                    f.write(body)
                txt = body.decode("utf-8", "replace")
                for pat in ("cms/v1/news", "fromDate", "news/set",
                            "api/cms"):
                    if pat in txt:
                        hits.append((s, pat))
                        print("HIT", pat, s)
            except Exception as e:
                print("ERR", s, str(e)[:100])
            time.sleep(0.2)
        with open(os.path.join(OUTDIR, "hits.txt"), "w") as f:
            for h in hits:
                f.write(repr(h) + "\n")
        b.close()


if __name__ == "__main__":
    main()
