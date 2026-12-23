#!/usr/bin/env python3
"""Harvest SET sector/industry classification for every symbol in
data/set_constituents_pit.csv -> data/set_pit_sectors.csv.

Uses the same warmed-page /api/set fetch machinery as fetch_set_bulk.py
but only the stock/{t}/overview endpoint (one call per ticker instead
of ~15). Classification is a CURRENT snapshot — SET rarely reclassifies
and no PIT classification archive exists; delisted/renamed tickers that
the API no longer knows come back without sector fields and are marked
UNKNOWN. Consumers must disclose this (see research/set_sector_rotation.py).

stock_overview.json field semantics (verified 2026-12-14):
    sector / sectorName  -> code / Thai name of the FINE level (~16 SET
                             industry-group codes: ICT, ENERG, BANK, ...)
    industry / industryName -> code / Thai name of the COARSE level
                             (~7 super-sector codes: TECH, FINCIAL, ...)
    status               -> 'Listed' etc.

Output CSV columns:
    symbol,sector,industry,sector_th,industry_th,name,status

Run on tony-dell (Incapsula needs a real page session):
  cd ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality
  xvfb-run -a .venv/bin/python live/fetch_set_sectors.py [--refresh]
"""
import csv
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_set_bulk as fb          # noqa: E402

ROOT = fb.ROOT
PIT = os.path.join(ROOT, "data", "set_constituents_pit.csv")
OUT = os.path.join(ROOT, "data", "set_pit_sectors.csv")
ORIGIN = fb.ORIGIN


def pit_symbols():
    syms = set()
    with open(PIT) as f:
        for r in csv.DictReader(f):
            syms.add(r["symbol"].strip().upper())
    return sorted(syms)


def load_done():
    done = {}
    if os.path.exists(OUT):
        with open(OUT) as f:
            for r in csv.DictReader(f):
                done[r["symbol"]] = r
    return done


def main():
    refresh = "--refresh" in sys.argv
    syms = pit_symbols()
    done = {} if refresh else load_done()
    todo = [s for s in syms if s not in done]
    print(f"{len(syms)} PIT symbols, {len(done)} already harvested, "
          f"{len(todo)} to fetch", flush=True)
    rows = dict(done)
    new = []
    with fb.sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome",
                              headless=False, args=["--no-sandbox"])
        ctx = b.new_context(locale="th-TH")
        pg = ctx.new_page()
        fb.warm_set_page(pg)
        for i, t in enumerate(todo):
            path = "/api/set/stock/{}/overview?lang=en".format(t.lower())
            try:
                s, ct, body = fb.api_fetch(pg, path)
                d = json.loads(body) if s == 200 else {}
                if not isinstance(d, dict):
                    d = {}
            except Exception as e:
                print(f"[{i+1}/{len(todo)}] {t}: {type(e).__name__} "
                      f"{str(e)[:80]}", flush=True)
                d = {}
            rows[t] = {
                "symbol": t,
                "sector": d.get("sector") or "UNKNOWN",
                "industry": d.get("industry") or "UNKNOWN",
                "sector_th": d.get("sectorName") or "",
                "industry_th": d.get("industryName") or "",
                "name": (d.get("name") or "")[:80],
                "status": d.get("status") or "",
            }
            if rows[t]["sector"] == "UNKNOWN":
                print(f"[{i+1}/{len(todo)}] {t}: no classification",
                      flush=True)
            time.sleep(0.3)
        b.close()
    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=[
            "symbol", "sector", "industry", "sector_th",
            "industry_th", "name", "status"])
        w.writeheader()
        for t in sorted(rows):
            w.writerow(rows[t])
    n_ok = sum(1 for r in rows.values() if r["sector"] != "UNKNOWN")
    print(f"wrote {OUT}: {len(rows)} rows, {n_ok} classified", flush=True)


if __name__ == "__main__":
    main()
