#!/usr/bin/env python3
"""Parse SET index-review files into per-index rosters (OPS-2289).

Input:  data/set_index_reviews/files/*  — the semi-annual SET50/SET100
        constituent review documents linked from
        https://www.set.or.th/en/market/information/securities-list/constituents-list-set50-set100
        (PDFs 2015+, legacy .xls 2005-2014; see fetch_set_index_reviews.py).

Output: data/set_index_reviews/rosters.jsonl — one JSON record per
        (file, index):

  {"file": "SET50_100_H2_2026.pdf", "index": "SET50",
   "period_start": "2026-07-01", "period_end": "2026-12-31",
   "published": "2026-06-17", "symbols": ["ADVANC", ...],
   "format": "pdf-new", "notes": "..."}

Period = the document's own "For calculating the index during X - Y"
line — that IS the effective window (e.g. H1-2024 starts Jan 2, the
first trading day). `published` = "Published on"/"Update on" date —
when the roster became public knowledge (PIT knowability bound for
mid-period revised files).

Revised/updated files (H1_2015-Update-HEMRAJ-Out, *_revised, *_revise,
*_v2, *_V2, *_PSH, *_Merger, UpdateSET50_100_H2_2011, H1_2010b) are
full rosters republished for the SAME period with a later `published`
date — build_set_constituents_pit.py resolves them into spells by
"latest published <= t".

Formats handled:
  pdf-old  2015-2023 "SET50 & SET100 INDEX CONSTITUENTS (Published on
           ...)" — two-column numbered roster, reserve list + inline
           Inclusion/Exclusion notes (ignored: not members).
  pdf-new  2024+ "SET50 / SET50FF Index Constituents" — single column,
           numbered Inclusion/Exclusion/Reserve tables after the roster
           (deduped by roster number).
  xls      2005-2014 — EN or TH sheets per index; symbol column
           auto-detected; H1-2014 is a single combined sheet with a
           SET50/SET100 membership-flag column.

Run from experiments/gold-thb-usd-causality/:
  python3 live/parse_set_index_reviews.py [--files DIR] [--out FILE]
"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ROOT / "data" / "set_index_reviews" / "files"
OUT = ROOT / "data" / "set_index_reviews" / "rosters.jsonl"

EN_MONTH = {m: i + 1 for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july",
     "august", "september", "october", "november", "december"])}
EN_MONTH.update({m[:3]: i + 1 for i, (m, i) in
                 enumerate((m, i) for i, m in
                           enumerate(["january", "february", "march",
                                      "april", "may", "june", "july",
                                      "august", "september", "october",
                                      "november", "december"]))})
EN_MONTH.update({"jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6,
                 "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10,
                 "nov": 11, "dec": 12})
TH_MON = {"ม.ค.": 1, "ก.พ.": 2, "มี.ค.": 3, "เม.ย.": 4, "พ.ค.": 5,
          "มิ.ย.": 6, "ก.ค.": 7, "ส.ค.": 8, "ก.ย.": 9, "ต.ค.": 10,
          "พ.ย.": 11, "ธ.ค.": 12}

SYM_RE = re.compile(r"^[A-Z][A-Z0-9.&-]{0,11}\*?$")
# roster row: <int> <symbol>  (allow * footnote on either)
ROW_RE = re.compile(r"(?<![\d.])(\d{1,3})\*?\s+([A-Z][A-Z0-9.&-]{0,11})\*?"
                    r"(?=\s|$)")
PERIOD_EN = re.compile(
    r"for calculating the index during\s+"
    r"([A-Za-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})?\s*"
    r"[-–—]+\s*([A-Za-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})",
    re.I)
PERIOD_EN2 = re.compile(
    r"for calculating the index during\s+"
    r"([A-Za-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?\s*[-–—]+\s*"
    r"([A-Za-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})",
    re.I)
PUB_EN = re.compile(r"(?:Published on|Update on|Updated on)\s+"
                    r"([A-Za-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+"
                    r"(\d{4})", re.I)
PERIOD_TH = re.compile(
    r"(?:ระหว่าง|เป็นต้นไปถึง|ถึง)\s*(\d{1,2})\s*([^\d]{2,12}?)\s*"
    r"(\d{4})\s*(?:-|–|ถึง|\.{3})\s*(\d{1,2})\s*([^\d]{2,12}?)\s*(\d{4})")
PUB_TH = re.compile(r"ประกาศ\s*ณ\s*วันที่\s*(\d{1,2})\s+([^\d]{2,12}?)\s*"
                    r"(\d{4})")

EXPECTED = {"SET50": 50, "SET100": 100}


def norm_sym(s):
    return s.rstrip("*").strip()


def parse_period_en(text):
    """Return (start_iso, end_iso) or None."""
    for rx in (PERIOD_EN, PERIOD_EN2):
        for m in rx.finditer(text):
            g = m.groups()
            try:
                if len(g) == 6:
                    m1, d1, y1, m2, d2, y2 = g
                    y1 = int(y1) if y1 else int(g[5])
                    mo1, mo2 = EN_MONTH[m1.lower().rstrip(".")], \
                        EN_MONTH[m2.lower().rstrip(".")]
                    return (f"{y1:04d}-{mo1:02d}-{int(d1):02d}",
                            f"{int(g[5]):04d}-{mo2:02d}-{int(d2):02d}")
                m1, d1, m2, d2, y2 = g
                mo1, mo2 = EN_MONTH[m1.lower().rstrip(".")], \
                    EN_MONTH[m2.lower().rstrip(".")]
                return (f"{int(y2):04d}-{mo1:02d}-{int(d1):02d}",
                        f"{int(y2):04d}-{mo2:02d}-{int(d2):02d}")
            except (KeyError, ValueError):
                continue
    return None


def parse_published(text):
    for rx, conv in ((PUB_EN, lambda g: g), (PUB_TH, None)):
        for m in rx.finditer(text):
            g = m.groups()
            try:
                if rx is PUB_EN:
                    mon = EN_MONTH[g[0].lower().rstrip(".")]
                    return f"{int(g[2]):04d}-{mon:02d}-{int(g[1]):02d}"
                # Thai: day, month-name, BE year
                mon = TH_MON.get(g[1].strip())
                if mon:
                    return f"{int(g[2]) - 543:04d}-{mon:02d}-{int(g[0]):02d}"
            except (KeyError, ValueError):
                continue
    return None


def parse_period_th(text):
    m = PERIOD_TH.search(text)
    if not m:
        return None
    d1, m1, y1, d2, m2, y2 = m.groups()
    mo1, mo2 = TH_MON.get(m1.strip()), TH_MON.get(m2.strip())
    if not (mo1 and mo2):
        return None
    return (f"{int(y1) - 543:04d}-{mo1:02d}-{int(d1):02d}",
            f"{int(y2) - 543:04d}-{mo2:02d}-{int(d2):02d}")


# ---------------- PDF ----------------

def pdf_visual_rows(path):
    """pdftotext -tsv -> [(page, top, text)] visual rows.

    Words are clustered into rows by `top` across the whole page —
    poppler emits a multi-line cell's words on separate TSV lines, so
    sequential merging splits same-row words. Within a row, words are
    ordered by `left` so two-column layouts stay readable."""
    with tempfile.NamedTemporaryFile(suffix=".tsv", delete=False) as tf:
        tsv = tf.name
    subprocess.run(["pdftotext", "-tsv", str(path), tsv],
                   check=True, capture_output=True)
    by_page = {}
    with open(tsv, encoding="utf-8", errors="replace") as f:
        f.readline()
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) < 12 or p[0] != "5":
                continue
            try:
                page, top, left = int(p[1]), float(p[7]), float(p[6])
            except ValueError:
                continue
            by_page.setdefault(page, []).append((top, left, p[11]))
    rows = []
    for page in sorted(by_page):
        words = sorted(by_page[page])
        band = None
        for top, left, text in words:
            if band is None or abs(top - band[0]) > 2.0:
                if band:
                    rows.append((page, band[0],
                                 " ".join(t for _, t in
                                          sorted(band[1]))))
                band = [top, [(left, text)]]
            else:
                band[1].append((left, text))
        if band:
            rows.append((page, band[0],
                         " ".join(t for _, t in sorted(band[1]))))
    return rows


def is_set100_header(text):
    t = text.upper()
    if "CONSTITUENT" not in t:
        return False
    if not re.search(r"SET100", t):
        return False
    # doc title "SET50 & SET100 INDEX CONSTITUENTS" is not a section head
    if re.search(r"SET50\s*(&|AND)\s*SET100", t):
        return False
    return True


def is_set50_header(text):
    t = text.upper()
    if "CONSTITUENT" not in t:
        return False
    if not re.search(r"SET50", t):
        return False
    if is_set100_header(text):
        return False
    return True


def parse_pdf(path):
    """Return {index: {symbols, period, published}}."""
    rows = pdf_visual_rows(path)
    full = "\n".join(t for _, _, t in rows)
    period = parse_period_en(full)
    published = parse_published(full)
    out = {}
    cur = None
    for _pg, _top, text in rows:
        if is_set100_header(text):
            cur = "SET100"
            continue
        if is_set50_header(text):
            cur = "SET50"
            continue
        if cur is None or cur in out and \
                len(out[cur]["symbols"]) >= EXPECTED[cur]:
            continue
        # roster row: contains <int> <symbol> pairs
        for m in ROW_RE.finditer(text):
            num, sym = int(m.group(1)), norm_sym(m.group(2))
            if not SYM_RE.match(sym) or num < 1 or num > 120:
                continue
            ent = out.setdefault(cur, {"symbols": {}})
            # first occurrence of each roster number wins (reserve /
            # inclusion / exclusion tables reuse small numbers later)
            if num not in ent["symbols"]:
                ent["symbols"][num] = sym
    res = {}
    for idx, ent in out.items():
        syms = ent["symbols"]
        res[idx] = {"symbols": [syms[k] for k in sorted(syms)],
                    "period": period, "published": published}
    return res, period, published


# ---------------- XLS ----------------

def xls_symbol_col(sheet, nrows):
    """Auto-detect the symbol column.

    Preferred: column with the best SYM_RE hit-rate on rows whose
    first cell is numeric (numbered roster). Fallback for unnumbered
    sheets (2006-07 era): best hit-rate over all non-empty cells."""
    ncols = sheet.ncols

    def rate(c, need_num):
        hits = tot = 0
        for r in range(sheet.nrows):
            if need_num:
                try:
                    float(sheet.cell_value(r, 0))
                except (TypeError, ValueError):
                    continue
            v = str(sheet.cell_value(r, c)).strip()
            if not v:
                continue
            tot += 1
            if SYM_RE.match(v):
                hits += 1
        return hits / tot if tot else 0.0

    best, bestscore = None, 0.0
    for c in range(ncols):
        s = rate(c, True)
        if s > bestscore:
            best, bestscore = c, s
    if bestscore > 0.5:
        return best
    for c in range(ncols):
        s = rate(c, False)
        if s > bestscore:
            best, bestscore = c, s
    return best if bestscore > 0.5 else None


def xls_roster(sheet, symcol, expected=None):
    """Symbols in roster order. Numbered sheets key on col0; unnumbered
    sheets take every symbol-regex cell in the symbol column. Scanning
    stops at the 'Replacement list'/'Reserve' section marker. When the
    result exceeds `expected`, rows whose note column mentions a
    delisting (e.g. ATC/RRC -> PTTAR merger, H1-2008) are dropped
    first — they were already gone when the period began."""
    numbered = False
    n_num = 0
    for r in range(min(sheet.nrows, 140)):
        try:
            float(sheet.cell_value(r, 0))
            n_num += 1
        except (TypeError, ValueError):
            pass
    numbered = n_num > 5
    note_col = sheet.ncols - 1 if sheet.ncols >= 4 else None
    if note_col == symcol:
        note_col = None
    entries = []  # (num|None, sym, note)
    for r in range(sheet.nrows):
        head = " ".join(str(sheet.cell_value(r, c))
                        for c in range(min(2, sheet.ncols))).lower()
        if "replac" in head or "repalc" in head or "reserve" in head \
                or "สำรอง" in head:
            break
        note = str(sheet.cell_value(r, note_col)).strip() \
            if note_col is not None else ""
        if numbered:
            try:
                num = int(float(sheet.cell_value(r, 0)))
            except (TypeError, ValueError):
                continue
            v = str(sheet.cell_value(r, symcol)).strip()
            sym = norm_sym(v)
            if (SYM_RE.match(sym) or re.match(r"^\d{1,2}$", sym)) \
                    and 1 <= num <= 130:
                entries.append((num, sym, note))
        else:
            v = str(sheet.cell_value(r, symcol)).strip()
            sym = norm_sym(v)
            if SYM_RE.match(sym) or re.match(r"^\d{1,2}$", sym):
                entries.append((None, sym, note))
    if numbered:
        entries.sort(key=lambda e: e[0])
        seen = set()
        dedup = []
        for e in entries:
            if e[0] not in seen:
                seen.add(e[0])
                dedup.append(e)
        entries = dedup
    else:
        seen = set()
        dedup = []
        for e in entries:
            if e[1] not in seen:
                seen.add(e[1])
                dedup.append(e)
        entries = dedup
    if expected and len(entries) > expected:
        kept = [e for e in entries if "delist" not in e[2].lower()]
        if len(kept) <= len(entries):
            entries = kept
    return [e[1] for e in entries]


def parse_xls(path):
    import xlrd
    b = xlrd.open_workbook(str(path))
    full = "\n".join(str(s.cell_value(r, c))
                     for s in b.sheets() for r in range(s.nrows)
                     for c in range(s.ncols))
    period = parse_period_th(full) or parse_period_en(full)
    published = None
    m = PUB_TH.search(full)
    if m:
        mon = TH_MON.get(m.group(2).strip())
        if mon:
            published = f"{int(m.group(3)) - 543:04d}-{mon:02d}-" \
                        f"{int(m.group(1)):02d}"
    out = {}
    for s in b.sheets():
        name = s.name.upper()
        # combined membership-flag sheet (H1-2014): single sheet whose
        # rows carry 'SET50 & SET100' / 'SET100' flags
        flagcol = None
        for c in range(s.ncols):
            vals = {str(s.cell_value(r, c)).strip()
                    for r in range(min(s.nrows, 130))}
            if "SET50 & SET100" in vals or "SET50&SET100" in vals:
                flagcol = c
                break
        if flagcol is not None:
            symcol = xls_symbol_col(s, s.nrows)
            for idx in ("SET50", "SET100"):
                syms = []
                for r in range(s.nrows):
                    try:
                        num = int(float(s.cell_value(r, 0)))
                    except (TypeError, ValueError):
                        continue
                    flag = str(s.cell_value(r, flagcol)).strip()
                    v = ""
                    if symcol is not None:
                        cand = norm_sym(str(s.cell_value(r, symcol))
                                        .strip())
                        if SYM_RE.match(cand):
                            v = cand
                    else:
                        for c in range(s.ncols):
                            if c == flagcol:
                                continue
                            cand = norm_sym(str(s.cell_value(r, c))
                                            .strip())
                            if SYM_RE.match(cand):
                                v = cand
                                break
                    if not v:
                        continue
                    if idx == "SET50" and flag.startswith("SET50"):
                        syms.append((num, v))
                    elif idx == "SET100" and "SET100" in flag:
                        syms.append((num, v))
                out[idx] = {"symbols": [v for _, v in
                                        sorted(syms)],
                            "period": period, "published": published}
            continue
        is50 = bool(re.search(r"SET50", name)) and \
            not name.startswith("SUMMARY") and "SUM" not in name[:5]
        is100 = bool(re.search(r"SET100", name)) and \
            not name.startswith("SUMMARY") and "SUM" not in name[:5]
        if not (is50 or is100):
            continue
        symcol = xls_symbol_col(s, s.nrows)
        if symcol is None:
            continue
        idx = "SET50" if is50 and not is100 else \
            ("SET100" if is100 and not is50 else None)
        syms = xls_roster(s, symcol, EXPECTED.get(idx))
        if idx is None:
            # sheet named for both — prefer SET50 parse only once
            idx = "SET50" if "SET50" in out else "SET100"
        if idx in out and len(out[idx]["symbols"]) >= len(syms):
            continue
        out[idx] = {"symbols": syms, "period": period,
                    "published": published}
    return out, period, published


def main():
    args = sys.argv[1:]
    files = Path(args[args.index("--files") + 1]) if "--files" in args \
        else FILES
    out = Path(args[args.index("--out") + 1]) if "--out" in args else OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    n_bad = 0
    with out.open("w") as fo:
        for f in sorted(files.iterdir()):
            if f.name == "links.json" or f.suffix.lower() not in \
                    (".pdf", ".xls", ".xlsx"):
                continue
            try:
                if f.suffix.lower() == ".pdf":
                    res, period, pub = parse_pdf(f)
                    fmt = "pdf"
                else:
                    res, period, pub = parse_xls(f)
                    fmt = "xls"
            except Exception as e:  # noqa: BLE001
                print(f"!! {f.name}: {type(e).__name__} {e}")
                n_bad += 1
                continue
            for idx, ent in res.items():
                syms = ent["symbols"]
                exp = EXPECTED[idx]
                flag = "" if len(syms) == exp else \
                    f"COUNT-MISMATCH expected {exp}"
                if flag:
                    n_bad += 1
                rec = {"file": f.name, "index": idx, "format": fmt,
                       "period_start": (ent["period"] or (None, None))[0],
                       "period_end": (ent["period"] or (None, None))[1],
                       "published": ent["published"],
                       "symbols": syms, "note": flag}
                fo.write(json.dumps(rec, ensure_ascii=False) + "\n")
                print(f"{f.name:45s} {idx:6s} n={len(syms):3d} "
                      f"period={rec['period_start']}..{rec['period_end']} "
                      f"pub={rec['published']} {flag}")
    print(f"-> {out}  ({n_bad} flagged)")


if __name__ == "__main__":
    main()
