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

3. MPC policy-rate XLSX — the policy-interest-rate page links a
   hash-suffixed .xlsx under /content/dam/bot/.../policy-interest-rate/
   (filename changes on each BOT update, so the page HTML must be
   scraped for the live link). Table = every MPB/MPC decision since
   2000-05-23 with decision + rate + vote counts; the rate is knowable
   on decision day (~14:00 ICT). This is the FRESH policy-rate record —
   BTWS rid223 lags ~17 months as of 2026-12-19 (ends 2025-07).
   Stdlib-only XLSX parse (zipfile+regex; system python3 has no
   openpyxl). Outputs:
     data/bot_policy_rate_mpc.xlsx   raw workbook (provenance)
     data/bot_policy_rate.csv        date,meeting,decision,
                                     policy_rate_pct  (full rewrite —
                                     the workbook is complete history)

GDP: NESDC (nesdc.go.th) is Akamai JS-challenge gated and World Bank
API WAF-blocks this fleet's egress — quarterly GDP stays uncollected
(see docs/reports/data-expansion-probe-2026-12-19.md).

Usage:
    .venv/bin/python live/fetch_bot_macro.py [--data-dir DIR]
        [--backfill] [--only rates|cpi|policy] [--dry-run]
"""
import csv
import json
import re
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from datetime import date as _date, timedelta
from html import unescape
from io import BytesIO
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


# ---------- MPC policy-rate XLSX ----------

POLICY_PAGE = ("https://www.bot.or.th/en/our-roles/monetary-policy/"
               "mpc-publication/policy-interest-rate.html")
XLSX_RE = re.compile(
    r'href="([^"]*policy-interest-rate/[^"]*\.xlsx)"', re.I)
POLICY_XLSX = "bot_policy_rate_mpc.xlsx"
POLICY_CSV = "bot_policy_rate.csv"
EPOCH = _date(1899, 12, 30)   # Excel serial-day 0 (1900 date system)


def fetch_policy_xlsx(data_dir, dry=False):
    """Scrape the policy-rate page for the live .xlsx link, download it.

    Returns (xlsx_bytes, url) or (None, None) on failure. The workbook
    is also cached to data/bot_policy_rate_mpc.xlsx for provenance.
    """
    req = urllib.request.Request(POLICY_PAGE, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            html = r.read().decode("utf-8", "replace")
    except Exception as e:
        print(f"policy page fetch failed: {e}", file=sys.stderr)
        return None, None
    m = XLSX_RE.search(html)
    if not m:
        print("policy page: no .xlsx link found", file=sys.stderr)
        return None, None
    url = urllib.parse.urljoin(POLICY_PAGE, unescape(m.group(1)))
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=120) as r:
            blob = r.read()
        if not blob[:2] == b"PK":
            raise ValueError("not a zip/xlsx payload")
    except Exception as e:
        print(f"policy xlsx fetch failed: {e}", file=sys.stderr)
        return None, None
    if not dry:
        (data_dir / POLICY_XLSX).write_bytes(blob)
    return blob, url


def _xlsx_shared_strings(zf):
    try:
        xml = zf.read("xl/sharedStrings.xml").decode("utf-8", "replace")
    except KeyError:
        return []
    out = []
    for si in re.findall(r"<si>(.*?)</si>", xml, re.S):
        si = re.sub(r"<rPh>.*?</rPh>", "", si, flags=re.S)
        out.append("".join(re.findall(r"<t[^>]*>([^<]*)</t>", si)))
    return out


def _xlsx_cell_text(cxml, strings):
    if 't="inlineStr"' in cxml:
        return "".join(re.findall(r"<t[^>]*>([^<]*)</t>", cxml))
    vm = re.search(r"<v>([^<]*)</v>", cxml)
    if not vm:
        return ""
    v = vm.group(1)
    if 't="s"' in cxml:
        try:
            return strings[int(v)]
        except (ValueError, IndexError):
            return ""
    return v


MON3 = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun",
     "jul", "aug", "sep", "oct", "nov", "dec"])}


def _to_iso_date(v):
    """Excel serial / 'YYYY-MM-DD' / '8-Feb-2017' -> ISO str or None."""
    v = v.strip()
    if not v:
        return None
    try:
        f = float(v)
    except ValueError:
        f = None
    if f is not None and 20000 < f < 80000:
        return (EPOCH + timedelta(days=int(f))).isoformat()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", v)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = re.match(r"^(\d{1,2})-([A-Za-z]{3})-(\d{4})$", v)
    if m and m.group(2).lower() in MON3:
        return (f"{m.group(3)}-{MON3[m.group(2).lower()]:02d}-"
                f"{int(m.group(1)):02d}")
    return None


def parse_policy_xlsx(blob):
    """MPC workbook -> list of {date, meeting, decision, rate} dicts.

    Column map (verified 2026-12-19, table-mpc-*.xlsx):
      A seq | B date_th | C date | D org | E meeting | F decision_th |
      G decision | H rate | I..N vote counts
    Footer/note rows carry no parseable date and are skipped.
    """
    zf = zipfile.ZipFile(BytesIO(blob))
    strings = _xlsx_shared_strings(zf)
    sheet = zf.read("xl/worksheets/sheet1.xml").decode("utf-8", "replace")
    rows = []
    for row_xml in re.findall(r"<row\b[^>]*>(.*?)</row>", sheet, re.S):
        cells = {}
        for cm in re.finditer(r"<c\b[^>]*>.*?</c>|<c\b[^>]*/>",
                              row_xml, re.S):
            cxml = cm.group(0)
            rm = re.search(r'r="([A-Z]+)\d+"', cxml)
            if not rm:
                continue
            cells[rm.group(1)] = _xlsx_cell_text(cxml, strings)
        # col C is the canonical date but 2017-18 rows store it as a
        # 'D-Mon-YYYY' string; col B is always the Excel serial — try
        # both so no decision row is dropped.
        d = (_to_iso_date(cells.get("C") or "")
             or _to_iso_date(cells.get("B") or ""))
        if not d:
            continue
        rate = cells.get("H", "").strip()
        try:
            rate = float(rate)
        except ValueError:
            rate = ""
        rows.append({"date": d,
                     "meeting": cells.get("E", "").strip(),
                     "decision": cells.get("G", "").strip(),
                     "policy_rate_pct": rate})
    return rows


def harvest_policy(data_dir, dry=False):
    blob, url = fetch_policy_xlsx(data_dir, dry=dry)
    if blob is None:
        return 0
    rows = parse_policy_xlsx(blob)
    if not rows:
        print("policy xlsx: no decision rows parsed", file=sys.stderr)
        return 0
    # dedupe by date, keep last (workbook is complete history)
    by_date = {r["date"]: r for r in rows}
    rows = [by_date[d] for d in sorted(by_date)]
    n_rate = sum(1 for r in rows if r["policy_rate_pct"] != "")
    print(f"{POLICY_CSV}: {len(rows)} decision rows "
          f"({rows[0]['date']}..{rows[-1]['date']}), {n_rate} with rate; "
          f"xlsx={url.rsplit('/', 1)[-1]}")
    if not dry:
        path = data_dir / POLICY_CSV
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=[
                "date", "meeting", "decision", "policy_rate_pct"])
            w.writeheader()
            for r in rows:
                w.writerow(r)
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
    if only in (None, "policy"):
        harvest_policy(DATA, dry=dry)


if __name__ == "__main__":
    main()
