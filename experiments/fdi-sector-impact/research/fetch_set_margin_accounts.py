#!/usr/bin/env python3
"""Forward collector for SET monthly margin-account / credit statistics
(card lab-set-margin-credit-probe).

WHY: SET's margin-accounts statistics page publishes one file per month,
"YYYYMM_Securities_Pledged_MarginAccounts_en.{xls,xlsx}", on media.set.or.th
without login. Coverage verified 2026-12-18: 2008-11 .. 2026-10 (216 months).
Since 2025-05 the files add "Table 1: Summary of Total Client Margin
Collateral Value to Margin Loan" with margin loan (MB), collateral value
(MB) and coverage (times) — the market-wide credit-balance series the card
asked for. Older files are Top-50 pledged-share rankings only.

SOURCE (verified live 2026-12-18):
  index page: https://www.set.or.th/en/market/statistics/market-statistics/margin-accounts
  files:      https://media.set.or.th/set/Documents/<upload YYYY>/<Mon>/<file>
  The HTML page 200s to urllib+UA from con01; media.set.or.th files 200
  without auth. If the index page ever 403s, run through the playwright
  page.evaluate(fetch) pattern used by fetch_set_investor_type.py.

Run (host with openpyxl; xlrd only needed for pre-2020 .xls backfill):
  python3 research/fetch_set_margin_accounts.py [--backfill] [--latest N]
Writes (data/, gitignored):
  set_margin_pledged_monthly.csv  one row per month (aggregate + Table 1)
  set_margin_credit_monthly.csv   subset rows with margin_loan_mb
  set_margin_pledged_by_security.csv  optional, --by-security
Idempotent: re-running upserts by month.
"""
import argparse
import csv
import html
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(ROOT)
OUT = os.path.join(EXP, "data")
PAGE = "https://www.set.or.th/en/market/statistics/market-statistics/margin-accounts"
UA = {"User-Agent": "Mozilla/5.0"}
MONTHLY_CSV = os.path.join(OUT, "set_margin_pledged_monthly.csv")
CREDIT_CSV = os.path.join(OUT, "set_margin_credit_monthly.csv")
SEC_CSV = os.path.join(OUT, "set_margin_pledged_by_security.csv")

MONTHLY_FIELDS = [
    "month", "n_securities", "pct_scale", "pledged_shares_total",
    "paidup_shares_implied_total", "pledged_pct_paidup_wavg",
    "top50_pledged_shares", "universe", "margin_loan_mb", "collateral_mb",
    "collateral_to_loan",
]
SEC_FIELDS = ["month", "symbol", "pledged_shares", "pct_paidup_raw",
              "pct_frac", "free_float_pct"]


def _get(url, timeout=60):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=timeout).read()


def page_file_urls():
    """Return {month: (url, ext)} for English files."""
    h = _get(PAGE, timeout=30).decode("utf-8", "ignore")
    h = html.unescape(h)
    urls = sorted(set(re.findall(
        r"https://media\.set\.or\.th/set/Documents/[^\"'<> ]+?"
        r"\.(?:xlsx|xls)(?![A-Za-z])", h)))
    out = {}
    for u in urls:
        m = re.search(r"/(\d{6})_Securities_Pledged_MarginAccounts_en"
                      r"\.(xlsx|xls)(?![A-Za-z])", u)
        if m:
            out[m.group(1)] = (u, m.group(2))
    return out


def _num(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _rows(path):
    if path.endswith(".xlsx"):
        import openpyxl
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        ws = wb.worksheets[0]
        g = [list(r) for r in ws.iter_rows(values_only=True)]
        wb.close()
        return g
    import xlrd
    wb = xlrd.open_workbook(path)
    ws = wb.sheet_by_index(0)
    return [[ws.cell_value(r, c) for c in range(ws.ncols)]
            for r in range(ws.nrows)]


def parse_file(path, month):
    """Parse one margin-accounts workbook -> (monthly_row, sec_rows)."""
    g = _rows(path)
    table1 = {}
    for i, row in enumerate(g[:10]):
        txt = " ".join(str(x) for x in row if x is not None).lower()
        if "margin loan" in txt:
            for rr in g[i + 1:i + 4]:
                nums = [n for n in (_num(x) for x in rr[:5]) if n is not None]
                if len(nums) >= 3:
                    table1 = {"margin_loan_mb": nums[0],
                              "collateral_mb": nums[1],
                              "collateral_to_loan": nums[2]}
                    break
            break
    vals = []
    for i, row in enumerate(g):
        txt = " ".join(str(x) for x in row if x is not None).lower()
        if "ranking" in txt and "shares pledged" in txt:
            for rr in g[i + 1:]:
                if not rr or all(x is None for x in rr[:5]):
                    if vals:
                        break
                    continue
                sym = rr[1] if len(rr) > 1 else None
                pledged = _num(rr[2]) if len(rr) > 2 else None
                pct = _num(rr[3]) if len(rr) > 3 else None
                ff = _num(rr[4]) if len(rr) > 4 else None
                if sym is None or pledged is None:
                    if vals:
                        break
                    continue
                if pledged <= 0:
                    continue
                vals.append((str(sym).strip(), pledged, pct, ff))
            break
    n = len(vals)
    total = sum(v[1] for v in vals)
    pcts = [v[2] for v in vals if v[2] is not None and v[2] > 0]
    # SET changed pct/free-float from percent to fraction around 2025-10.
    scale = 100.0 if (pcts and max(pcts) > 1.5) else 1.0
    paidup = 0.0
    sec_rows = []
    for sym, p, pct, ff in vals:
        frac = pct / scale if pct is not None and pct > 0 else None
        if frac:
            paidup += p / frac
        sec_rows.append({"month": month, "symbol": sym,
                         "pledged_shares": p, "pct_paidup_raw": pct,
                         "pct_frac": frac, "free_float_pct": ff})
    top50 = sum(v[1] for v in vals[:50])
    row = {"month": month, "n_securities": n, "pct_scale": scale,
           "pledged_shares_total": total,
           "paidup_shares_implied_total": paidup,
           "pledged_pct_paidup_wavg": (total / paidup * 100 if paidup else None),
           "top50_pledged_shares": top50,
           "universe": "top50" if n <= 55 else "all",
           **table1}
    return row, sec_rows


def _read_csv(path, fields):
    if not os.path.exists(path):
        return {}
    with open(path, newline="") as fh:
        return {r["month"]: r for r in csv.DictReader(fh)}


def _write_csv(path, fields, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for k in sorted(rows):
            w.writerow(rows[k])
    os.replace(tmp, path)


def upsert_monthly(rows):
    cur = _read_csv(MONTHLY_CSV, MONTHLY_FIELDS)
    for r in rows:
        cur[r["month"]] = {k: r.get(k) for k in MONTHLY_FIELDS}
    _write_csv(MONTHLY_CSV, MONTHLY_FIELDS, cur)
    credit = {m: r for m, r in cur.items() if r.get("margin_loan_mb") not in (None, "")}
    _write_csv(CREDIT_CSV, MONTHLY_FIELDS, credit)


def upsert_security(rows):
    cur = {}
    if os.path.exists(SEC_CSV):
        with open(SEC_CSV, newline="") as fh:
            for r in csv.DictReader(fh):
                cur[(r["month"], r["symbol"])] = r
    for r in rows:
        cur[(r["month"], r["symbol"])] = {k: r.get(k) for k in SEC_FIELDS}
    os.makedirs(os.path.dirname(SEC_CSV), exist_ok=True)
    tmp = SEC_CSV + ".tmp"
    with open(tmp, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=SEC_FIELDS)
        w.writeheader()
        for k in sorted(cur):
            w.writerow(cur[k])
    os.replace(tmp, SEC_CSV)


def fetch_month(month, url, ext, workdir):
    fn = os.path.join(workdir, f"{month}_en.{ext}")
    if not (os.path.exists(fn) and os.path.getsize(fn) > 1000):
        data = _get(url)
        with open(fn, "wb") as fh:
            fh.write(data)
    row, sec = parse_file(fn, month)
    return row, sec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backfill", action="store_true",
                    help="parse every English file linked from the page")
    ap.add_argument("--latest", type=int, default=1,
                    help="number of newest months to fetch/parse")
    ap.add_argument("--by-security", action="store_true",
                    help="also upsert per-security pledged-share rows")
    ap.add_argument("--workdir", default="/tmp/set_margin_accounts")
    args = ap.parse_args()

    urls = page_file_urls()
    if not urls:
        print("no en file URLs found on margin-accounts page", file=sys.stderr)
        return 2
    months = sorted(urls)
    if args.backfill:
        todo = months
    else:
        todo = months[-args.latest:]
    os.makedirs(args.workdir, exist_ok=True)
    print(f"months on page={len(months)} todo={len(todo)} "
          f"{todo[0]}..{todo[-1]}", flush=True)

    rows, sec_rows = [], []
    # downloads are small; parsing dominates, so keep serial for clarity
    for mo in todo:
        url, ext = urls[mo]
        try:
            row, sec = fetch_month(mo, url, ext, args.workdir)
        except Exception as e:
            print(f"[{mo}] ERROR {e!r}", flush=True)
            continue
        rows.append(row)
        if args.by_security:
            sec_rows.extend(sec)
        print(f"[{mo}] n={row['n_securities']} pledged%="
              f"{row['pledged_pct_paidup_wavg']:.3f} "
              f"loan={row.get('margin_loan_mb')}", flush=True)

    if rows:
        upsert_monthly(rows)
        print(f"monthly -> {MONTHLY_CSV} (+{len(rows)} touched)")
        print(f"credit  -> {CREDIT_CSV}")
    if args.by_security and sec_rows:
        upsert_security(sec_rows)
        print(f"security -> {SEC_CSV} (+{len(sec_rows)} touched)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
