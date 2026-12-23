#!/usr/bin/env python3
"""Forward collector for SET daily investor-type net flow (card
lab-set-foreign-flow-signal).

WHY: the flow study (research/flow_study.py) verified 2026-12-18 that
set.or.th publishes investor-type buy/sell/net ONLY as (a) trailing
~5 trading days DAILY via the chart endpoint and (b) monthly aggregates
(setmktstat CSV back to 1995). Historical daily flow does not exist
publicly — daily granularity accrues only forward from first run.

ENDPOINT (verified live 2026-12-18 via playwright+chrome on tony-dell):
  GET https://www.set.or.th/api/set/market/SET/investor-type-chart
    no/unknown period -> last ~5 trading days, DAILY net buy/sell per
      investor type in THB (signed: + = net buy):
      [{"date":"2026-12-17T00:00:00+07:00","institution":...,
        "proprietary":...,"foreign":...,"individual":...}]
    ?period=1Y -> 13 MONTHLY net points (same fields).
    ?period=5D -> same daily payload as no-param.
    All other period values -> 400. Date-range params are IGNORED.
    set.or.th returns 403 to non-browser agents — must fetch via
    playwright page.evaluate(fetch) after warming the origin (same
    pattern as primary_source_feeds.py).
  NOTE: investor-type composition changed 2025-11-16 (TRS moved from
  "foreign" to "proprietary"/brokerage accounts) — pre/post series are
  not strictly comparable; the page itself flags the break.

Run (host with playwright + chrome, e.g. tony-dell gold-lab venv):
  python3 research/fetch_set_investor_type.py [--chrome /usr/bin/google-chrome]
Writes (data/, gitignored):
  set_flow_daily.csv    date,market,investor_type,net_thb  (upsert by key)
  set_flow_monthly_api.csv  date,investor_type,net_thb    (period=1Y upsert)
Idempotent: re-running same day overwrites same keys.
"""
import argparse
import csv
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(ROOT)
OUT = os.path.join(EXP, "data")
ORIGIN = "https://www.set.or.th"
WARM_URL = ORIGIN + "/th/market/statistics/investor-type"
DAILY_CSV = os.path.join(OUT, "set_flow_daily.csv")
MONTHLY_CSV = os.path.join(OUT, "set_flow_monthly_api.csv")
MARKETS = ["SET", "MAI"]
TYPES = ["institution", "proprietary", "foreign", "individual"]

FETCH_JS = """async (path) => {
  const r = await fetch(path, {headers: {'Accept': 'application/json'}});
  return {s: r.status, t: await r.text()};
}"""


def _rows_from_chart(payload, market):
    out = []
    for rec in payload:
        d = str(rec.get("date", ""))[:10]
        for t in TYPES:
            v = rec.get(t)
            if v is None:
                continue
            out.append((d, market, t, float(v)))
    return out


def upsert(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    existing = {}
    if os.path.exists(path):
        with open(path) as fh:
            for r in csv.DictReader(fh):
                existing[(r["date"], r["market"], r["investor_type"])] = r
    for d, m, t, v in rows:
        existing[(d, m, t)] = {"date": d, "market": m,
                               "investor_type": t, "net_thb": v}
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["date", "market",
                                           "investor_type", "net_thb"])
        w.writeheader()
        for k in sorted(existing):
            w.writerow(existing[k])
    return len(existing)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome", default="/usr/bin/google-chrome")
    ap.add_argument("--headed", action="store_true")
    args = ap.parse_args()

    from playwright.sync_api import sync_playwright
    all_daily, all_monthly = [], []
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=args.chrome,
                              headless=not args.headed,
                              args=["--no-sandbox"])
        pg = b.new_page()
        pg.goto(WARM_URL, wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(8000)
        for market in MARKETS:
            for period, sink in ((None, all_daily), ("1Y", all_monthly)):
                path = (f"/api/set/market/{market}/investor-type-chart"
                        + (f"?period={period}" if period else ""))
                res = pg.evaluate(FETCH_JS, ORIGIN + path)
                if res["s"] != 200:
                    print(f"[set-flow] {market} period={period} "
                          f"http {res['s']} — skipped", flush=True)
                    continue
                try:
                    payload = json.loads(res["t"])
                except ValueError:
                    print(f"[set-flow] {market} period={period} "
                          "non-JSON — skipped", flush=True)
                    continue
                sink.extend(_rows_from_chart(payload, market))
                print(f"[set-flow] {market} period={period or 'daily'}: "
                      f"{len(payload)} points", flush=True)
                time.sleep(1)
        b.close()

    if all_daily:
        n = upsert(DAILY_CSV, all_daily)
        print(f"daily -> {DAILY_CSV} ({n} keys total)")
    if all_monthly:
        n = upsert(MONTHLY_CSV, all_monthly)
        print(f"monthly -> {MONTHLY_CSV} ({n} keys total)")


if __name__ == "__main__":
    main()
