#!/usr/bin/env python3
"""harvest_set_api.py — pull SET major-shareholder + board snapshots for
the group-registry universe (card corporate-group-registry-v1, OPS-2525;
Tony directive 2026-12-15: 'shareholders name surely can tell a strong
relation').

www.set.or.th is Incapsula-walled: plain requests get a 403 JS challenge.
Same warmed-page technique as
experiments/gold-thb-usd-causality/live/fetch_set_bulk.py — headed Chrome
under xvfb-run solves the challenge once, then page-context fetch() calls
share the cookie jar.

Endpoints harvested per ticker (lang=en):
  /api/set/stock/{T}/shareholder?lang=en
      -> {bookCloseDate, totalShareholder, percentScriptless,
          majorShareholders[{name, numberOfShare, percentOfShare,
          isThaiNVDR, sequence}]}
      bookCloseDate = the Form 56-1 annual filing's book-close date —
      this IS the annual major-shareholder disclosure (>5% table plus
      the top-10 tail), i.e. the filing data the card asks for, served
      through SET's official API rather than raw XBRL.
  /api/set/company/{T}/board-of-director?lang=en
      -> [{name, positions[]}] — director names incl. military titles
      ('Police Captain ...'), used for military_affiliated tagging.

Cache layout (gitignored):
  data/group-registry/universe.json          coverage universe
  data/group-registry/set-api/<T>.json       {harvested_at, shareholder,
                                              board}
  data/group-registry/set-api/_errors.jsonl  per-ticker failures

Usage (needs playwright + google-chrome + xvfb-run):
  xvfb-run -a .venv-harvest/bin/python \
      scripts/group-registry/harvest_set_api.py [--tickers A,B] [--refresh]
"""
import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "group-registry"
OUT = DATA / "set-api"
UNIVERSE = DATA / "universe.json"
ERR = OUT / "_errors.jsonl"
ORIGIN = "https://www.set.or.th"
WARM = ORIGIN + "/en/market"

FETCH_JS = """async (u) => {
    const x = await fetch(u, {headers: {Accept: "application/json"}});
    const t = await x.text();
    return {s: x.status, ct: x.headers.get("content-type") || "", b: t};
}"""

ENDPOINTS = {
    "shareholder": "/api/set/stock/{t}/shareholder?lang=en",
    "board": "/api/set/company/{t}/board-of-director?lang=en",
}


def load_universe():
    u = json.loads(UNIVERSE.read_text())
    return u["universe"]


def harvest(tickers, refresh=False):
    from playwright.sync_api import sync_playwright

    OUT.mkdir(parents=True, exist_ok=True)
    todo = [t for t in tickers
            if refresh or not (OUT / f"{t}.json").exists()]
    print(f"{len(todo)} tickers to harvest", flush=True)
    if not todo:
        return 0
    ok = fail = 0
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome",
                              headless=False, args=["--no-sandbox"])
        ctx = b.new_context(locale="en-US")
        pg = ctx.new_page()
        pg.goto(WARM, wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(5000)
        for i, t in enumerate(todo, 1):
            rec = {"ticker": t,
                   "harvested_at": datetime.now(timezone.utc).isoformat(),
                   "shareholder": None, "board": None}
            for key, tpl in ENDPOINTS.items():
                url = ORIGIN + tpl.format(t=t)
                try:
                    r = pg.evaluate(FETCH_JS, url)
                    if r["s"] == 200 and "json" in r["ct"]:
                        rec[key] = json.loads(r["b"])
                    else:
                        rec.setdefault("errors", {})[key] = \
                            f"http {r['s']} {r['ct'][:40]}"
                except Exception as e:  # noqa: BLE001
                    rec.setdefault("errors", {})[key] = str(e)[:200]
            if rec["shareholder"] or rec["board"]:
                (OUT / f"{t}.json").write_text(json.dumps(rec))
                ok += 1
            else:
                fail += 1
                with ERR.open("a") as f:
                    f.write(json.dumps(rec) + "\n")
            if i % 20 == 0:
                print(f"  {i}/{len(todo)} ok={ok} fail={fail}", flush=True)
            time.sleep(0.15)
        b.close()
    print(f"done ok={ok} fail={fail}", flush=True)
    return 0 if fail == 0 else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tickers", help="comma list; default = universe")
    ap.add_argument("--refresh", action="store_true")
    a = ap.parse_args()
    tickers = ([t.strip().upper() for t in a.tickers.split(",")]
               if a.tickers else load_universe())
    return harvest(tickers, a.refresh)


if __name__ == "__main__":
    sys.exit(main())
