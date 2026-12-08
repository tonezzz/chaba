#!/usr/bin/env python3
"""CFTC Commitments-of-Traders collector — Disaggregated Futures-Only.

Source: CFTC publicreporting.cftc.gov Socrata API (dataset 72hh-3qpy),
no key required. Fetches weekly GOLD + SILVER rows (contract_market_name
exact match excludes MICRO variants), appends new report_dates to
data/cot_{gc,si}.csv (dedupe on date), then refreshes the market_cot
postgres table via psql COPY — same docker-psql pattern as load_bars.py.

market_cot(symbol, report_date, oi, mm_long, mm_short, swap_long,
           swap_short, prod_long, prod_short, nonrept_long, nonrept_short)

Non-fatal by design: CSVs land even if the DB write fails; the job
wraps with || true. Run: python3 collect_cot.py
"""
import csv
import io
import json
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parent
DATA = ROOT / "data"
API = "https://publicreporting.cftc.gov/resource/72hh-3qpy.json"
CONTAINER = "chaba-postgres-16"
PGUSER = "chaba"
PGDB = "chaba"

# contract_market_name -> (our symbol, csv file)
MARKETS = {"GOLD": ("GC=F", "cot_gc.csv"),
           "SILVER": ("SI=F", "cot_si.csv")}

SELECT = ("report_date_as_yyyy_mm_dd,contract_market_name,"
          "open_interest_all,prod_merc_positions_long,"
          "prod_merc_positions_short,swap_positions_long_all,"
          "swap__positions_short_all,m_money_positions_long_all,"
          "m_money_positions_short_all,nonrept_positions_long_all,"
          "nonrept_positions_short_all")

COLS = ["symbol", "report_date", "oi", "mm_long", "mm_short",
        "swap_long", "swap_short", "prod_long", "prod_short",
        "nonrept_long", "nonrept_short"]

UA = {"User-Agent": "Mozilla/5.0 chaba-lab"}


def _i(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return ""


def fetch_market(name):
    """All weekly rows for one contract_market_name, oldest first."""
    qs = urllib.parse.urlencode({
        "$select": SELECT,
        "$where": f"contract_market_name='{name}'",
        "$order": "report_date_as_yyyy_mm_dd",
        "$limit": "50000"})
    req = urllib.request.Request(f"{API}?{qs}", headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def append_csv(path, rows):
    """Append rows whose report_date isn't already in the file.
    Returns count of new rows written."""
    existing = set()
    if path.exists():
        with path.open() as f:
            for r in csv.DictReader(f):
                existing.add(r["report_date"])
    new = [r for r in rows if r["report_date"] not in existing]
    if not new:
        return 0
    write_header = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, lineterminator="\n")
        if write_header:
            w.writeheader()
        for r in new:
            w.writerow(r)
    return len(new)


def db_load(all_rows):
    """Full refresh of market_cot for our symbols inside one txn:
    delete-then-insert is correct here because we always refetch the
    complete history (~600 rows/market) and COT restates occasionally."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(COLS)
    for r in all_rows:
        w.writerow([r[c] for c in COLS])
    syms = ",".join(f"'{s}'" for s, _ in MARKETS.values())
    script = (
        "CREATE TABLE IF NOT EXISTS market_cot (\n"
        "  symbol text NOT NULL,\n"
        "  report_date date NOT NULL,\n"
        "  oi bigint, mm_long bigint, mm_short bigint,\n"
        "  swap_long bigint, swap_short bigint,\n"
        "  prod_long bigint, prod_short bigint,\n"
        "  nonrept_long bigint, nonrept_short bigint,\n"
        "  PRIMARY KEY (symbol, report_date));\n"
        "BEGIN;\n"
        f"DELETE FROM market_cot WHERE symbol IN ({syms});\n"
        "\\copy market_cot FROM STDIN WITH CSV HEADER\n"
        + buf.getvalue().rstrip("\n") + "\n\\.\nCOMMIT;\n")
    p = subprocess.run(
        ["podman", "exec", "-i", CONTAINER, "psql", "-U", PGUSER,
         "-d", PGDB, "-v", "ON_ERROR_STOP=1", "-q"],
        input=script.encode(), capture_output=True, timeout=120)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.decode()[:400])
    return len(all_rows)


def main():
    all_rows, total_new = [], 0
    for name, (sym, fname) in MARKETS.items():
        raw = fetch_market(name)
        rows = []
        for r in raw:
            d = (r.get("report_date_as_yyyy_mm_dd") or "")[:10]
            if not d:
                continue
            rows.append({
                "symbol": sym, "report_date": d,
                "oi": _i(r.get("open_interest_all")),
                "mm_long": _i(r.get("m_money_positions_long_all")),
                "mm_short": _i(r.get("m_money_positions_short_all")),
                "swap_long": _i(r.get("swap_positions_long_all")),
                "swap_short": _i(r.get("swap__positions_short_all")),
                "prod_long": _i(r.get("prod_merc_positions_long")),
                "prod_short": _i(r.get("prod_merc_positions_short")),
                "nonrept_long": _i(r.get("nonrept_positions_long_all")),
                "nonrept_short": _i(r.get("nonrept_positions_short_all"))})
        n = append_csv(DATA / fname, rows)
        total_new += n
        all_rows.extend(rows)
        mm = rows[-1] if rows else {}
        print(f"{name}: fetched={len(rows)} new={n} "
              f"latest={mm.get('report_date','-')} "
              f"mm_net={(mm.get('mm_long') or 0)-(mm.get('mm_short') or 0) if mm else '-'}")

    try:
        n = db_load(all_rows)
        print(f"market_cot: upserted {n} rows "
              f"({len(MARKETS)} symbols)")
    except Exception as e:
        print(f"market_cot: DB load failed (non-fatal): {e}",
              file=sys.stderr)
    print(f"done: {total_new} new CSV rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
