#!/usr/bin/env python3
"""Forward collector for set.or.th live market-statistics API
(card lab-data-expansion-probe, targets 2/3/7-bonus).

WHY: set.or.th serves NO historical daily breadth/turnover-value —
the /api/set/* JSON surface is snapshot/trailing-only (verified
2026-12-19 via playwright probe on tony-dell):
  - market/five-day          trailing 5 trading days (params ignored)
  - market/{m}/info          current session only (date param ignored)
  - index/{i}/performance    current session only
  - nvdr-trade/*             current session; stock-trading +
                             outstanding-share accept ?date=DD/MM/YYYY
                             but reject dates older than ~1 month
  - shortsales/statistics/list  fromDate/toDate (DD/MM/YYYY) accepted
                             but window must end <= today and span
                             <= ~6 months; per-day granularity via
                             fromDate==toDate
  - investor-type-chart      already collected daily by
                             experiments/fdi-sector-impact/research/
                             fetch_set_investor_type.py — NOT duplicated
                             here.
So daily granularity accrues FORWARD from first run; one-time
backfills possible within the API's windows (--backfill-short N days,
--backfill-nvdr uses the ~1-month ?date= window).

AUTH: none, but www.set.or.th is Incapsula-walled — every /api/* call
returns 403 to curl/urllib. Must run under playwright + warmed Chrome
origin (same pattern as fetch_set_investor_type.py). Host: tony-dell
gold-lab venv (has playwright+chrome), via xvfb-run.

Run:
  xvfb-run -a .venv/bin/python live/fetch_set_market_live.py
      [--chrome /usr/bin/google-chrome] [--backfill-short N]
      [--backfill-nvdr] [--dry-run]

Outputs (data/, gitignored; upsert by key, idempotent):
  set_index_levels_five_day.csv   date,symbol,last,percent_change
  set_market_stats_five_day.csv   date,statistic,market,value
  set_market_info_daily.csv       date,market,transaction,
                                  gainer/unchanged/loser volume+amount
  set_index_performance_daily.csv date,symbol,market_cap,ytd_turnover,
                                  pe,pbv,dividend_yield,eps,
                                  chg_1m/3m/6m/ytd_pct
  set_nvdr_overview_daily.csv     date,market,number_of_company,
                                  buy/sell/total volume+value,
                                  number_of_security_json
  set_nvdr_comparative_daily.csv  date,percent_* fields
  set_nvdr_method_daily.csv       date,market,label,total_trades,
                                  total_shares,value
  set_nvdr_sector_daily.csv       date,market,symbol,number_of_company,
                                  buy/sell/net/total volume+value,
                                  underlying_*,percent_*,query_*
  set_nvdr_stock_daily.csv        date,symbol,buy/sell/net/total
                                  volume+value,underlying_*,percent_*
  set_nvdr_outstanding.csv        date,symbol,nvdr_investment,
                                  paid_up_capital_shares,
                                  percent_of_paid_up_capital
  set_short_sales_daily.csv       trading_date,symbol,local/nvdr/total
                                  volume+value+percent,local/nvdr/
                                  total short_position+percent
"""
import argparse
import csv
import json
import os
import sys
import time
from datetime import date as _date, timedelta

ROOT = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(ROOT)
OUT = os.path.join(EXP, "data")
ORIGIN = "https://www.set.or.th"
WARM_URL = ORIGIN + "/th/market/statistics/market-summary"

INDEX_SYMBOLS = ["SET", "SET50", "SET100", "mai"]
NVDR_MARKETS = ["SET", "mai"]
SLEEP = 0.8

FETCH_JS = """async (path) => {
  const r = await fetch(path, {headers: {'Accept': 'application/json'}});
  return {s: r.status, t: await r.text()};
}"""


# ---------- helpers ----------

def d10(iso):
    """'2026-12-18T00:00:00+07:00' -> '2026-12-18'"""
    return str(iso)[:10]


def dmy(iso_date):
    """'2026-12-18' -> '18/12/2026' (set.or.th dayjs format)"""
    y, m, d = iso_date.split("-")
    return f"{d}/{m}/{y}"


def load_csv_keys(path, keycols):
    if not os.path.exists(path):
        return {}
    with open(path, newline="") as f:
        return {tuple(r[c] for c in keycols): r
                for r in csv.DictReader(f)}


def upsert(path, fieldnames, rows, keycols):
    """rows: list of dicts. Merge with existing by keycols, write sorted."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    existing = load_csv_keys(path, keycols)
    for r in rows:
        k = tuple(str(r[c]) for c in keycols)
        existing[k] = {c: r.get(c, "") for c in fieldnames}
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for k in sorted(existing):
            w.writerow(existing[k])
    return len(existing)


def api(pg, path):
    res = pg.evaluate(FETCH_JS, ORIGIN + path)
    if res["s"] != 200:
        print(f"  http {res['s']} {path[:90]}", flush=True)
        return None
    try:
        return json.loads(res["t"])
    except ValueError:
        print(f"  non-JSON {path[:90]}", flush=True)
        return None


# ---------- parsers ----------

def parse_five_day(payload):
    """-> (index_rows, stat_rows, trade_dates). index: date,symbol,
    last,pct; stats: date,statistic,market,value for the 6 market-level
    series. Records whose timestamp is NOT midnight-normalized are the
    API's live as-of quote (e.g. '2026-12-19T03:20:11+07:00' on a
    Saturday) — they duplicate the last close under a non-trading date
    and are excluded."""
    idx_rows, stat_rows, trade_dates = [], [], []
    STATS = ["totalVolume", "totalValue", "marketCap",
             "pe", "pbv", "dividendYield"]
    for rec in payload:
        iso = str(rec.get("date", ""))
        if "T00:00:00" not in iso:
            continue
        dt = d10(iso)
        trade_dates.append(dt)
        for it in rec.get("index", []):
            idx_rows.append({"date": dt, "symbol": it.get("symbol"),
                             "last": it.get("last"),
                             "percent_change": it.get("percentChange")})
        for st in STATS:
            for mv in rec.get(st, []):
                stat_rows.append({"date": dt, "statistic": st,
                                  "market": mv.get("market"),
                                  "value": mv.get("value")})
    return idx_rows, stat_rows, trade_dates


def parse_market_info(payload, market, trade_date):
    return {"date": trade_date, "market": market,
            "transaction": payload.get("transaction"),
            "gainer_volume": payload.get("gainerVolume"),
            "gainer_amount": payload.get("gainerAmount"),
            "unchanged_volume": payload.get("unchangedVolume"),
            "unchanged_amount": payload.get("unchangedAmount"),
            "loser_volume": payload.get("loserVolume"),
            "loser_amount": payload.get("loserAmount"),
            "asof": payload.get("marketDateTime")}


def parse_index_perf(payload):
    return {"date": d10(payload.get("date")),
            "symbol": payload.get("symbol"),
            "market_cap": payload.get("marketCap"),
            "ytd_turnover_ratio": payload.get("ytdTurnoverRatio"),
            "pe": payload.get("pe"), "pbv": payload.get("pbv"),
            "dividend_yield": payload.get("dividendYield"),
            "eps": payload.get("eps"),
            "chg_1m_pct": payload.get("oneMonthPercentChange"),
            "chg_3m_pct": payload.get("threeMonthPercentChange"),
            "chg_6m_pct": payload.get("sixMonthPercentChange"),
            "chg_ytd_pct": payload.get("ytdPercentChange")}


def parse_nvdr_overview(payload):
    rows = []
    for rec in payload:
        rows.append({
            "date": d10(rec.get("date")), "market": rec.get("market"),
            "number_of_company": rec.get("numberOfCompany"),
            "buy_volume": rec.get("buyVolume"),
            "buy_value": rec.get("buyValue"),
            "sell_volume": rec.get("sellVolume"),
            "sell_value": rec.get("sellValue"),
            "total_volume": rec.get("totalVolume"),
            "total_value": rec.get("totalValue"),
            "number_of_security_json": json.dumps(
                rec.get("numberOfSecurity"), ensure_ascii=False)})
    return rows


def parse_nvdr_comparative(payload):
    rec = payload[0] if isinstance(payload, list) and payload else payload
    if not isinstance(rec, dict):
        return []
    return [{"date": d10(rec.get("date")),
             "percent_underlying_volume":
                 rec.get("percentUnderlyingVolume"),
             "percent_underlying_value":
                 rec.get("percentUnderlyingValue"),
             "percent_market_volume": rec.get("percentMarketVolume"),
             "percent_market_value": rec.get("percentMarketValue"),
             "percent_foreign_volume":
                 rec.get("percentForeignVolume"),
             "percent_foreign_value": rec.get("percentForeignValue")}]


def parse_nvdr_method(payload):
    rows = []
    for mkt in payload.get("marketTrading", []):
        for d in mkt.get("data", []):
            rows.append({"date": d10(payload.get("date")),
                         "market": mkt.get("market"),
                         "label": d.get("label"),
                         "total_trades": d.get("totalTrades"),
                         "total_shares": d.get("totalShares"),
                         "value": d.get("value")})
    return rows


def parse_nvdr_sector(payload, market):
    rows = []
    for rec in payload.get("nvdrSectorTradings", []):
        rows.append({
            "date": d10(rec.get("date")), "market": market,
            "symbol": rec.get("symbol"),
            "number_of_company": rec.get("numberOfCompany"),
            "buy_volume": rec.get("buyVolume"),
            "sell_volume": rec.get("sellVolume"),
            "net_volume": rec.get("netVolume"),
            "total_volume": rec.get("totalVolume"),
            "underlying_volume": rec.get("underlyingVolume"),
            "percent_volume": rec.get("percentVolume"),
            "buy_value": rec.get("buyValue"),
            "sell_value": rec.get("sellValue"),
            "net_value": rec.get("netValue"),
            "total_value": rec.get("totalValue"),
            "underlying_value": rec.get("underlyingValue"),
            "percent_value": rec.get("percentValue"),
            "query_industry": rec.get("queryIndustry"),
            "query_sector": rec.get("querySector")})
    return rows


def parse_nvdr_stock(payload):
    rows = []
    for rec in payload.get("nvdrTradings", []):
        rows.append({"date": d10(rec.get("date")),
                     "symbol": rec.get("symbol"),
                     "buy_volume": rec.get("buyVolume"),
                     "sell_volume": rec.get("sellVolume"),
                     "net_volume": rec.get("netVolume"),
                     "total_volume": rec.get("totalVolume"),
                     "underlying_volume": rec.get("underlyingVolume"),
                     "percent_volume": rec.get("percentVolume"),
                     "buy_value": rec.get("buyValue"),
                     "sell_value": rec.get("sellValue"),
                     "net_value": rec.get("netValue"),
                     "total_value": rec.get("totalValue"),
                     "underlying_value": rec.get("underlyingValue"),
                     "percent_value": rec.get("percentValue")})
    return rows


def parse_nvdr_outstanding(payload):
    rows = []
    for rec in payload.get("outstandings", []):
        rows.append({"date": d10(payload.get("date")),
                     "symbol": rec.get("symbol"),
                     "nvdr_investment": rec.get("nvdrInvestment"),
                     "paid_up_capital_shares":
                         rec.get("paidUpCapitalShares"),
                     "percent_of_paid_up_capital":
                         rec.get("percentOfPaidUpCapital")})
    return rows


def parse_short_sales(payload):
    """payload covers tradingBeginDate..tradingEndDate; for daily calls
    begin==end. Per-symbol aggregates; no per-day breakdown inside."""
    tdate = d10(payload.get("tradingEndDate")
                or payload.get("tradingBeginDate"))
    rows = []
    for rec in payload.get("shortSales", []):
        rows.append({
            "trading_date": tdate, "symbol": rec.get("symbol"),
            "local_volume": rec.get("localVolume"),
            "nvdr_volume": rec.get("nvdrVolume"),
            "total_volume": rec.get("totalVolume"),
            "percent_volume": rec.get("percentVolume"),
            "local_value": rec.get("localValue"),
            "nvdr_value": rec.get("nvdrValue"),
            "total_value": rec.get("totalValue"),
            "percent_value": rec.get("percentValue"),
            "local_short_position": rec.get("localShortPosition"),
            "nvdr_short_position": rec.get("nvdrShortPosition"),
            "total_short_position": rec.get("totalShortPosition"),
            "percent_short_position":
                rec.get("percentShortPosition")})
    return rows


# ---------- trading calendar for backfills ----------

def trading_dates():
    """Latest-first list of SET trading dates from data/set.csv."""
    p = os.path.join(OUT, "set.csv")
    if not os.path.exists(p):
        return []
    with open(p, newline="") as f:
        return [r["date"] for r in csv.DictReader(f)]


# ---------- main ----------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome", default="/usr/bin/google-chrome")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--backfill-short", type=int, default=0,
                    help="also fetch N most recent trading days of "
                         "per-symbol short sales (API window ~6mo)")
    ap.add_argument("--backfill-nvdr", action="store_true",
                    help="walk nvdr stock-trading + outstanding-share "
                         "back over ~30 calendar days (API ~1mo limit)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    from playwright.sync_api import sync_playwright

    idx_rows, stat_rows = [], []
    info_rows, perf_rows = [], []
    ov_rows, comp_rows, meth_rows, sec_rows = [], [], [], []
    stk_rows, out_rows, ss_rows = [], [], []

    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=args.chrome,
                              headless=not args.headed,
                              args=["--no-sandbox"])
        pg = b.new_page()
        pg.goto(WARM_URL, wait_until="domcontentloaded",
                timeout=60000)
        pg.wait_for_timeout(8000)

        # 1. five-day -> latest trading date anchor
        payload = api(pg, "/api/set/market/five-day")
        if not payload:
            print("five-day failed — aborting", file=sys.stderr)
            b.close()
            sys.exit(2)
        irows, srows, tdates = parse_five_day(payload)
        idx_rows += irows
        stat_rows += srows
        latest = max(tdates) if tdates else None
        if not latest:
            print("five-day: no trading-day records — aborting",
                  file=sys.stderr)
            b.close()
            sys.exit(2)
        print(f"five-day: {len(payload)} records, latest trading "
              f"date {latest}", flush=True)
        time.sleep(SLEEP)

        # 2. market info (SET + mai) — snapshot describes `latest`
        for mkt in ["SET", "mai"]:
            info = api(pg, f"/api/set/market/{mkt}/info")
            if info:
                info_rows.append(
                    parse_market_info(info, mkt, latest))
            time.sleep(SLEEP)

        # 3. index performance
        for sym in INDEX_SYMBOLS:
            perf = api(pg, f"/api/set/index/{sym}/performance")
            if perf:
                perf_rows.append(parse_index_perf(perf))
            time.sleep(SLEEP)

        # 4. NVDR overview / comparative / method
        ov = api(pg, "/api/set/nvdr-trade/overview")
        if ov:
            ov_rows += parse_nvdr_overview(ov)
        time.sleep(SLEEP)
        comp = api(pg, "/api/set/nvdr-trade/comparative-data")
        if comp:
            comp_rows += parse_nvdr_comparative(comp)
        time.sleep(SLEEP)
        meth = api(pg, "/api/set/nvdr-trade/trading-by-method")
        if meth:
            meth_rows += parse_nvdr_method(meth)
        time.sleep(SLEEP)

        # 5. NVDR sector (current snapshot only — endpoint has no
        #    date param) + stock trading + outstanding for `latest`,
        #    plus optional backfill windows
        for mkt in NVDR_MARKETS:
            sec = api(pg, "/api/set/nvdr-trade/trading-by-sector"
                      f"?market={mkt}")
            if sec:
                sec_rows += parse_nvdr_sector(sec, mkt)
            time.sleep(SLEEP)
        nvdr_dates = [latest]
        if args.backfill_nvdr:
            # walk back calendar days, keep weekdays, cap ~30 days
            d = _date.fromisoformat(latest)
            added = 0
            while added < 30:
                d -= timedelta(days=1)
                if d.weekday() < 5:
                    nvdr_dates.append(d.isoformat())
                    added += 1
        for dt in nvdr_dates:
            dd = dmy(dt)
            stk = api(pg, "/api/set/nvdr-trade/stock-trading"
                      f"?sortBy=symbol&date={dd}&sectors=&symbols=")
            if stk:
                stk_rows += parse_nvdr_stock(stk)
                print(f"  nvdr stock-trading {dt}: "
                      f"{len(stk.get('nvdrTradings', []))} syms",
                      flush=True)
            time.sleep(SLEEP)
            out = api(pg, "/api/set/nvdr-trade/outstanding-share"
                      f"?date={dd}&symbols=&sectors=&type=")
            if out:
                out_rows += parse_nvdr_outstanding(out)
            time.sleep(SLEEP)

        # 6. short sales — daily latest + optional backfill
        ss_dates = [None]  # None = API default (latest trading day)
        if args.backfill_short:
            tds = [d for d in trading_dates()
                   if d <= latest]
            ss_dates = tds[-args.backfill_short:] or [latest]
            print(f"short-sales backfill: {len(ss_dates)} days",
                  flush=True)
        for dt in ss_dates:
            q = (f"?fromDate={dmy(dt)}&toDate={dmy(dt)}"
                 if dt else "")
            ss = api(pg, "/api/set/shortsales/statistics/list" + q)
            if ss:
                rows = parse_short_sales(ss)
                ss_rows += rows
                print(f"  shortsales {rows[0]['trading_date'] if rows else '?'}: "
                      f"{len(rows)} syms", flush=True)
            time.sleep(SLEEP)
        b.close()

    if args.dry_run:
        print("dry-run: rows collected "
              f"idx={len(idx_rows)} stats={len(stat_rows)} "
              f"info={len(info_rows)} perf={len(perf_rows)} "
              f"nvdr_ov={len(ov_rows)} comp={len(comp_rows)} "
              f"meth={len(meth_rows)} sec={len(sec_rows)} "
              f"stk={len(stk_rows)} out={len(out_rows)} "
              f"ss={len(ss_rows)}")
        return

    specs = [
        ("set_index_levels_five_day.csv",
         ["date", "symbol", "last", "percent_change"],
         idx_rows, ["date", "symbol"]),
        ("set_market_stats_five_day.csv",
         ["date", "statistic", "market", "value"],
         stat_rows, ["date", "statistic", "market"]),
        ("set_market_info_daily.csv",
         ["date", "market", "transaction", "gainer_volume",
          "gainer_amount", "unchanged_volume", "unchanged_amount",
          "loser_volume", "loser_amount", "asof"],
         info_rows, ["date", "market"]),
        ("set_index_performance_daily.csv",
         ["date", "symbol", "market_cap", "ytd_turnover_ratio",
          "pe", "pbv", "dividend_yield", "eps", "chg_1m_pct",
          "chg_3m_pct", "chg_6m_pct", "chg_ytd_pct"],
         perf_rows, ["date", "symbol"]),
        ("set_nvdr_overview_daily.csv",
         ["date", "market", "number_of_company", "buy_volume",
          "buy_value", "sell_volume", "sell_value", "total_volume",
          "total_value", "number_of_security_json"],
         ov_rows, ["date", "market"]),
        ("set_nvdr_comparative_daily.csv",
         ["date", "percent_underlying_volume",
          "percent_underlying_value", "percent_market_volume",
          "percent_market_value", "percent_foreign_volume",
          "percent_foreign_value"],
         comp_rows, ["date"]),
        ("set_nvdr_method_daily.csv",
         ["date", "market", "label", "total_trades",
          "total_shares", "value"],
         meth_rows, ["date", "market", "label"]),
        ("set_nvdr_sector_daily.csv",
         ["date", "market", "symbol", "number_of_company",
          "buy_volume", "sell_volume", "net_volume", "total_volume",
          "underlying_volume", "percent_volume", "buy_value",
          "sell_value", "net_value", "total_value",
          "underlying_value", "percent_value", "query_industry",
          "query_sector"],
         sec_rows, ["date", "market", "symbol"]),
        ("set_nvdr_stock_daily.csv",
         ["date", "symbol", "buy_volume", "sell_volume", "net_volume",
          "total_volume", "underlying_volume", "percent_volume",
          "buy_value", "sell_value", "net_value", "total_value",
          "underlying_value", "percent_value"],
         stk_rows, ["date", "symbol"]),
        ("set_nvdr_outstanding.csv",
         ["date", "symbol", "nvdr_investment",
          "paid_up_capital_shares", "percent_of_paid_up_capital"],
         out_rows, ["date", "symbol"]),
        ("set_short_sales_daily.csv",
         ["trading_date", "symbol", "local_volume", "nvdr_volume",
          "total_volume", "percent_volume", "local_value",
          "nvdr_value", "total_value", "percent_value",
          "local_short_position", "nvdr_short_position",
          "total_short_position", "percent_short_position"],
         ss_rows, ["trading_date", "symbol"]),
    ]
    for fname, fields, rows, keys in specs:
        if not rows:
            continue
        n = upsert(os.path.join(OUT, fname), fields, rows, keys)
        print(f"{fname}: +{len(rows)} fetched, {n} total keys")


if __name__ == "__main__":
    main()
