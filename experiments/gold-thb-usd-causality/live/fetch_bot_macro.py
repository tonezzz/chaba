#!/usr/bin/env python3
"""BOT macro collector (card lab-data-expansion-probe, target 4).

Two keyless sources:

1. BTWS_STAT reportID=223 = FM_RT_001_S2 'Interest Rates in Financial
   Market' (monthly, Jan-2005 -> latest published month; ASP.NET
   WebForms range-post — same door/mechanism as bot_credit_harvest.py,
   whose BotSession/hid/is_error_page/fetch_range/parse_table are
   reused). Rows include Policy Rate (MPR), money-market rates, BIBOR,
   THOR, deposit/lending rates — percent per annum.
   NOTE: this table lags ~4 months (verified 2026-12-19: title
   'Jan.2005-Jul.2025', last updated Aug-2025). The fresher policy-rate
   record is the MPC scrape behind
   experiments/fdi-sector-impact/data/bot_policy_rate.xlsx; this CSV is
   the canonical MONTHLY history for the whole rate complex.
   Output: data/bot_interest_rates_monthly.csv
       period,row_no,row_label,subcol,value   (upsert by key)

2. TPSO (Ministry of Commerce) price-index OpenAPI —
   https://index-api.tpso.go.th/OpenApi/Cpig/Month — keyless JSON POST,
   monthly CPI. Verified 2026-12-19: type=TG (country), commodityCode
   00000 (all items headline), yearBase=2566, coverage BE 2519+ (1976+).
   Response per call = one month x requested commodities.
   Output: data/th_cpi_monthly.csv
       date,be_year,be_month,year_base,type,commodity_code,index,
       change_mom,change_yoy,change_avg   (upsert by date)

GDP: NESDC (nesdc.go.th) is Akamai JS-challenge gated and World Bank
API WAF-blocks this fleet's egress — quarterly GDP stays uncollected
(see docs/reports/data-expansion-probe-2026-12-19.md).

Usage:
    .venv/bin/python live/fetch_bot_macro.py [--data-dir DIR]
        [--backfill] [--only rates|cpi] [--dry-run]
"""
import csv
import json
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bot_credit_harvest import (  # noqa: E402
    BotSession, is_error_page, parse_table, mval, chunks_monthly)

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120 Safari/537.36"}
SLEEP = 1.2
BE_OFFSET = 543          # Buddhist Era = CE + 543
CPI_START = (2546, 1)    # BE 2546 = CE 2003-01 (lab-relevant floor)
CPI_TYPE = "TG"          # country-wide CPI
CPI_COMMODITY = "00000"  # all-items headline
CPI_YEAR_BASE = 2566

RATE_RID = 223           # FM_RT_001_S2 interest rates
RATE_FROM = (2005, 1)

RATES_CSV = "bot_interest_rates_monthly.csv"
CPI_CSV = "th_cpi_monthly.csv"


# ---------- BTWS policy/interest rates ----------

def _period_key(p):
    """'2025-07' -> (2025,7)"""
    y, m = p.split("-")
    return int(y), int(m)


def _ym_str(y, m):
    return f"{y:04d}-{m:02d}"


def fetch_rates_latest(sess):
    """Default view -> set of (y,m) periods actually published."""
    from bot_credit_harvest import BASE, hid
    url = BASE + str(RATE_RID)
    h = sess.get(url)
    if is_error_page(h):
        raise RuntimeError("rid 223 default GET -> error page")
    recs = parse_table(h, RATE_RID)
    return {_period_key(r["period"]) for r in recs
            if r.get("period") and "-" in r["period"]}, recs


def fetch_rates_range(sess, y0, m0, y1, m1):
    """Range-post in 24-month windows; returns parse_table records."""
    from bot_credit_harvest import BASE, hid, fetch_range
    out = []
    spec = {"freq": "MTH"}
    for rng in chunks_monthly(y0, m0, y1, m1, span=24):
        html = fetch_range(sess, RATE_RID, spec, rng)
        if html is None:
            continue
        recs = parse_table(html, RATE_RID)
        out.extend(recs)
        time.sleep(SLEEP)
    return out


def load_rates_csv(path):
    if not path.exists():
        return {}
    with open(path, newline="") as f:
        return {(r["period"], r["row_no"], r["row_label"], r["subcol"]):
                r["value"] for r in csv.DictReader(f)}


def write_rates_csv(path, rows):
    keys = sorted(rows)
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["period", "row_no", "row_label", "subcol", "value"])
        for k in keys:
            w.writerow([k[0], k[1], k[2], k[3], rows[k]])


def harvest_rates(data_dir, dry=False):
    path = data_dir / RATES_CSV
    existing = load_rates_csv(path)
    sess = BotSession()
    latest, default_recs = fetch_rates_latest(sess)
    if not latest:
        print("rates: no periods in default view", file=sys.stderr)
        return 0
    y1, m1 = max(latest)
    if existing:
        # resume: refetch ~4 months back from newest stored period
        # (catches BOT revisions; range-post is cheap)
        y0, m0 = max(_period_key(k[0]) for k in existing)
        for _ in range(4):
            m0 -= 1
            if m0 == 0:
                m0, y0 = 12, y0 - 1
    else:
        y0, m0 = RATE_FROM
    print(f"rates: latest published {_ym_str(y1, m1)}; "
          f"fetching {_ym_str(y0, m0)}..{_ym_str(y1, m1)}")
    recs = list(default_recs)
    if (y0, m0) < (y1, m1):
        recs += fetch_rates_range(sess, y0, m0, y1, m1)
    merged = dict(existing)
    added = revised = 0
    for r in recs:
        if not r.get("period") or "-" not in str(r["period"]):
            continue
        k = (r["period"], r["row_no"], r["row_label"], r["subcol"])
        v = r["value"]
        vs = "" if v in (None, "") else str(v)
        if k not in merged:
            added += 1
        elif merged[k] != vs:
            revised += 1
        merged[k] = vs
    print(f"{RATES_CSV}: fetched={len(recs)} added={added} "
          f"revised={revised} total={len(merged)}")
    if not dry and (added or revised):
        write_rates_csv(path, merged)
        print(f"wrote {path}")
    return len(merged)


# ---------- TPSO CPI ----------

def cpi_post(be_y, be_m, timeout=30):
    body = json.dumps({
        "yearBase": CPI_YEAR_BASE, "year": be_y, "month": be_m,
        "type": CPI_TYPE, "commodities": [CPI_COMMODITY]}).encode()
    req = urllib.request.Request(
        "https://index-api.tpso.go.th/OpenApi/Cpig/Month",
        data=body, headers={**UA, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def load_cpi_csv(path):
    if not path.exists():
        return {}
    with open(path, newline="") as f:
        return {r["date"]: r for r in csv.DictReader(f)}


def harvest_cpi(data_dir, backfill=False, dry=False):
    path = data_dir / CPI_CSV
    existing = load_cpi_csv(path)
    if backfill or not existing:
        start = CPI_START
    else:
        last = max(existing)               # 'YYYY-MM-01' CE
        ly, lm = int(last[:4]), int(last[5:7])
        cy, cm = ly, lm                    # walk back 3 CE months
        for _ in range(3):
            cm -= 1
            if cm == 0:
                cm, cy = 12, cy - 1
        start = (cy + BE_OFFSET, cm)

    # latest published BE month: probe current and walk back until data
    now = __import__("datetime").datetime.now()
    end = (now.year + BE_OFFSET, now.month)
    added = revised = fetched = 0
    rows = {r["date"]: r for r in existing.values()}
    # iterate BE months from start..end inclusive (CPI publishes monthly;
    # the current BE month simply returns [] until ~5th of next month)
    y, m = start
    while (y, m) <= end:
        try:
            recs = cpi_post(y, m)
        except Exception as e:
            print(f"cpi {y}-{m:02d}: {e}", file=sys.stderr)
            recs = []
        fetched += 1
        if recs:
            r = recs[0]
            ce_y, ce_m = y - BE_OFFSET, m
            date = f"{ce_y:04d}-{ce_m:02d}-01"
            row = {k: ("" if v in (None, "") else str(v))
                   for k, v in {
                       "date": date, "be_year": y, "be_month": m,
                       "year_base": r.get("yearBase", ""),
                       "type": r.get("type", ""),
                       "commodity_code": r.get("commodityCode", ""),
                       "index": r.get("index", ""),
                       "change_mom": r.get("change", ""),
                       "change_yoy": r.get("changeYear", ""),
                       "change_avg": r.get("changeAVG", "")}.items()}
            if date not in rows:
                added += 1
            elif rows[date] != row:
                revised += 1
            rows[date] = row
        time.sleep(0.35)
        m += 1
        if m == 13:
            m, y = 1, y + 1
    print(f"{CPI_CSV}: months_fetched={fetched} added={added} "
          f"revised={revised} total={len(rows)}")
    if not dry and (added or revised):
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=[
                "date", "be_year", "be_month", "year_base", "type",
                "commodity_code", "index", "change_mom", "change_yoy",
                "change_avg"])
            w.writeheader()
            for d in sorted(rows):
                w.writerow(rows[d])
        print(f"wrote {path}")
    return len(rows)


def main():
    global DATA
    args = sys.argv[1:]
    if "--data-dir" in args:
        DATA = Path(args[args.index("--data-dir") + 1])
    DATA.mkdir(parents=True, exist_ok=True)
    dry = "--dry-run" in args
    backfill = "--backfill" in args
    only = args[args.index("--only") + 1] if "--only" in args else None
    if only in (None, "rates"):
        harvest_rates(DATA, dry=dry)
    if only in (None, "cpi"):
        harvest_cpi(DATA, backfill=backfill, dry=dry)


if __name__ == "__main__":
    main()
