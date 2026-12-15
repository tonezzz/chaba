#!/usr/bin/env python3
"""Phase 2 pilot — per-bank quarterly series from SET FIN filings.

Card bank-report-exploitation-pilot-credit-by-133cb4.

For each BBL/KBANK FIN zip under data/set50_factsheets/filings/<T>/:
  - unzip FINANCIAL_STATEMENTS.(XLSX|XLS)
  - per sheet: reuse parse_set_filings_xlsx column/period heuristics
    (pick_col = consolidated current-period THB column; parse_period_title)
  - pull labeled rows (Thai TISI labels) for BS + quarterly IS sheets
  - emit one row per filing: ticker, zip, filed, endDate, quarter,
    bs_*/is_* fields, derived nim_proxy / credit_cost / loan_growth_yoy.

Not scrapable via this path (recorded in verdict, not extracted):
  NPL ratio / NPL formation / coverage / segment loan growth / guidance
  — they live in NOTES.DOC (binary Word) or analyst-meeting PDFs,
  neither present as structured data in the FIN zip for KBANK and only
  as .DOC for older BBL filings.

Usage:
  .venv/bin/python live/bank_fs_panel.py --data data --out /tmp/bankpanel.csv
"""
import argparse
import io
import json
import sys
import zipfile
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import parse_set_filings_xlsx as px  # noqa: E402

BS_LABELS = {
    "loans": "เงินให้สินเชื่อ",
    "deposits": "เงินรับฝาก",
    "total_assets": "รวมสินทรัพย์",
}
# (include substring, exclude substring|None) — first row match wins;
# ordering top-down matters (gross rows precede net rows in TISI IS).
IS_LABELS = {
    "interest_income": ("รายได้ดอกเบี้ย", "สุทธิ"),
    "interest_expense": ("ค่าใช้จ่ายดอกเบี้ย", None),
    "net_interest_income": ("รายได้ดอกเบี้ยสุทธิ", None),
    "fee_income_net": ("รายได้ค่าธรรมเนียมและบริการสุทธิ", None),
    "ecl": ("ผลขาดทุนด้านเครดิต", None),
    "profit_before_tax": ("กำไรจากการดำเนินงานก่อนภาษี", None),
    "net_profit": ("กำไรสุทธิ", "จาก"),
    "total_revenue": ("รวมรายได้จากการดำเนินงาน", "สุทธิ"),
}


def sheet_kind(title):
    t = title.lower()
    if "ฐานะ" in title or "balance" in t:
        return "bs"
    if "กำไร" in title or "profit" in t or "income" in t:
        return "is"
    return None


def read_fs(blob, ext):
    """-> list of (sheet_title, rows) with rows = list of cell-lists."""
    if ext == "xlsx":
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(blob), read_only=True,
                                    data_only=True)
        out = []
        for ws in wb.worksheets:
            out.append((ws.title, [list(r) for r in
                                   ws.iter_rows(values_only=True)]))
        wb.close()
        return out
    import xlrd
    wb = xlrd.open_workbook(file_contents=blob)
    return [(s.name, [[s.cell_value(r, c) for c in range(s.ncols)]
                      for r in range(s.nrows)]) for s in wb.sheets()]


def quarter_from_end(end):
    if not end:
        return None
    y, m, _ = end.split("-")
    return f"{y}Q{(int(m) - 1) // 3 + 1}"


def extract(blob, ext):
    """-> (fields dict, meta dict, miss set)."""
    fields, meta = {}, {"sheets": []}
    misses = set()
    bs_end = None
    is_quarter_rows = {}   # quarter -> {field: val}
    is_3m_fallback = []    # (title, rows, col, scale) for '3 เดือน' sheets
                           # whose header date is a datetime cell
    for title, rows in read_fs(blob, ext):
        kind = sheet_kind(title)
        meta["sheets"].append(title)
        if not kind or not rows:
            continue
        period, end = px.parse_period_title(rows[:10])
        col, mult = px.pick_col(rows, max(len(r) for r in rows))
        um = px.units_mult(rows)
        scale = (mult or um or 1)
        if kind == "bs":
            if bs_end is None and end:
                bs_end = end
            for field, needle in BS_LABELS.items():
                i, cells = px.find_metric(rows, lambda l, n=needle: n in l)
                if i is None:
                    misses.add(f"bs:{field}")
                    continue
                v = px.value_at(cells, col)
                if v is not None:
                    fields[f"bs_{field}"] = v * scale
                else:
                    misses.add(f"bs:{field}")
        else:
            # single-quarter IS sheets for the quarterly panel. Some
            # filers write the end date as a datetime CELL (not Thai
            # text) so parse_period_title returns None — the '3 เดือน'
            # sheet title is itself the single-quarter marker; resolve
            # its quarter from the BS end date after the loop.
            is_3m = ("3 เดือน" in title) or ("สามเดือน" in title)
            q = None
            if period and period.startswith("Q") and \
                    not period.startswith("Q9"):
                m2 = __import__("re").match(r"Q(\d)(\d{4})", period)
                if m2:
                    q = f"{int(m2.group(2)) - 543}-Q{m2.group(1)}"
            if q is None and is_3m:
                is_3m_fallback.append((title, rows, col, scale))
                continue
            if q is None:
                meta.setdefault("skipped_is_periods", []).append(period)
                continue
            bucket = is_quarter_rows.setdefault(q, {})
            for field, (inc, exc) in IS_LABELS.items():
                i, cells = px.find_metric(
                    rows, lambda l, n=inc, x=exc:
                    n in l and (x is None or x not in l))
                if i is None:
                    misses.add(f"is:{field}")
                    continue
                v = px.value_at(cells, col)
                if v is not None:
                    bucket[field] = v * scale
                else:
                    misses.add(f"is:{field}")
    # resolve '3 เดือน' fallback sheets against the BS end date
    if bs_end:
        want = quarter_from_end(bs_end)
        for title, rows, col, scale in is_3m_fallback:
            bucket = is_quarter_rows.setdefault(want, {})
            for field, (inc, exc) in IS_LABELS.items():
                i, cells = px.find_metric(
                    rows, lambda l, n=inc, x=exc:
                    n in l and (x is None or x not in l))
                if i is None:
                    misses.add(f"is:{field}")
                    continue
                v = px.value_at(cells, col)
                if v is not None:
                    bucket[field] = v * scale
                else:
                    misses.add(f"is:{field}")
    # choose IS quarter matching BS end-date quarter if possible
    if bs_end:
        want = quarter_from_end(bs_end)
        if want in is_quarter_rows:
            for k, v in is_quarter_rows[want].items():
                fields[f"is_{k}"] = v
        elif is_quarter_rows:
            # fallback: latest quarter present
            q = sorted(is_quarter_rows)[-1]
            for k, v in is_quarter_rows[q].items():
                fields[f"is_{k}"] = v
            meta["is_fallback_quarter"] = q
    meta["bs_end"] = bs_end
    return fields, meta, misses


def filing_date(zname):
    m = __import__("re").search(
        r"(\d{2})(\d{2})(20\d\d)(\d{6})\d*T?\.zip$", zname)
    if m:
        d, mo, y, _ = m.groups()
        return f"{y}-{mo}-{d}"
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data",
                    default=str(Path(__file__).resolve().parent.parent
                                / "data"))
    ap.add_argument("--filings", default="set50_factsheets/filings")
    ap.add_argument("--banks", default="BBL,KBANK")
    ap.add_argument("--out", default="/tmp/bank_fs_panel.csv")
    a = ap.parse_args()
    fdir = Path(a.data) / a.filings
    rows, miss_count = [], {}
    for bank in a.banks.split(","):
        for zp in sorted((fdir / bank).glob("*.zip")):
            rec = {"ticker": bank, "zip": zp.name,
                   "filed": filing_date(zp.name)}
            try:
                with zipfile.ZipFile(zp) as z:
                    names = [n for n in z.namelist()
                             if "FINANCIAL_STATEMENTS" in n.upper()]
                    if not names:
                        rec["error"] = "no_fs_file"
                        rows.append(rec)
                        continue
                    blob = z.read(names[0])
                    ext = "xlsx" if names[0].upper().endswith("XLSX") \
                        else "xls"
            except Exception as e:
                rec["error"] = f"zip_err:{e}"
                rows.append(rec)
                continue
            try:
                fields, meta, misses = extract(blob, ext)
            except Exception as e:
                rec["error"] = f"parse_err:{e}"
                rows.append(rec)
                continue
            rec.update(fields)
            rec["endDate"] = meta.get("bs_end")
            rec["quarter"] = quarter_from_end(meta.get("bs_end"))
            rec["n_sheets"] = len(meta["sheets"])
            rec["sheets"] = "|".join(meta["sheets"])
            for m in misses:
                miss_count[f"{bank}:{m}"] = \
                    miss_count.get(f"{bank}:{m}", 0) + 1
            rows.append(rec)
    df = pd.DataFrame(rows)
    for c in df.columns:
        if c.startswith(("bs_", "is_")):
            df[c] = pd.to_numeric(df[c], errors="coerce")
    # unit normalization: annual-report zips state units in บาท/ล้านบาท
    # while interim zips use พันบาท — magnitude differs by exactly 1e3/1e6.
    # Heuristic: BBL+KBANK consolidated loans are ~1e12-3e12 THB; any row
    # whose bs_loans is <1e11 is off by a unit factor -> rescale x1000.
    small = df["bs_loans"].notna() & (df["bs_loans"] < 1e11)
    df.loc[small, [c for c in df.columns
                   if c.startswith(("bs_", "is_"))]] *= 1000.0
    df["unit_rescaled"] = small.astype(int)
    # derived (values already in units of 'units' — normalize later)
    df["nim_proxy"] = df["is_net_interest_income"] / \
        ((df["bs_loans"] + df["bs_total_assets"]) / 2)
    df["credit_cost"] = df["is_ecl"] / (df["bs_loans"] / 2)
    df["loan_growth_yoy"] = df.groupby("ticker")["bs_loans"].pct_change(4)
    # dedupe restated/duplicate filings per (ticker, quarter): prefer rows
    # carrying IS data, then latest filing date
    df["_has_is"] = df["is_net_profit"].notna().astype(int)
    df = df.sort_values(["ticker", "quarter", "_has_is", "filed"],
                        na_position="first") \
           .drop_duplicates(["ticker", "quarter"], keep="last") \
           .drop(columns=["_has_is"]).reset_index(drop=True)
    df.to_csv(a.out, index=False)
    print(f"wrote {len(df)} rows -> {a.out}", file=sys.stderr)
    print("miss counts:", json.dumps(miss_count, indent=1),
          file=sys.stderr)
    cols = ["ticker", "zip", "filed", "endDate", "quarter",
            "bs_loans", "bs_deposits", "is_net_interest_income",
            "is_ecl", "is_net_profit", "error"]
    cols = [c for c in cols if c in df.columns]
    print(df[cols].to_string()[:6000], file=sys.stderr)


if __name__ == "__main__":
    main()
