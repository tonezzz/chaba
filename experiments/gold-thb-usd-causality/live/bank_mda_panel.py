#!/usr/bin/env python3
"""Per-bank credit-detail panel from SET MD&A PDFs (pdftotext -layout).

Card per-bank-credit-detail-harvest-segment-l-657a13.

Input : data/set50_factsheets/mda_pdfs/<T>/*.txt  (pdftotext -layout output
        of the quarterly MD&A / คำอธิบายและการวิเคราะห์ของฝ่ายจัดการ PDFs)
        data/set50_factsheets/filing_urls_pre2023.jsonl (file_name ->
        filing_date; KBANK publishes a cover letter + the MD&A report per
        filing — the larger text per filing_date wins)
Output: data/set50_factsheets/mda_credit_panel.csv — one row per
        (ticker, quarter): NPL/coverage/stage ratios + sector loan
        balances (BBL) + business/retail split (KBANK).

Quarter is derived from the SET filing month (Feb->Q4 prev yr,
May->Q1, Aug->Q2, Nov->Q3) — deterministic and PIT-safe via the news
item's filing_date.

Thai-robust matching: labels compared on skeleton text (combining
marks stripped, ำ->า, whitespace removed); table rows are located
inside anchored blocks and numbers are taken after footnote refs
(/1, 7)) are stripped.

Usage (on tony-dell, from experiments/gold-thb-usd-causality/):
  python3 live/bank_mda_panel.py [--data data] [--out /tmp/mda_panel.csv]
"""
import csv
import json
import os
import re
import sys
from collections import defaultdict

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DATA = os.path.join(ROOT, "data", "set50_factsheets")
MDA = os.path.join(DATA, "mda_pdfs")
ENUM = os.path.join(DATA, "filing_urls_pre2023.jsonl")

# filing month -> (period-end month, year offset rule)
FILED_Q = {"02": (12, -1), "05": (3, 0), "08": (6, 0), "11": (9, 0)}

THAI_MARKS = re.compile(r"[\u0e31\u0e34-\u0e3a\u0e47-\u0e4e]")


def skeleton(s):
    """Aggressive Thai-skeleton for label matching: drop whitespace,
    zero-width, combining marks; map ำ->า so PDF glyph variants match."""
    s = re.sub(r"[\u200b\u200c\u200d\ufeff\s]", "", s)
    s = s.replace("ำ", "า")
    s = THAI_MARKS.sub("", s)
    return s


def clean_nums(line):
    """Strip footnote refs then extract (value, is_pct) tokens."""
    line = re.sub(r"/\d+", " ", line)      # '/1' style
    line = re.sub(r"\d+\)", " ", line)     # '7)' style
    out = []
    for m in re.finditer(r"\(?-?[\d,]+(?:\.\d+)?\)?%?", line):
        t = m.group(0)
        core = t.strip("()%").replace(",", "")
        try:
            v = float(core)
        except ValueError:
            continue
        neg = t.startswith("(") and t.rstrip("%").endswith(")")
        if neg:
            v = -v
        out.append((v, "%" in t))
    return out


def load_filed():
    m = {}
    if os.path.exists(ENUM):
        for line in open(ENUM):
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get("ticker") in ("BBL", "KBANK") and \
                    "ฝ่ายจัดการ" in (r.get("headline") or ""):
                m[(r["ticker"], r.get("file_name"))] = \
                    r.get("filing_date")
    return m


def quarter_from_filed(fd):
    try:
        y, m, _ = fd.split("-")
        pm, off = FILED_Q[m]
        yr = int(y) + off
        return f"{yr}Q{(pm - 1) // 3 + 1}", f"{yr}-{pm:02d}-" + \
            {3: "31", 6: "30", 9: "30", 12: "31"}[pm]
    except Exception:
        return None, None


def pick_docs():
    """-> {(ticker, filing_date): txt path}; largest txt per filing."""
    filed = load_filed()
    best = {}
    for t in ("BBL", "KBANK"):
        tdir = os.path.join(MDA, t)
        if not os.path.isdir(tdir):
            continue
        for fn in os.listdir(tdir):
            if not fn.endswith(".txt"):
                continue
            fd = filed.get((t, fn[:-4] + ".pdf"))
            if not fd:
                continue
            p = os.path.join(tdir, fn)
            sz = os.path.getsize(p)
            key = (t, fd)
            if key not in best or sz > best[key][1]:
                best[key] = (p, sz)
    return {k: v[0] for k, v in best.items()}


def bbl_parse(lines):
    rec = {}
    sk = [skeleton(x) for x in lines]
    # --- sector table ---
    # anchor: 'จาแนกตามประเภทธุรกิจ' line whose PREVIOUS skeleton line
    # carries 'เงินให้สินเชื่อ' (the pie-chart legend repeats the phrase
    # on one line and is rejected). Data rows follow within ~12 lines.
    for i, s in enumerate(sk):
        if A_BYTYPE not in s or i == 0 or A_LOAN not in sk[i - 1]:
            continue
        blk = lines[i:i + 13]
        keys = [
            ("sec_prod_commerce", "การผลิตและการพาณิชย์"),
            ("sec_utilities_services", "สาธารณูปโภคและบริการ"),
            ("sec_housing", "ที่อยู่อาศัย"),
            ("sec_realestate_construction", None),  # special
            ("sec_agri_mining", "การเกษตรและเหมืองแร่"),
            ("sec_other", None),
        ]
        got = {}
        for ln in blk:
            n = skeleton(ln)
            ns = clean_nums(ln)
            if len(ns) < 3:
                continue
            if A_RE in n and A_CON in n and \
                    "sec_realestate_construction" not in got:
                got["sec_realestate_construction"] = ns[0][0]
            elif n.startswith(skeleton("อื่น")) and \
                    "sec_other" not in got:
                got["sec_other"] = ns[0][0]
            else:
                for key, needle in keys:
                    if needle and key not in got and \
                            skeleton(needle) in n:
                        got[key] = ns[0][0]
            if A_TOTAL in n:
                rec["loans_total"] = ns[0][0]
        rec.update(got)
        if got or rec.get("loans_total") is not None:
            break
    # --- NPL summary table (first occurrence block) ---
    npl_gross = npl_ratio = coverage = None
    for i, ln in enumerate(lines):
        if npl_gross is not None and npl_ratio is not None and \
                coverage is not None:
            break
        s = skeleton(ln)
        if "/1" not in ln:
            continue
        ns = clean_nums(ln)
        if not ns:
            continue
        if A_NPLGROSS_L in s:
            prev = skeleton(lines[i - 1]) if i else ""
            if A_ECL in prev:
                if coverage is None and ns[0][1]:
                    coverage = ns[0][0]
            elif npl_gross is None and ns[0][0] > 1000:
                npl_gross = ns[0][0]
        elif A_PERLOAN in s:
            if npl_ratio is None and ns[0][1]:
                npl_ratio = ns[0][0]
    rec["npl_gross"] = npl_gross
    rec["npl_ratio"] = npl_ratio
    rec["coverage_ratio"] = coverage
    return rec


A_PER_LOAN = skeleton("ต่อเงินให้สินเชื่อ")
A_NPL = skeleton("เงินให้สินเชื่อด้อยคุณภาพ")
A_SIG = skeleton("เพิ่มขึ้นอย่างมีนัยสำคัญ")
A_IMPAIR = skeleton("ด้อยค่าด้านเครดิต")
A_COVTAIL = skeleton("ต่อเงินให้สินเชื่อด้อยคุณภาพ")
A_LOAN = skeleton("เงินให้สินเชื่อ")
A_BYTYPE = skeleton("จำแนกตามประเภทธุรกิจ")
A_RE = skeleton("อสังหา")
A_CON = skeleton("ก่อสร้าง")
A_TOTAL = skeleton("รวมเงินให้สินเชื่อ")
A_NPLGROSS_L = skeleton("เงินให้สินเชื่อรวมที่มีการด้อยค่าด้านเครดิต")
A_ECL = skeleton("ค่าเผื่อผลขาดทุน")
A_PERLOAN = skeleton("ต่อเงินให้สินเชื่อรวม")
A_PCT = skeleton("ร้อยละ")
A_UNIT = skeleton("หน่วย")
A_BIZRETAIL = skeleton("เงินให้สินเชื่อแยกตามกลุ่มธุรกิจลูกค้า")
A_GROUP = skeleton("กลุ่ม")
A_RISK = skeleton("ความเสี่ยงด้านเครดิต")


def kbank_parse(lines):
    rec = {}
    sk = [skeleton(x) for x in lines]
    # --- financial-ratio table: '(หน่วย: ร้อยละ)' block containing
    # 'ต่อเงินให้สินเชื่อ' rows. Wrapped labels: row label = prev line +
    # current line skeletons. First numeric col = current period. ---
    for i, s in enumerate(sk):
        if A_PCT not in s or A_UNIT not in s:
            continue
        # window must reach the credit-ratio table which can sit ~15
        # lines below the first '(หน่วย: ร้อยละ)' header (ROA table)
        blk = list(zip(lines[i:i + 48], sk[i:i + 48]))
        if not any(A_PER_LOAN in b for _, b in blk):
            continue
        for j, (ln, s) in enumerate(blk):
            ns = clean_nums(ln)
            # FY tables have 3 cols and a "-" delta -> only 2 numbers
            if len(ns) < 2:
                continue
            # labels wrap 1-2 lines; numbers sit on the last label line.
            # join prev skeleton so wrapped labels still classify.
            lab = (sk[i + j - 1] if j > 0 else "") + s
            if A_PER_LOAN not in lab:
                continue
            if A_COVTAIL in lab:
                if rec.get("coverage_ratio") is None:
                    rec["coverage_ratio"] = ns[0][0]
            elif A_NPL in lab:
                if rec.get("npl_ratio") is None:
                    rec["npl_ratio"] = ns[0][0]
            elif A_IMPAIR in lab:
                if rec.get("stage23_ratio") is None:
                    rec["stage23_ratio"] = ns[0][0]
            elif A_RISK in lab:
                if rec.get("stage2_ratio") is None:
                    rec["stage2_ratio"] = ns[0][0]
        break
    # --- business / retail split ---
    for i, s in enumerate(sk):
        if A_BIZRETAIL in s:
            for j in range(i, min(i + 14, len(lines))):
                n = sk[j]
                ns = clean_nums(lines[j])
                if A_LOAN in n and A_GROUP not in n and \
                        len(ns) >= 4:
                    rec["biz_loans"] = ns[0][0]
                    rec["retail_loans"] = ns[1][0]
                    rec["biz_loans_prior"] = ns[2][0]
                    rec["retail_loans_prior"] = ns[3][0]
                    break
            break
    return rec


def main():
    data = sys.argv[sys.argv.index("--data") + 1] \
        if "--data" in sys.argv else DATA
    out = sys.argv[sys.argv.index("--out") + 1] \
        if "--out" in sys.argv else "/tmp/mda_panel.csv"
    global MDA
    MDA = os.path.join(data, "mda_pdfs")
    docs = pick_docs()
    rows = []
    misses = defaultdict(int)
    for (t, fd), path in sorted(docs.items()):
        q, asof = quarter_from_filed(fd)
        lines = open(path, encoding="utf-8", errors="replace") \
            .read().splitlines()
        rec = {"ticker": t, "filed": fd, "quarter": q, "asof": asof}
        rec.update(bbl_parse(lines) if t == "BBL" else kbank_parse(lines))
        for k, v in rec.items():
            if k not in ("ticker", "filed", "asof", "quarter") \
                    and v is None:
                misses[f"{t}:{k}"] += 1
        rows.append(rec)
    best = {}
    for r in rows:
        if not r.get("quarter"):
            continue
        key = (r["ticker"], r["quarter"])
        score = sum(1 for k, v in r.items()
                    if k not in ("ticker", "filed", "asof", "quarter")
                    and v is not None)
        if key not in best or score > best[key][0]:
            best[key] = (score, r)
    out_rows = [v[1] for v in sorted(best.values(),
                                     key=lambda x: (x[1]["ticker"],
                                                    x[1]["quarter"]))]
    fields = sorted({k for r in out_rows for k in r})
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in out_rows:
            w.writerow(r)
    print(f"wrote {len(out_rows)} rows -> {out}")
    print("misses:", json.dumps(dict(misses), indent=1))
    for r in out_rows:
        print(r)


if __name__ == "__main__":
    main()
