"""Fetch SET50 futures (S50*) daily OHLC from TFEX public API (OPS-2748).

Endpoint (found by inspecting the Nuxt SPA):
  GET https://www.tfex.co.th/api/set/tfex/series/{SYMBOL}/historical-trading
      ?fromDate=DD/MM/YYYY&toDate=DD/MM/YYYY
Requires: session cookies from the historical-data page + x-client-uuid.
Retention appears limited to ~recent contracts (Dec 2024+ as of
2026-12-19) — enough for a recent-regime verification, not 20y.

Outputs:
  data/tfex/s50_{SYMBOL}.json   raw per-contract responses
  data/tfex/s50_front_month.csv continuous front-month (max-volume roll)

Run:
    experiments/gold-thb-usd-causality/.venv/bin/python \
        experiments/chirp-market-pilot/fetch_tfex_s50.py
"""
import json
import time
import urllib.request
import urllib.error
import http.cookiejar
import uuid
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data" / "tfex"
OUT.mkdir(parents=True, exist_ok=True)

BASE = "https://www.tfex.co.th"
PAGE = ("/en/market-data/historical-data/"
        "trading-statistics-by-series")
HDRS = {"User-Agent":
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "Chrome/120 Safari/537.36"}


def session():
    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    op.open(urllib.request.Request(BASE + PAGE, headers=HDRS), timeout=30)
    h = dict(HDRS)
    h.update({"Accept": "application/json", "Referer": BASE + PAGE,
              "x-client-uuid": str(uuid.uuid4())})
    return op, h


def get_json(op, h, path, retries=3):
    for i in range(retries):
        try:
            r = op.open(urllib.request.Request(BASE + path, headers=h),
                        timeout=30)
            return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code == 429 and i < retries - 1:
                time.sleep(5 * (i + 1))
                continue
            raise
        except Exception:
            if i < retries - 1:
                time.sleep(2)
                continue
            raise


def ddmmyyyy(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def list_contracts(op, h):
    """All S50 symbols from series-search (includes inactive)."""
    d = get_json(op, h, "/api/set/tfex/series-search/series")
    arr = d.get("series", d if isinstance(d, list) else [])
    out = {}
    for s in arr:
        if s.get("instrumentId") == "SET50_FC":
            out[s["symbol"]] = {
                "last_trading": s.get("lastTradingDate", "")[:10],
                "first_trading": s.get("firstTradingDate", "")[:10]}
    # series/list adds currently-active ones possibly missed
    try:
        d2 = get_json(op, h, "/api/set/tfex/series/list")
        for s in d2.get("series", []):
            if s.get("instrumentId") == "SET50_FC":
                out.setdefault(s["symbol"], {
                    "last_trading": s.get("lastTradingDate", "")[:10],
                    "first_trading": s.get("firstTradingDate", "")[:10]})
    except Exception:
        pass
    return out


def fetch_contract(op, h, sym):
    cache = OUT / f"s50_{sym}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    # wide window; API returns only the contract's own trading window
    frm = date(2006, 1, 1)
    to = date.today() + timedelta(days=30)
    d = get_json(op, h,
                 f"/api/set/tfex/series/{sym}/historical-trading"
                 f"?fromDate={ddmmyyyy(frm)}&toDate={ddmmyyyy(to)}")
    cache.write_text(json.dumps(d))
    time.sleep(0.4)  # be polite
    return d


def build_front_month(contracts):
    """contracts: {sym: response}. Front month = highest totalVolume
    among contracts trading that day (standard roll proxy)."""
    rows = []
    for sym, d in contracts.items():
        for r in d.get("data", []):
            rows.append({
                "date": r["date"][:10], "symbol": sym,
                "open": r.get("open"), "high": r.get("high"),
                "low": r.get("low"), "close": r.get("close"),
                "settlement": r.get("settlementPrice"),
                "volume": r.get("totalVolume") or 0})
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"])
    # front month per date: max volume
    idx = df.groupby("date")["volume"].idxmax()
    front = df.loc[idx].sort_values("date").reset_index(drop=True)
    return front


def main():
    op, h = session()
    contracts_meta = list_contracts(op, h)
    print(f"{len(contracts_meta)} S50 contracts listed")
    contracts = {}
    for sym in sorted(contracts_meta):
        try:
            d = fetch_contract(op, h, sym)
            n = len(d.get("data", []))
            contracts[sym] = d
            print(f"  {sym}: {n} rows")
        except Exception as e:
            print(f"  {sym}: ERR {e}")
    front = build_front_month(contracts)
    if len(front):
        front.to_csv(OUT / "s50_front_month.csv", index=False)
        print("front-month rows:", len(front),
              front["date"].min().date(), "->", front["date"].max().date())
    (OUT / "contracts_meta.json").write_text(
        json.dumps(contracts_meta, indent=2))


if __name__ == "__main__":
    main()
