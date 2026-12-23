#!/usr/bin/env python3
"""Harvest Bank of Thailand credit-by-sector time series (BTWS_STAT).

Card bank-report-exploitation-pilot-credit-by-133cb4 PHASE 0.

Source: https://app.bot.or.th/BTWS_STAT/statistics/BOTWEBSTAT.aspx
        ?language=ENG&reportID=<rid>  (ASP.NET WebForms, no auth).

Report map (census 2026-12-15, reportID -> table -> coverage):
  MONTHLY, range-post capable (From+To month/year):
    1015 FI_CB_021_S5  All-CB credits by ISIC business type + personal
                       consumption block (housing/hire-purchase/...)
                       2024-2026, 3 sub-cols (All / Thai-reg / Foreign)
    1013 EC_MB_033_S4  same table family, ISIC Rev.4 detail 2024-2026
    1007 FI_CB_015_S4  credits by debtor type (Gov/Bus/Indiv/FI)
                       instrument split 2024-2026
  QUARTERLY, range-post capable (From+To quarter/year):
    784  FI_CB_021_S4  credits by business type + personal block
                       Q1/2013-Q2/2025 (50q)
    787  EC_MB_033_S3  ISIC business-type credits Q1/2013-2025
    28   EC_MB_033_S2  ISIC Rev.3 business-type credits 2003-2012
    159  FI_CB_021_S3  business-type credits (+SME cols) 2003-2012
    794  FI_NP_003_S2  gross NPLs by business sector ISIC Rev.4 2013-2025
    795  FI_NP_006_S2  change in gross NPLs by business sector 2013-2025
    1005 EC_MB_040_S3  household loans by purpose 2024-2026
  SEMI-ANNUAL:
    192  FI_CB_021_S2  business-type credits 1997-2003
  MONTHLY, From-only (ONE period per view -> grind loop):
    160  FI_CB_015_S3  credits by debtor type 2004-2025 (~258 posts)

Output:
  data/bot_raw/<rid>_<tag>.html   raw HTML per fetch (gitignored cache)
  data/bot_credit_by_sector.csv   long-format parsed panel:
      report_id, table_code, report_title, row_no, row_label,
      period, subcol, value, unit, fetched_at

Usage:
  .venv/bin/python live/bot_credit_harvest.py            # range reports
  .venv/bin/python live/bot_credit_harvest.py --grind    # + rid-160 grind
"""
import argparse
import csv
import re
import sys
import time
import urllib.parse
import urllib.request
import http.cookiejar
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "bot_raw"
OUT_CSV = ROOT / "data" / "bot_credit_by_sector.csv"
BASE = ("https://app.bot.or.th/BTWS_STAT/statistics/"
        "BOTWEBSTAT.aspx?language=ENG&reportID=")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) "
                    "AppleWebKit/537.36 Chrome/120 Safari/537.36"}
SLEEP = 1.4

MON_VAL = {m: i + 1 for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN",
     "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"])}
PERIOD_RE = re.compile(
    r"^(?:(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)\s+(\d{4})"
    r"|Q([1-4])/(\d{4})|H([12])/(\d{4})|(\d{4})\s+H([12]))"
    r"(?:\s*[pr])?\.?$", re.I)

# (rid, tag, freq, from_q/month selector name/value, to selector)
# values discovered 2026-12-15; 'xxxxNNxx' month, 'xxxx0Mxx' quarter-end
# month (Q1=03,Q2=06,Q3=09,Q4=12), 'xxxxNNxxxx' year.
# NOTE: the server silently falls back to the default ~6-period view when
# either endpoint is not an existing period — always set To at/below the
# table's real last period (verified 2026-12-15).
# Census results 2026-12-15 (verified by probe posts):
#  - Server silently falls back to the default ~6-period view when EITHER
#    range endpoint is not an existing period -> endpoints must be inside
#    the table's real coverage, else you get garbage.
#  - Quarterly tables accept full-range posts (787 returned all 50q at
#    once). Monthly new-gen tables (~28 months) also accept one post.
#  - 988 has ~14y of monthly data -> chunk into 24-month windows.
#  - 160 is From-only (one period per view) -> --grind loop.
#  - New-gen monthly tables only cover 2024-07+ (ISIC Rev.4 switch).
#    Sector detail before that is QUARTERLY ONLY.
def mval(m):
    return f"xxxx{m:02d}xx"


def chunks_monthly(y0, m0, y1, m1, span=24):
    """Yield range dicts covering [y0-m0 .. y1-m1] in `span`-month windows."""
    out = []
    start, end = y0 * 12 + (m0 - 1), y1 * 12 + (m1 - 1)
    cur = start
    while cur <= end:
        cend = min(cur + span - 1, end)
        fy, fm = divmod(cur, 12)
        ty, tm = divmod(cend, 12)
        out.append({"frm_m": mval(fm + 1), "frm_y": f"{fy}xxxx",
                    "to_m": mval(tm + 1), "to_y": f"{ty}xxxx"})
        cur = cend + 1
    return out


REPORTS = [
    # ---- monthly, ISIC business-type credits, 2024-07+ ----
    {"rid": 1015, "tag": "isic_full", "freq": "MTH",
     "ranges": [{"frm_m": "xxxx07xx", "frm_y": "2024xxxx",
                 "to_m": "xxxx10xx", "to_y": "2026xxxx"}]},
    {"rid": 1034, "tag": "isic_s5", "freq": "MTH",
     "ranges": [{"frm_m": "xxxx07xx", "frm_y": "2024xxxx",
                 "to_m": "xxxx10xx", "to_y": "2026xxxx"}]},
    # ---- monthly, household/personal credit blocks, 2024-07+ ----
    {"rid": 1007, "tag": "debtor_full", "freq": "MTH",
     "ranges": [{"frm_m": "xxxx07xx", "frm_y": "2024xxxx",
                 "to_m": "xxxx10xx", "to_y": "2026xxxx"}]},
    {"rid": 1009, "tag": "creditcard", "freq": "MTH",
     "ranges": [{"frm_m": "xxxx07xx", "frm_y": "2024xxxx",
                 "to_m": "xxxx10xx", "to_y": "2026xxxx"}]},
    {"rid": 1010, "tag": "personalloan", "freq": "MTH",
     "ranges": [{"frm_m": "xxxx07xx", "frm_y": "2024xxxx",
                 "to_m": "xxxx10xx", "to_y": "2026xxxx"}]},
    {"rid": 1014, "tag": "realestate_loan", "freq": "MTH",
     "ranges": [{"frm_m": "xxxx07xx", "frm_y": "2024xxxx",
                 "to_m": "xxxx10xx", "to_y": "2026xxxx"}]},
    # ---- monthly, long history ----
    {"rid": 988, "tag": "privsec_loans", "freq": "MTH",
     "ranges": chunks_monthly(2011, 1, 2025, 6, span=24)},
    # ---- quarterly, ISIC business-type credits ----
    {"rid": 787, "tag": "isic_full", "freq": "QTR",
     "ranges": [{"frm_q": "xxxx03xx", "frm_y": "2013xxxx",
                 "to_q": "xxxx06xx", "to_y": "2025xxxx"}]},
    {"rid": 784, "tag": "isic_full", "freq": "QTR",
     "ranges": [{"frm_q": "xxxx03xx", "frm_y": "2013xxxx",
                 "to_q": "xxxx06xx", "to_y": "2025xxxx"}]},
    {"rid": 28, "tag": "isic_rev3", "freq": "QTR",
     "ranges": [{"frm_q": "xxxx03xx", "frm_y": "2004xxxx",
                 "to_q": "xxxx12xx", "to_y": "2012xxxx"}]},
    {"rid": 159, "tag": "isic_rev3", "freq": "QTR",
     "ranges": [{"frm_q": "xxxx03xx", "frm_y": "2004xxxx",
                 "to_q": "xxxx12xx", "to_y": "2012xxxx"}]},
    # ---- quarterly, household loans by purpose ----
    {"rid": 984, "tag": "hh_purpose", "freq": "QTR",
     "ranges": [{"frm_q": "xxxx03xx", "frm_y": "2012xxxx",
                 "to_q": "xxxx06xx", "to_y": "2025xxxx"}]},
    {"rid": 1005, "tag": "hh_purpose", "freq": "QTR",
     "ranges": [{"frm_q": "xxxx03xx", "frm_y": "2024xxxx",
                 "to_q": "xxxx06xx", "to_y": "2026xxxx"}]},
    # ---- quarterly, NPL by sector ----
    {"rid": 794, "tag": "npl_outstanding", "freq": "QTR",
     "ranges": [{"frm_q": "xxxx03xx", "frm_y": "2013xxxx",
                 "to_q": "xxxx12xx", "to_y": "2025xxxx"}]},
    {"rid": 795, "tag": "npl_increase", "freq": "QTR",
     "ranges": [{"frm_q": "xxxx03xx", "frm_y": "2013xxxx",
                 "to_q": "xxxx12xx", "to_y": "2025xxxx"}]},
    {"rid": 796, "tag": "npl_decrease", "freq": "QTR",
     "ranges": [{"frm_q": "xxxx03xx", "frm_y": "2013xxxx",
                 "to_q": "xxxx12xx", "to_y": "2025xxxx"}]},
]

GRIND_RID = 160          # FI_CB_015_S3 monthly by debtor type 2004-2025
GRIND_FROM = (2004, 1)   # Jan 2004
GRIND_TO = (2025, 6)     # Jun 2025 (title says Jan2004-Jun2025)


def hid(html, name):
    m = re.search(r'name="%s"[^>]*value="([^"]*)"' % name, html)
    return m.group(1) if m else ""


def table_code(html):
    m = re.search(r"((?:EC|FI|FM)_[A-Z]+_[0-9]+_S[0-9]+)", html)
    return m.group(1) if m else ""


def title_of(html):
    m = re.search(r"((?:EC|FI|FM)_[A-Z]+_[0-9]+_S[0-9]+\s+[^<]{5,160})",
                  html)
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else ""


def is_error_page(html):
    return ("Error_Page" in html or "administrator" in html
            or len(html) < 5000)


class BotSession:
    def __init__(self):
        self.cj = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cj))
        self.op.addheaders = [("User-Agent", UA["User-Agent"])]

    def _open_retry(self, req, timeout, tries=5):
        import urllib.error
        for i in range(tries):
            try:
                return self.op.open(req, timeout=timeout).read() \
                    .decode("utf-8", "replace")
            except urllib.error.HTTPError as e:
                if e.code == 403 and i < tries - 1:
                    wait = 20 * (i + 1)
                    print(f"  403 rate-limit, sleep {wait}s",
                          file=sys.stderr)
                    time.sleep(wait)
                    continue
                raise

    def get(self, url, timeout=60):
        return self._open_retry(urllib.request.Request(url), timeout)

    def post(self, url, form, timeout=180):
        data = urllib.parse.urlencode(form).encode()
        req = urllib.request.Request(url, data=data)
        return self._open_retry(req, timeout)


def fetch_range(sess, rid, spec, rng):
    """One GET + one range POST for a single (frm..to) window; html|None."""
    url = BASE + str(rid)
    h = sess.get(url)
    if is_error_page(h):
        print(f"rid {rid}: GET error page", file=sys.stderr)
        return None
    form = {
        "__VIEWSTATE": hid(h, "__VIEWSTATE"),
        "__VIEWSTATEGENERATOR": hid(h, "__VIEWSTATEGENERATOR"),
        "__EVENTVALIDATION": hid(h, "__EVENTVALIDATION"),
        "drpPeriod": {"MTH": "MTH", "QTR": "QTR", "SA": "SA"}[spec["freq"]],
        "btnSubmit": "Submit",
    }
    if spec["freq"] == "MTH":
        form.update({"drpFromMonth": rng["frm_m"],
                     "drpFromYear": rng["frm_y"],
                     "drpToMonth": rng["to_m"],
                     "drpToYear": rng["to_y"]})
    elif spec["freq"] == "QTR":
        form.update({"drpFromQuarter": rng["frm_q"],
                     "drpFromYear": rng["frm_y"],
                     "drpToQuarter": rng["to_q"],
                     "drpToYear": rng["to_y"]})
    out = sess.post(url, form)
    if is_error_page(out):
        print(f"rid {rid}: POST error page", file=sys.stderr)
        return None
    return out


def parse_period(tok):
    """'SEP 2026 p' / 'Q2/2025 p' / 'H1/2003' -> ISO-ish 'YYYY-MM' or
    'YYYY-Qn' / 'YYYY-Hn'."""
    t = tok.strip().replace("\xa0", " ")
    t = re.sub(r"\s+", " ", t)
    m = PERIOD_RE.match(t.upper())
    if not m:
        return None
    if m.group(1):                       # MON YYYY
        return f"{m.group(2)}-{MON_VAL[m.group(1)]:02d}"
    if m.group(3):                       # Qn/YYYY
        return f"{m.group(4)}-Q{m.group(3)}"
    if m.group(5):                       # Hn/YYYY
        return f"{m.group(6)}-H{m.group(5)}"
    return f"{m.group(7)}-H{m.group(8)}"  # YYYY Hn


def cells_of(row_html):
    out = []
    for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row_html, re.S):
        txt = unescape(re.sub(r"<[^>]+>", "", c))
        txt = re.sub(r"\s+", " ", txt).replace("\xa0", " ").strip()
        out.append(txt)
    return out


def parse_table(html, rid):
    """Return list of dict rows: row_no,row_label,period,subcol,value."""
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S)
    # locate the period header row: contains >=1 period token
    p_idx = None
    periods = []
    for i, r in enumerate(rows[:15]):
        cells = cells_of(r)
        toks = [parse_period(c) for c in cells]
        hits = [t for t in toks if t]
        if len(hits) >= 1 and len(cells) >= 4:
            # expand: period label occupies first sub-col slot of its group
            p_idx = i
            periods = hits
            break
    if p_idx is None:
        return []
    # count value columns: cells after the 2 label cols in data rows
    # sub-column header = row right after period row (if it has names)
    subcols = []
    n_val = None
    for r in rows[p_idx + 1:p_idx + 4]:
        cells = cells_of(r)
        if cells and cells[0].strip().isdigit() is False and \
                not parse_period(cells[0] if cells else ""):
            # candidate subcol row: many non-numeric name cells
            named = [c for c in cells[2:] if c and c != "&nbsp;"]
            if len(named) >= len(periods):
                subcols = named
                break
    # determine P (periods) and S (subcols per period)
    P = len(periods)
    # find first data row to count value cells
    for r in rows[p_idx + 1:]:
        cells = cells_of(r)
        if cells and cells[0].strip().isdigit():
            n_val = len(cells) - 2
            break
    if n_val is None:
        return []
    if subcols and len(subcols) == n_val:
        S = n_val // P if P else 1
        sub_names = subcols
    else:
        S = 1
        sub_names = ["value"] * n_val
    # guard: n_val should equal P*S
    records = []
    for r in rows[p_idx + 1:]:
        cells = cells_of(r)
        if not cells or not cells[0].strip().isdigit():
            continue
        row_no = cells[0].strip()
        label = cells[1] if len(cells) > 1 else ""
        label = re.sub(r"^\d+\.\s*", "", label).strip()
        vals = cells[2:2 + n_val]
        # map vals -> (period, subcol): period-major order
        vi = 0
        for pi, per in enumerate(periods):
            for si in range(S):
                if vi >= len(vals):
                    break
                raw = vals[vi] if vi < len(vals) else ""
                vi += 1
                v = raw.replace(",", "").replace(" ", "")
                try:
                    fv = float(v)
                except ValueError:
                    fv = ""
                sub = sub_names[pi * S + si] if pi * S + si < len(
                    sub_names) else f"sub{si}"
                records.append({
                    "report_id": rid, "row_no": row_no,
                    "row_label": label, "period": per,
                    "subcol": sub, "value": fv})
    return records


def grind_month(sess, rid, y0, m0, y1, m1):
    """rid-160 style: one period per view. Chain viewstate across POSTs."""
    url = BASE + str(rid)
    h = sess.get(url)
    if is_error_page(h):
        print("grind: initial GET failed", file=sys.stderr)
        return []
    allrecs = []
    y, m = y0, m0
    fails = 0
    while (y, m) <= (y1, m1):
        mm = f"xxxx{m:02d}xx"
        yy = f"{y}xxxx"
        form = {
            "__VIEWSTATE": hid(h, "__VIEWSTATE"),
            "__VIEWSTATEGENERATOR": hid(h, "__VIEWSTATEGENERATOR"),
            "__EVENTVALIDATION": hid(h, "__EVENTVALIDATION"),
            "drpPeriod": "MTH",
            "drpFromMonth": mm, "drpFromYear": yy,
            "btnSubmit": "Submit",
        }
        try:
            out = sess.post(url, form)
        except Exception as e:
            print(f"grind {y}-{m:02d}: POST exc {e}", file=sys.stderr)
            fails += 1
            if fails >= 3:
                break
            time.sleep(SLEEP * 3)
            continue
        if is_error_page(out):
            fails += 1
            print(f"grind {y}-{m:02d}: error page", file=sys.stderr)
            if fails >= 3:
                break
            time.sleep(SLEEP * 3)
            continue
        fails = 0
        recs = parse_table(out, rid)
        for r in recs:
            r["period"] = r["period"]  # already 'YYYY-MM'
        allrecs.extend(recs)
        (RAW / f"{rid}_grind_{y}_{m:02d}.html").write_text(out)
        # chain viewstate for next post
        h = out
        if (y * 12 + m) % 12 == 0:
            print(f"grind {y}-{m:02d}: {len(recs)} rows", file=sys.stderr)
        time.sleep(SLEEP)
        m += 1
        if m > 12:
            m = 1
            y += 1
    return allrecs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--grind", action="store_true",
                    help="also grind rid-160 monthly 2004-2025")
    ap.add_argument("--only", type=int, default=0,
                    help="run only this rid (range reports)")
    a = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    sess = BotSession()
    all_rows = []

    # ensure header
    if OUT_CSV.exists():
        pass
    else:
        with open(OUT_CSV, "w", newline="") as f:
            csv.writer(f).writerow(
                ["report_id", "table_code", "report_title", "row_no",
                 "row_label", "period", "subcol", "value", "unit",
                 "fetched_at"])

    for spec in REPORTS:
        if a.only and spec["rid"] != a.only:
            continue
        rid = spec["rid"]
        for ci, rng in enumerate(spec["ranges"]):
            fp = RAW / f"{rid}_{spec['tag']}_{ci}.html"
            if fp.exists() and fp.stat().st_size > 50000:
                html = fp.read_text()
                print(f"rid {rid}[{ci}]: cached html", file=sys.stderr)
            else:
                html = fetch_range(sess, rid, spec, rng)
                if html is None:
                    continue
                fp.write_text(html)
                time.sleep(SLEEP)
            code = table_code(html)
            title = title_of(html)
            recs = parse_table(html, rid)
            for r in recs:
                r.update({"table_code": code, "report_title": title,
                          "unit": "millions_baht"})
            all_rows.extend(recs)
            print(f"rid {rid} {code}[{ci}]: {len(recs)} cells",
                  file=sys.stderr)

    if a.grind or a.only == GRIND_RID:
        recs = grind_month(sess, GRIND_RID, *GRIND_FROM, *GRIND_TO)
        # tag grind rows with code/title from a sample
        sample = RAW / f"{GRIND_RID}_grind_2004_01.html"
        code = table_code(sample.read_text()) if sample.exists() else ""
        title = title_of(sample.read_text()) if sample.exists() else ""
        for r in recs:
            r.update({"table_code": code, "report_title": title,
                      "unit": "millions_baht"})
        all_rows.extend(recs)
        print(f"grind rid {GRIND_RID}: {len(recs)} cells", file=sys.stderr)

    # rewrite csv (idempotent: regenerate whole file each run)
    fields = ["report_id", "table_code", "report_title", "row_no",
              "row_label", "period", "subcol", "value", "unit",
              "fetched_at"]
    import datetime
    now = datetime.datetime.now().isoformat(timespec="seconds")
    with open(OUT_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in all_rows:
            rr = dict(r)
            rr["fetched_at"] = now
            w.writerow(rr)
    print(f"wrote {len(all_rows)} rows -> {OUT_CSV}", file=sys.stderr)


if __name__ == "__main__":
    main()
