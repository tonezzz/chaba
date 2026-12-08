#!/usr/bin/env python3
"""SPDR GLD daily flows collector — fund tonnage/holdings history.

Source: SPDR's own historical-archive XLSX
(https://api.spdrgoldshares.com/api/v1/historical-archive?product=gld)
— daily rows back to Nov-2004: closing price, ounces/share, NAV,
premium/discount, share volume, total ounces/tonnes in the trust.

Appends new dates to data/gld_flows.csv (dedupe on date).
Non-fatal by design; runs inside the daily gold-thb-usd-lab job.

Columns: date,close,tonnes,ounces,share_volume,premium_discount
Run: .venv/bin/python collect_gld.py
"""
import csv
import io
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent
DATA = ROOT / "data"
URL = ("https://api.spdrgoldshares.com/api/v1/"
       "historical-archive?product=gld&exchange=NYSE&lang=en")
SHEET = "US GLD Historical Archive"
COLS = ["date", "close", "tonnes", "ounces", "share_volume",
        "premium_discount"]


def _num(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return ""


def _date(v):
    """'18-Nov-2004' -> '2004-11-18'; datetime passthrough."""
    if hasattr(v, "strftime"):
        return v.strftime("%Y-%m-%d")
    try:
        return datetime.strptime(str(v).strip(), "%d-%b-%Y").strftime(
            "%Y-%m-%d")
    except ValueError:
        return ""


def fetch_rows():
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
    data = urllib.request.urlopen(req, timeout=90).read()
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
    ws = wb[SHEET]
    rows = []
    for row in ws.iter_rows(values_only=True):
        if not row or row[0] in (None, "Date"):
            continue
        d = _date(row[0])
        if not d:
            continue  # 'US Holiday' rows etc.
        tonnes = _num(row[9]) if len(row) > 9 else ""
        ounces = _num(row[8]) if len(row) > 8 else ""
        # tonnes can lag ounces; prefer tonnes, fall back to ounces/32.15
        if tonnes == "" and ounces != "":
            tonnes = round(ounces / 32.1507466, 2)
        rows.append({
            "date": d,
            "close": _num(row[1]),
            "tonnes": tonnes,
            "ounces": ounces,
            "share_volume": _num(row[7]),
            "premium_discount": _num(row[6])})
    wb.close()
    return rows


def append_csv(path, rows):
    existing = set()
    if path.exists():
        with path.open() as f:
            for r in csv.DictReader(f):
                existing.add(r["date"])
    new = [r for r in rows if r["date"] not in existing]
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


def main():
    try:
        rows = fetch_rows()
    except Exception as e:
        print(f"collect_gld: fetch failed (non-fatal): {e}",
              file=sys.stderr)
        return 0
    n = append_csv(DATA / "gld_flows.csv", rows)
    last = rows[-1] if rows else {}
    print(f"gld_flows: fetched={len(rows)} new={n} "
          f"latest={last.get('date','-')} "
          f"tonnes={last.get('tonnes','-')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
