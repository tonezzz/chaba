#!/usr/bin/env python3
"""Parse FINANCIAL_STATEMENTS.{XLSX,XLS} inside harvested SET filing zips
into top-line fundamentals rows (audited-actuals detail layer).

COVERAGE REALITY: the SET API only links the ~5 most recent filings per
ticker, so this panel spans roughly the same ~3yr window as the API JSONs
— it is NOT a deep-history source. Multi-year history comes from the
Wayback backfill lane (card set50-factsheet-wayback-history).

PANEL AUTHORITY (declared 2026-12-13): for income-statement /
balance-sheet / cash-flow fundamentals this panel is AUTHORITATIVE —
values come from audited filing XLSX. fundamentals_panel.jsonl (SET API
JSONs) owns ratios, valuation highlights, growth rates and dividend
events; set50_factsheet_panel.jsonl (Wayback) owns point-in-time
snapshots predating the API window. Consumers needing IS/BS/CF numbers
prefer this file; ratios/valuation/dividends prefer fundamentals_panel.

Input : data/set50_factsheets/filings/<T>/*.zip
        data/set50_factsheets/api/<T>/*.json   (for url->period map)
Output: data/set50_factsheets/xlsx_panel.jsonl   (resumable per zip)

Each row: {ticker, kind:"xlsx_fs", statement, period, endDate, fiscalYearEnd,
           sheet, source_zip, total_revenue, net_profit_parent, eps,
           total_assets, total_liabilities, equity_parent, minority_interest,
           ocf, units, period_src}
Values normalized to baht (units row honored); eps left as baht/share.

Column heuristic: consolidated-current-period column = column of the
"งบการเงินรวม" group marker, else first 25xx/26xx header year, else first
numeric column right of the label. Only latest/current-period column is
stored (prior-year comparatives live in the same sheet, skipped for v1).
"""
import json, os, re, sys, glob, zipfile, tempfile, shutil

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DATA = os.path.join(ROOT, "data", "set50_factsheets")
FILINGS = os.path.join(DATA, "filings")
API = os.path.join(DATA, "api")
OUT = os.path.join(DATA, "xlsx_panel.jsonl")
DONE = os.path.join(DATA, "xlsx_panel.done")

TH_MONTH = {"มกราคม": 1, "กุมภาพันธ์": 2, "มีนาคม": 3, "เมษายน": 4,
            "พฤษภาคม": 5, "มิถุนายน": 6, "กรกฎาคม": 7, "สิงหาคม": 8,
            "กันยายน": 9, "ตุลาคม": 10, "พฤศจิกายน": 11, "ธันวาคม": 12}
UNIT_MULT = {"บาท": 1, "พันบาท": 1e3, "หมื่นบาท": 1e4, "ล้านบาท": 1e6,
             "สิบล้านบาท": 1e7, "ร้อยล้านบาท": 1e8, "พันล้านบาท": 1e9,
             "หมื่นล้านบาท": 1e10, "แสนล้านบาท": 1e11}

STMT_KEY = {
    "income_statement": ["งบกำไรขาดทุน"],
    "balance_sheet": ["งบแสดงฐานะการเงิน", "งบฐานะการเงิน"],
    "cash_flow": ["งบกระแสเงินสด"],
}
# careful: "งบกำไรขาดทุนเบ็ดเสร็จ" is still the income statement


def to_num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        s = v.strip().replace(",", "").replace(" ", "")
        if not s:
            return None
        neg = s.startswith("-") or (s.startswith("(") and s.endswith(")"))
        s2 = s.strip("()-")
        try:
            n = float(s2)
        except ValueError:
            return None
        return -n if neg else n
    return None


def row_text(cells):
    return " ".join(str(c) for c in cells if c is not None).strip()


STD_REF = re.compile(r"^(?:TAS|TFRS|IFRS|TIS)\s*[\d]")


def label_of(cells):
    """First text cell = row label. Labels may sit in col0 or be indented
    (e.g. section totals at col4); note refs are numeric or '22, 29'-style
    and always come AFTER the label, so first Thai-text cell wins.
    Accounting-standard references ("TAS 1.82.1", "TFRS 7.23.3") are
    annotations, not labels — skipped (MTC finance-co layout)."""
    for c in cells:
        if c is None:
            continue
        if isinstance(c, str):
            s = c.strip()
            if s and re.search(r"[ก-๙A-Za-z]", s):
                if STD_REF.match(s):
                    continue
                return s
        elif not isinstance(c, (int, float)):
            s = str(c).strip()
            if s and re.search(r"[ก-๙A-Za-z]", s):
                if STD_REF.match(s):
                    continue
                return s
    return ""


def find_metric(rows, pred):
    """rows = list of cell-lists; return (row_idx, cells)."""
    for i, cells in enumerate(rows):
        label = label_of(cells)
        if label and pred(label):
            return i, cells
    return None, None


def nums_after(cells, start=1):
    out = []
    for j in range(start, len(cells)):
        n = to_num(cells[j])
        if n is not None:
            out.append((j, n))
    return out


FOREIGN_CUR = ("เหรียญสหรัฐ", "ดอลลาร์", "USD", "ยูโร", "EUR", "เยน", "JPY",
               "ปอนด์", "GBP", "สิงคโปร์", "SGD")
FOREIGN_CODES = ("USD", "EUR", "JPY", "GBP", "SGD", "CNY", "HKD")
# bare unit cells — some filers write just "พันบาท" with no "หน่วย:" prefix
UNIT_WORD = re.compile(
    r"^(พันล้านบาท|ล้านบาท|หมื่นล้านบาท|พันบาท|หมื่นบาท|แสนบาท|บาท|"
    r"พันเหรียญสหรัฐ|เหรียญสหรัฐ|ดอลลาร์สหรัฐ|ดอลลาร์|USD|EUR|JPY|GBP|SGD)$")


def unit_mult_text(t):
    for k, m in sorted(UNIT_MULT.items(), key=lambda x: -len(x[0])):
        if k in t:
            return m
    return 1


def cell_unit(c):
    """(currency, mult) if cell text is a unit label, else None.
    Accepts 'หน่วย: พันบาท' forms and bare 'พันบาท'/'USD' cells."""
    if c is None:
        return None
    s = str(c).strip()
    # "หน่วย: ..." labels are specific enough to accept at any length
    # (e.g. "(หน่วย: พันบาท ยกเว้นกำไรต่อหุ้นแสดงเป็นบาท)")
    if "หน่วย" in s:
        cur = ("FOREIGN" if any(k in s for k in FOREIGN_CUR)
               or s.upper() in FOREIGN_CODES else "THB")
        return cur, unit_mult_text(s)
    if len(s) > 40:
        return None
    # filers wrap units in parens/brackets: "(พันบาท)", "[บาท]"
    s_unit = s.strip("()[]{} ")
    if not UNIT_WORD.fullmatch(s_unit):
        return None
    cur = ("FOREIGN" if any(k in s for k in FOREIGN_CUR)
           or s_unit.upper() in FOREIGN_CODES else "THB")
    return cur, unit_mult_text(s_unit)


def currency_groups(rows):
    """Parse unit-label cells in the header zone ->
    [(label_col, currency, mult)]. A label covers columns from its own
    index until the next label. currency: THB | FOREIGN."""
    groups = []
    for cells in rows[:12]:
        for j, c in enumerate(cells):
            u = cell_unit(c)
            if u:
                groups.append((j, u[0], u[1]))
    groups.sort()
    return groups


def col_currency(col, groups):
    """Currency+mult of the group owning column `col` (nearest label <= col)."""
    best = None
    for j, cur, m in groups:
        if j <= col:
            best = (cur, m)
        else:
            break
    return best or ("THB", 1)


def pick_col(rows, ncols):
    """Choose (col, mult) for consolidated-current-period THB column."""
    groups = currency_groups(rows)
    has_foreign = any(g[1] == "FOREIGN" for g in groups)
    # foreign-currency-only sheet: skip rather than emit wrong-unit values
    if groups and has_foreign and not any(g[1] == "THB" for g in groups):
        return None, None

    def ok_col(j):
        if has_foreign and groups:
            cur, _ = col_currency(j, groups)
            return cur == "THB"
        return True

    def score_col(j):
        return j if ok_col(j) else None

    def grp_mult(j):
        if not groups:
            return None
        # a lone THB label describes the whole sheet even when it sits
        # to the right of the data columns (BH/CPF/BDMS layout)
        if all(g[1] == "THB" for g in groups):
            return next(m for _j, _c, m in groups)
        cur, m = col_currency(j, groups)
        return m if cur == "THB" else None

    # 1) first year-header cell on a THB column — the cell must BE a
    #    year ("2569", "2569.0", "พ.ศ. 2569"), not merely contain one.
    #    Year headers sit exactly on data columns; consolidated groups
    #    are conventionally listed first (current period, then prior).
    YR = re.compile(r"(?:พ\.?\s*ศ\.?\s*)?(?:25|26)\d\d(?:\.0+)?")

    def big_count(col, lo=5, hi=140):
        """Data-value density probe: count cells holding numbers >=1000
        (post-unit money values). Note-ref columns hold only small
        ints and score ~0."""
        n = 0
        for cells in rows[lo:hi]:
            if col >= len(cells):
                continue
            v = to_num(cells[col])
            if v is not None and abs(v) >= 1000:
                n += 1
        return n

    def realign(j):
        """Some sheets (e.g. MTC finance-co layout) put the year header
        one column LEFT of the data: an extra note-ref column sits
        between label and values with no header slot. If col j is all
        small ints while j+1 is dense with large values, data lives at
        j+1."""
        if big_count(j) == 0 and big_count(j + 1) >= 5:
            return j + 1
        return j

    for cells in rows[:15]:
        for j, c in enumerate(cells):
            if j < 2 or c is None:
                continue
            if YR.fullmatch(str(c).strip()):
                jj = score_col(j)
                if jj is not None:
                    rj = realign(jj)
                    return rj, grp_mult(rj)
    # 2) cell containing a consolidated marker (data cols start >=2;
    #    col0/1 are label + note-ref). Fallback for sheets without
    #    year-header rows — the marker can sit one col right of the
    #    data column on odd layouts, so prefer year headers when present.
    CONS = ("งบการเงินรวม", "ข้อมูลทางการเงินรวม", "การเงินรวมเสมือน",
            "consolidated")
    for cells in rows[:15]:
        for j, c in enumerate(cells):
            if j < 2 or c is None:
                continue
            if any(k in str(c) for k in CONS):
                jj = score_col(j)
                if jj is not None:
                    return jj, grp_mult(jj)
    # 3) leftmost dense numeric column on THB columns
    ncols = max((len(r) for r in rows), default=0)
    counts = [0] * ncols
    for cells in rows[5:80]:
        for j in range(2, min(len(cells), ncols)):
            if to_num(cells[j]) is not None and ok_col(j):
                counts[j] += 1
    if counts:
        mx = max(counts)
        if mx > 0:
            for j in range(2, ncols):
                if counts[j] >= max(3, mx * 0.5):
                    return j, grp_mult(j)
    # fallback: first numeric col
    for cells in rows[:30]:
        for j, n in nums_after(cells, 2):
            _, m = col_currency(j, groups) if groups else (None, None)
            return j, m
    return None, None


def value_at(cells, col):
    if col is None or col >= len(cells):
        return None
    n = to_num(cells[col])
    if n is not None:
        return n
    # merged/shifted: scan a small window right of col
    for j in range(col, min(col + 4, len(cells))):
        n = to_num(cells[j])
        if n is not None:
            return n
    return None


def units_mult(rows):
    for cells in rows[:12]:
        found = [cell_unit(c) for c in cells]
        found = [u for u in found if u]
        if found:
            for cur, m in found:
                if cur == "THB":
                    return m
            return found[0][1]
    return 1


def parse_period_title(rows):
    """Extract period label + end date from statement header rows.

    period: Q9<yr> (annual — SET API convention) | 9M<yr> | 6M<yr> |
    Q<n><yr> (n = quarter of END month). Balance sheets titled
    "ณ วันที่ ..." (as-of) return period=None — the caller inherits the
    period from a sibling income/cash-flow sheet.
    """
    text = " ".join(row_text(c) for c in rows[:10])
    # day + month, optional era marker (พ.ศ./ปี), optional year — some
    # filers put the year headers on a separate row (e.g. KBANK)
    m = re.search(r"(\d{1,2})\s+(%s)\s*(?:พ\.?\s*ศ\.?\s*|ปี\s*)?(25\d\d|26\d\d)?" %
                  "|".join(TH_MONTH), text)
    if not m:
        return None, None
    day, mon = int(m.group(1)), TH_MONTH[m.group(2)]
    yr = m.group(3)
    if yr is None:
        ym = re.search(r"(25|26)\d\d", text)
        if not ym:
            return None, None
        yr = ym.group(0)
    be_year = int(yr) - 543
    end = "%04d-%02d-%02d" % (be_year, mon, day)
    if "ณ วันที่" in text[:m.start() + 30]:
        return None, end
    # period phrase sits before "สิ้นสุดวันที่" which precedes the date
    head = text[max(0, m.start() - 100):m.start()]
    qm = re.search(r"(\d+)\s*เดือน", head)
    n = int(qm.group(1)) if qm else 0
    if not n:
        for w, k in (("เก้าเดือน", 9), ("หกเดือน", 6), ("สามเดือน", 3),
                     ("สิบสองเดือน", 12), ("ปี", 12)):
            if w in head:
                n = k
                break
    if not n and "ตั้งแต่วันที่" in head:
        # "สำหรับรอบระยะเวลาตั้งแต่วันที่ <d> <month> ... สิ้นสุดวันที่ ..."
        sm = re.search(r"ตั้งแต่วันที่\s*(\d{1,2})\s+(%s)" %
                       "|".join(TH_MONTH), head)
        if sm:
            m1 = TH_MONTH[sm.group(2)]
            n = ((mon - m1) % 12) + 1
    if n >= 12 or n == 0 or "ปีสิ้นสุด" in head:
        return "Q9%d" % be_year, end
    if n == 9:
        return "9M%d" % be_year, end
    if n == 6:
        return "6M%d" % be_year, end
    if n == 3:
        q = (mon + 2) // 3  # quarter of the END month
        return "Q%d%d" % (q, be_year), end
    return "Q9%d" % be_year, end


# ---- metric predicates (label = first cell text, stripped) ----
def p_revenue(label):
    l = label.strip()
    return (l.startswith("รวมรายได้") or l.startswith("รายได้จากการขาย")
            or l.startswith("รายได้จากสัญญา") or l.startswith("รายได้รวม")
            or l.startswith("รายได้จากการก่อสร้าง")
            or l.startswith("รายได้จากการให้บริการ"))


# component revenue lines that must not win over the total-revenue line
REV_COMPONENT = ("อุปกรณ์", "สินค้า", "ดอกเบี้ย", "ค่าเช่า", "ค่าธรรมเนียม",
                 "รายได้อื่น", "อื่น")


def rev_tier(label):
    """0 = explicit total, 1 = generic revenue-from-sales total,
    2 = component/other — lower wins."""
    l = label.strip()
    # "รวมรายได้อื่น" = total OTHER income — a component, not grand total
    if l.startswith("รวมรายได้") and "อื่น" not in l:
        return 0
    if l.startswith("รายได้รวม"):
        return 0
    if (l.startswith("รายได้จากการขาย") or l.startswith("รายได้จากสัญญา")
            or l.startswith("รายได้จากการก่อสร้าง")
            or l.startswith("รายได้จากการให้บริการ")):
        return 2 if any(x in l for x in REV_COMPONENT) else 1
    return 2


def p_net_profit(label):
    l = label.replace(" ", "")
    bad = ["ต่อหุ้น", "ก่อน", "เบื้องต้น", "อัตราแลกเปลี่ยน", "เงินปันผล",
           "เงินลงทุน", "เครื่องมือ", "จำหน่าย", "ดำเนินงาน", "เบ็ดเสร็จ",
           "อื่น", "ขั้นต้น", "กิจกรรม", "ส่วนได้เสีย", "ร่วมค้า", "ส่วนแบ่ง",
           "สะสม"]
    if any(b in l for b in bad):
        return False
    # component gain/loss lines: "กำไรจาก..."/"ขาดทุนจาก..." = gain or
    # loss FROM something (FX, derivatives, investments) — not net income
    if re.search(r"(?:กำไร|ขาดทุน)(?:\(ขาดทุน\)|\(กำไร\))?จาก", l):
        return False
    # net income for the period (Thai GAAP headline line)
    if re.search(r"(?:กำไร(?:\(ขาดทุน\))?|ขาดทุน)สำหรับ(?:ปี|งวด|รอบระยะเวลา)$", l):
        return True
    return "สุทธิ" in l and ("กำไร" in l or l.startswith("ขาดทุน"))


def p_eps(label):
    l = label.replace(" ", "")
    return "ต่อหุ้น" in l and ("สุทธิ" in l or "กำไร" in l or "ขาดทุน" in l)


def p_total_assets(label):
    l = label.strip()
    return l in ("รวมสินทรัพย์", "สินทรัพย์รวม", "รวมสินทรัพย์ทั้งสิ้น")


def p_total_liab(label):
    l = label.strip()
    return l in ("รวมหนี้สิน", "หนี้สินรวม")


def p_equity(label):
    l = label.replace(" ", "")
    if "ส่วนของผู้ถือหุ้น" not in l and "ส่วนของเจ้าของ" not in l:
        return False
    if "ส่วนน้อย" in l or "non-controlling" in l.lower():
        return False
    # totals only — exclude component rows (องค์ประกอบอื่น, ส่วนเกินทุน,
    # กำไรสะสม, หุ้นทุน, องค์ประกอบอื่นของส่วนของผู้ถือหุ้น ...)
    bad = ["องค์ประกอบ", "ส่วนเกิน", "กำไรสะสม", "ขาดทุนสะสม", "หุ้นทุน",
           "หุ้นที่ถือ", "องค์ประกอบอื่น", "ทุนสำรอง", "สำรอง"]
    if any(b in l for b in bad):
        return False
    # total rows are "รวม..." or a bare "ส่วนของผู้ถือหุ้น" section total
    return l.startswith("รวม") or l in ("ส่วนของผู้ถือหุ้น", "ส่วนของเจ้าของ",
                                      "ส่วนของผู้ถือหุ้นและส่วนได้เสียที่ไม่มีสิทธิในส่วนทุน")


def p_minority(label):
    l = label.replace(" ", "")
    return ("ส่วนของผู้ถือหุ้นส่วนน้อย" in l) or \
           ("ส่วนน้อย" in l and "ส่วนของ" in l)


def p_ocf(label):
    l = label.replace(" ", "")
    return "กิจกรรมดำเนินงาน" in l and "สุทธิ" in l


METRICS = [
    ("income_statement", "total_revenue", p_revenue),
    ("income_statement", "net_profit_parent", p_net_profit),
    ("income_statement", "eps", p_eps),
    ("balance_sheet", "total_assets", p_total_assets),
    ("balance_sheet", "total_liabilities", p_total_liab),
    ("balance_sheet", "equity_parent", p_equity),
    ("balance_sheet", "minority_interest", p_minority),
    ("cash_flow", "ocf", p_ocf),
]


def find_all_metrics(rows, pred):
    out = []
    for i, cells in enumerate(rows):
        label = label_of(cells)
        if label and pred(label):
            out.append((i, label, cells))
    return out


def note_cols(rows, data_col):
    """Detect note-reference columns: dense small integers in the label
    zone (left of the data columns). Note refs (e.g. MTC's '7' beside
    รวมรายได้) appear on a large fraction of labeled rows; genuine
    values like EPS appear on 1-2 rows and never reach the threshold."""
    limit = data_col if data_col is not None else 8
    counts, labeled = {}, 0
    for cells in rows:
        if not label_of(cells):
            continue
        labeled += 1
        for j in range(0, min(limit, len(cells))):
            n = to_num(cells[j])
            if n is not None and float(n).is_integer() and 0 < abs(n) < 1000:
                counts[j] = counts.get(j, 0) + 1
    if not labeled:
        return frozenset()
    return frozenset(j for j, c in counts.items()
                     if c > max(5, labeled * 0.2))


def val_for_row(cells, col, skip=frozenset(), is_eps=False):
    v = value_at(cells, col)
    if v is None:
        # fallback: scan the label..data zone, skipping detected
        # note-reference columns. For money metrics also reject bare
        # positive integers <1000 — the note-ref signature (a real
        # SET50 line item is never that small after units_mult); EPS
        # legitimately is small, so it keeps them.
        end = min(len(cells), (col if col is not None else 8) + 6)
        for j in range(2, end):
            if j in skip:
                continue
            n = to_num(cells[j])
            if n is None:
                continue
            if not is_eps and float(n).is_integer() and 0 < n < 1000:
                continue
            return n
    return v


def extract_statement(rows, stmt, mult):
    """Return (metric->value dict, effective_mult). First candidate row
    yielding a number wins; parent-attributable lines preferred."""
    col, cmult = pick_col(rows, max(len(r) for r in rows) if rows else 0)
    if col is None:
        return {}, None
    m = cmult if cmult is not None else mult
    skip = note_cols(rows, col)
    out = {}
    for _stmt, field, pred in [m for m in METRICS if m[0] == stmt]:
        cands = find_all_metrics(rows, pred)
        if field == "total_revenue":
            # total-revenue line beats component lines (e.g. ADVANC's
            # "รายได้จากการขาย" device sales vs "รวมรายได้")
            cands.sort(key=lambda c: rev_tier(c[1]))
        if field in ("equity_parent", "net_profit_parent"):
            # parent-attributable first, then total-incl-minority
            cands.sort(key=lambda c: 0 if any(k in c[1] for k in
                           ("บริษัทใหญ่", "บริษัทมารดา", "บริษัทแม่",
                            "ส่วนของบริษัท")) else 1)
        if field == "eps":
            # prefer basic EPS over diluted/section headers
            cands.sort(key=lambda c: 0 if "ขั้นพื้นฐาน" in c[1] else 1)
        for _, _lab, cells in cands:
            v = val_for_row(cells, col, skip, is_eps=(field == "eps"))
            if v is not None:
                out[field] = v * (1 if field == "eps" else m)
                break
    return out, m


def sheet_rows_xlsx(xfp):
    import openpyxl
    wb = openpyxl.load_workbook(xfp, read_only=True, data_only=True)
    for sn in wb.sheetnames:
        ws = wb[sn]
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        yield sn, rows
    wb.close()


def sheet_rows_xls(xfp):
    import xlrd
    wb = xlrd.open_workbook(xfp)
    for sn in wb.sheet_names():
        sh = wb.sheet_by_name(sn)
        rows = [[sh.cell_value(r, c) for c in range(sh.ncols)]
                for r in range(sh.nrows)]
        yield sn, rows


def classify_sheet(rows):
    head = " ".join(row_text(c) for c in rows[:8])
    for stmt, keys in STMT_KEY.items():
        if any(k in head for k in keys):
            return stmt
    return None


def load_url_period_map():
    """zip basename -> {ticker,period,endDate,statement} from API downloadUrls."""
    m = {}
    for fp in glob.glob(os.path.join(API, "*", "*.json")):
        t = fp.split(os.sep)[-2]
        try:
            d = json.load(open(fp))
        except Exception:
            continue
        data = d.get("data", d) if isinstance(d, dict) else d
        items = data if isinstance(data, list) else [data]
        for f in items:
            if not isinstance(f, dict):
                continue
            u = f.get("downloadUrl")
            if not u:
                continue
            base = os.path.basename(u.split("?")[0])
            q, y = f.get("quarter"), f.get("year")
            period = ("%s%d" % (q, y)) if q and y else None
            stmt = {"factsheet_fin_is": "income_statement",
                    "factsheet_fin_bs": "balance_sheet",
                    "factsheet_fin_cf": "cash_flow"}.get(
                        os.path.basename(fp)[:-5])
            # income/balance/cashflow share the same zip -> keep first stmt
            # but merge period info regardless
            if base not in m:
                m[base] = {"ticker": t, "period": period,
                           "endDate": (f.get("endDate") or "")[:10] or None,
                           "statement": stmt}
            else:
                if period and not m[base].get("period"):
                    m[base]["period"] = period
                if stmt and not m[base].get("statement"):
                    m[base]["statement"] = stmt
    return m


SEC_TITLE = (
    ("income_statement", ("งบกำไรขาดทุน",)),
    ("balance_sheet", ("งบฐานะการเงิน", "งบแสดงฐานะการเงิน")),
    ("cash_flow", ("งบกระแสเงินสด",)),
)


def section_rows(rows):
    """Split a sheet's rows into statement sections at title rows
    ("งบกำไรขาดทุน...", "งบฐานะการเงิน...", "งบกระแสเงินสด...").
    Yields (stmt|None, section_rows); sheets with no detected title
    yield one (None, whole-sheet) section so classify_sheet still applies."""
    bounds = []
    for i, cells in enumerate(rows):
        lab = (label_of(cells) or "").strip()
        for stmt, keys in SEC_TITLE:
            if lab.startswith(keys):
                bounds.append((i, stmt))
                break
    if not bounds:
        return [(None, rows)]
    out = []
    for k, (i, stmt) in enumerate(bounds):
        e = bounds[k + 1][0] if k + 1 < len(bounds) else len(rows)
        out.append((stmt, rows[i:e]))
    return out


def iter_zip_statements(zfp):
    """Yield (stmt, rows) for each statement sheet in the filing workbook."""
    tmp = tempfile.mkdtemp()
    try:
        with zipfile.ZipFile(zfp) as z:
            names = [n for n in z.namelist()
                     if "FINANCIAL_STATEMENTS" in n.upper()]
            if not names:
                return
            z.extract(names[0], tmp)
        xfp = os.path.join(tmp, names[0])
        sheets = None
        try:
            sheets = list(sheet_rows_xlsx(xfp))
        except Exception:
            try:
                sheets = list(sheet_rows_xls(xfp))
            except Exception:
                # SET filings sometimes ship xlsx content misnamed .XLS:
                # openpyxl rejects on extension, xlrd rejects on content.
                # Sniff the PK zip magic and retry through the xlsx path.
                try:
                    with open(xfp, "rb") as fh:
                        if fh.read(2) == b"PK":
                            xfp2 = xfp + ".xlsx"
                            shutil.copyfile(xfp, xfp2)
                            sheets = list(sheet_rows_xlsx(xfp2))
                except Exception:
                    pass
        if sheets is None:
            return
        # group sheets by statement type — but first split each sheet
        # into statement SECTIONS: combined workbooks (e.g. BH "PL&CF")
        # stack Q3 + 9M income statements and cash-flow sections in one
        # sheet, each with its own title + period header
        by_stmt = {}
        for sn, rows in sheets:
            for stmt, sec in section_rows(rows):
                s = stmt or classify_sheet(sec)
                if s:
                    by_stmt.setdefault(s, []).append((sn, sec))
        for stmt, cand in by_stmt.items():
            yield stmt, cand
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


CONS_MARK = ("งบการเงินรวม", "ข้อมูลทางการเงินรวม",
             "การเงินรวมเสมือน", "consolidated")


def score_sheet(rows, want_period, want_end):
    period, end = parse_period_title(rows)
    score = 0
    if want_period and period == want_period:
        score += 2
    if want_end and end == want_end:
        score += 2
    if period:
        score += 1
    head = " ".join(row_text(c) for c in rows[:15])
    if any(k in head for k in CONS_MARK):
        score += 1
    return score


def pick_best_group(cand, want_period, want_end):
    """Group candidate sheets by parsed (period, end); return the members
    of the best-scoring group sorted by score desc. Split statements
    (e.g. PTT BS-Asset/Liability/Equity) share one period key, so their
    fields merge; Conso/Co variants of the same period also merge with
    the consolidated sheet winning per-field."""
    groups = {}
    for sn, rows in cand:
        groups.setdefault(parse_period_title(rows), []).append((sn, rows))
    best_key, best_score = None, -1
    for key, members in groups.items():
        sc = max(score_sheet(r, want_period, want_end)
                 for _sn, r in members)
        if sc > best_score:
            best_key, best_score = key, sc
    members = sorted(groups[best_key],
                     key=lambda sr: -score_sheet(sr[1], want_period,
                                                 want_end))
    return members


def parse_zip_rows(zfp, ticker, want_period=None, want_end=None):
    """Parse one filing zip -> list of panel row dicts (one per
    statement/period-group). Shared by main() and check_xlsx_panel.py
    so the QC gate exercises the exact production path."""
    pending = []
    for stmt, cand in iter_zip_statements(zfp):
        members = pick_best_group(cand, want_period, want_end)
        nfields = len([m for m in METRICS if m[0] == stmt])
        vals_all, eff_mult = {}, None
        sn = period = end = None
        for msn, rows in members:
            mult = units_mult(rows)
            vals, mm = extract_statement(rows, stmt, mult)
            for k, v in vals.items():
                vals_all.setdefault(k, v)
            if eff_mult is None:
                eff_mult = mm
            if sn is None:
                sn, period, end = msn, *parse_period_title(rows)
            if len(vals_all) >= nfields:
                break
        if not vals_all:
            continue
        if want_period:
            period = want_period
        if want_end:
            end = want_end
        row = {"ticker": ticker, "kind": "xlsx_fs",
               "statement": stmt, "period": period,
               "endDate": end, "sheet": sn,
               "source_zip": os.path.basename(zfp),
               "units_mult": eff_mult,
               "period_src": "api" if want_period else "header"}
        row.update(vals_all)
        pending.append(row)
    # balance sheets titled "ณ วันที่" carry no period word —
    # inherit from income/cash-flow sibling in the same filing
    known = next((r["period"] for r in pending
                  if r["period"] and r["statement"] != "balance_sheet"), None)
    for r in pending:
        if r["statement"] == "balance_sheet" and not r["period"]:
            r["period"] = known
            r["period_src"] = "sibling"
    return pending


def main():
    urlmap = load_url_period_map()
    done = set()
    if os.path.exists(DONE):
        done = set(open(DONE).read().split())
    out = open(OUT, "a")
    dfd = open(DONE, "a")
    stats = {"zips": 0, "rows": 0, "skipped": 0, "no_xlsx": 0, "errors": 0}
    for tdir in sorted(os.listdir(FILINGS)):
        tpath = os.path.join(FILINGS, tdir)
        if not os.path.isdir(tpath):
            continue
        for zf in sorted(os.listdir(tpath)):
            if not zf.endswith(".zip"):
                continue
            zfp = os.path.join(tpath, zf)
            if zfp in done:
                stats["skipped"] += 1
                continue
            stats["zips"] += 1
            info = urlmap.get(zf) or {}
            want_period = info.get("period")
            want_end = info.get("endDate")
            try:
                pending = parse_zip_rows(zfp, tdir, want_period, want_end)
                for r in pending:
                    out.write(json.dumps(r, ensure_ascii=False) + "\n")
                    stats["rows"] += 1
                if not pending:
                    stats["no_xlsx"] += 1
                dfd.write(zfp + "\n")
                dfd.flush()
            except Exception as e:
                stats["errors"] += 1
                print("ERR %s/%s: %s" % (tdir, zf, str(e)[:100]), flush=True)
                dfd.write(zfp + "\n")
                dfd.flush()
            if stats["zips"] % 25 == 0:
                print("progress", stats, flush=True)
    out.close(); dfd.close()
    print("DONE", json.dumps(stats), flush=True)


if __name__ == "__main__":
    main()
