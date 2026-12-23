#!/usr/bin/env python3
"""Classify SET newswire filings into corporate-event catalogs
(card lab-corporate-political-events, OPS-2704).

Input : data/set_newswire_YYYY-MM.jsonl (fetch_set_newswire.py output)
        + optionally the Google-News pool (news_candidates.jsonl) for
        classes filings under-report (product_launch).
Output: catalog/<class>.jsonl — one row per (symbol, class, study-date)
        cluster, store-schema compatible fields on top:
          {id, class, ann_date, effective_date, entity, title, source,
           confidence, subtype, meta{filed_at, titles[], n_filings}}

PIT/anchor rule (buyback_watch convention): ann_date = first date the
disclosure can be traded on — filings timestamped >= 16:30 ICT roll to
the next calendar day (SET close 16:30). Raw filed_at kept in meta.

Precision: keyword rules are Thai-regex on formulaic filing titles —
NOT semantic. Every class emits a precision-sample file
(data/classify_samples_<class>.txt) for manual spot-checking; report
documents measured precision, not assumed.

Run: .venv/bin/python classify_filings.py [--pool]
"""
import argparse
import hashlib
import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CAT = ROOT / "catalog"
CAT.mkdir(exist_ok=True)
DATA.mkdir(exist_ok=True)

GOLD_DATA = ROOT.parent / "gold-thb-usd-causality" / "data"
PIT_TR = GOLD_DATA / "set_pit_stocks_tr"
NEWS_POOL = (ROOT.parent / "fdi-sector-impact" / "data"
             / "news_candidates.jsonl")

INDEX_TICKERS = {"SET", "SET50", "SET100", "SETHD", "MAI"}


def panel_tickers():
    if not PIT_TR.is_dir():
        return set()
    return {p.stem.upper() for p in PIT_TR.glob("*.csv")} - INDEX_TICKERS


# ---------------------------------------------------------------- rules
# Each class: (include_regex, exclude_regex, subtype_fn|None)
# Order matters — first matching class wins per title (a title can hit
# several patterns; we record ALL hits in meta.classes_hit for audit).

RX = {
    # ---- executive / board changes ----
    "exec_resign": re.compile(
        r"(กรรมการ|ผู้บริหาร|ประธานเจ้าหน้าที่|กรรมการผู้จัดการ|CEO|CFO|"
        r"กรรมการผู้อำนวยการ).{0,20}ลาออก|"
        r"ลาออก.{0,15}(ของ|จาก|ตำแหน่ง)?.{0,10}กรรมการ|"
        r"(CFO|CEO|ประธานเจ้าหน้าที่บริหาร|กรรมการผู้จัดการ|ผู้บริหารสูงสุด)"
        r".{0,15}(ลาออก|เปลี่ยนแปลง)|"
        r"เกษียณ.{0,15}(กรรมการ|ผู้บริหาร|ประธาน)|"
        r"สิ้นสุดการดำรงตำแหน่ง.{0,15}(กรรมการ|ผู้บริหาร)"),
    "exec_appt": re.compile(
        r"แต่งตั้ง.{0,20}(กรรมการ|ประธานเจ้าหน้าที่|กรรมการผู้จัดการ|"
        r"CEO|CFO|รองประธาน)|"
        r"(ดำรงตำแหน่ง|ได้รับแต่งตั้ง|ได้รับเลือกตั้ง|ได้รับมอบหมาย).{0,15}"
        r"(กรรมการ|ประธานเจ้าหน้าที่|ผู้บริหาร)|"
        r"เปลี่ยนแปลง.{0,10}(CFO|CEO|กรรมการผู้จัดการ|ประธานเจ้าหน้าที่"
        r"บริหาร|ผู้บริหารสูงสุด)|"
        r"แต่งตั้งประธานเจ้าหน้าที่บริหาร"),
    "exec_excl": re.compile(
        r"ผู้ควบคุมดูแลการทำบัญชี|ขอบเขตการดำเนินงานของคณะกรรมการตรวจสอบ|"
        r"F24-1|แบบ F24|เสนอ(ชื่อ|ระเบียบวาระ|วาระ)|ให้สิทธิผู้ถือหุ้น|"
        r"เชิญ.{0,15}(เสนอ|ส่งคำถาม)|ส่งคำถามล่วงหน้า|"
        r"เลือกตั้งเป็นกรรมการล่วงหน้า|ประชุม.{0,10}(สามัญ|วิสามัญ)"
        r"ผู้ถือหุ้น.{0,30}(วาระ|เสนอชื่อ)"),

    # ---- M&A / corporate transactions ----
    "ma": re.compile(
        r"ควบรวมกิจการ|ควบกิจการ|merger|"
        r"(ทำ|เสนอ|คำเสนอ|tender).{0,10}ซื้อ(หลักทรัพย์|หุ้น|กิจการ)|"
        r"ได้มา(ซึ่ง)?.{0,15}(หุ้น|กิจการ|สินทรัพย์|หลักทรัพย์)|"
        r"เข้าทำรายการ(ได้มาซึ่ง|ซื้อ|จำหน่าย)|"
        r"(ซื้อ|จำหน่าย)(กิจการ|เงินลงทุน|หุ้นในบริษัท|หุ้นของบริษัท|"
        r"หุ้นบริษัทย่อย|สินทรัพย์)|"
        r"เพิกถอน(หุ้น|หลักทรัพย์)|delist|"
        r"ร่วมทุนเพื่อดำเนินธุรกิจ|เข้าร่วมทุน(?!.{0,10}เพิ่มทุน)"),
    "ma_excl": re.compile(
        r"รายงานผลการเสนอซื้อ|แบบรายงานผล|ขอนำส่ง|นำส่งแบบ|"
        r"เปิดเผยข้อมูลเพิ่มเติมใน|รายงานความคืบหน้าการจำหน่าย|"
        r"หนังสือชี้แจง"),

    # ---- product / business launches ----
    "prod": re.compile(
        r"เปิด(ดำเนินการ|ตัว).{0,30}(ผลิตภัณฑ์|สินค้า|บริการ|โรงงาน|"
        r"โครงการ|โรงแรม|สาขา|แอป|เกม|ระบบ|แพลตฟอร์ม|แบรนด์|รถ)|"
        r"เปิดดำเนินการเชิงพาณิชย์|\bCOD\b|commercial operation|"
        r"เริ่ม(ดำเนินการ|ผลิต|เปิด|ให้บริการ)|เริ่มการผลิต|เริ่มผลิต|"
        r"(ผลิตภัณฑ์|สินค้า|บริการ|นวัตกรรม)ใหม่"),
    "prod_excl": re.compile(
        r"เปิด(บัญชี|ให้บริการทางการเงิน)|เปิดตัวหนังสือ|"
        r"ประชุม|วาระ"),

    # ---- share buyback announcements ----
    "buyback": re.compile(r"ซื้อหุ้นคืน|ซื้อหุ้นสามัญคืน"),
    "buyback_excl": re.compile(
        r"รายงานผล|แบบรายงาน|ผลการซื้อ|ครบ|เสร็จสิ้น|สิ้นสุด|เพิ่มเติม|"
        r"เลิกโครงการ|ปิดตลาด|ราคาซื้อ|ช่วงเวลาซื้อ|ผลประกอบ|"
        r"ผู้ได้รับมอบ|รายชื่อ|ขายหุ้นคืน|ขายหุ้นที่ซื้อคืน|"
        r"จำหน่าย.{0,30}ซื้อคืน|ขาย.{0,15}ซื้อคืน"),

    # ---- rights / capital-raise announcements ----
    # Tightened 2026-12-19 after precision pass: parent filings ABOUT a
    # subsidiary's IPO (Pre-emptive/IPO titles), warrant issues, AGM
    # record-date notices and registered-capital bookkeeping are NOT
    # the filer's own capital raise -> excluded.
    "rights": re.compile(
        r"เสนอขายหุ้น(สามัญ)?เพิ่มทุน|เพิ่มทุน(ต่อ|ให้แก่|สำหรับเสนอขาย)|"
        r"จัดสรรหุ้น(สามัญ)?เพิ่มทุน|pro-rata|private placement|"
        r"บุคคลในวงจำกัด|สิทธิในการซื้อหุ้นเพิ่ม|หนังสือเชิญชวน|"
        r"กำหนดสิทธิ(การซื้อ|ซื้อหุ้นเพิ่ม)|XR\b"),
    "rights_excl": re.compile(
        r"เริ่มซื้อขาย|รายงานการใช้เงิน|ใช้เงินเพิ่มทุน|แบบรายงาน|"
        r"ผลการใช้|เงินเพิ่มทุนที่ได้รับ|สิ้นสุด|แบบฟอร์ม|หนังสือชี้แจง|"
        r"ปิดสมุดทะเบียน|หยุดพักการซื้อขาย|"
        r"IPO|เป็นการทั่วไปเป็นครั้งแรก|ต่อประชาชน.{0,6}ครั้งแรก|"
        r"Initial Public Offering|[Pp]re-emptive|"
        r"ใบสำคัญแสดงสิทธิ|เพิ่มทุนจดทะเบียน|เพิ่มทุนสำรอง|"
        r"วันกำหนดสิทธิผู้ถือหุ้น(?!.*เพิ่มทุน)|"
        r"วาระการประชุม(?!.*เพิ่มทุน)"),

    # ---- dividend declarations (announcement anchor) ----
    "divdecl": re.compile(
        r"ประกาศจ่ายเงินปันผล|กำหนด(วัน|การ)?(จ่าย|เงิน)?ปันผล|"
        r"แจ้ง(การ|วัน)?(จ่าย|เงิน)?ปันผล|การจ่ายเงินปันผล|"
        r"เงินปันผลประจำ|ปันผลระหว่างกาล|งดจ่ายเงินปันผล|"
        r"ไม่จ่ายเงินปันผล|จ่ายปันผลเป็นเงินสด|"
        r"มติ.{0,30}ปันผล"),
    "divdecl_excl": re.compile(
        r"นโยบาย(การ)?จ่ายเงินปันผล|เปลี่ยนแปลงนโยบาย|"
        r"หุ้นปันผล|หน่วยลงทุน|กองทุน"),
}

# class -> (include key, exclude key)
CLASSES = [
    ("exec_change", "exec_resign", "exec_excl"),
    ("exec_change", "exec_appt", "exec_excl"),
    ("ma_announcement", "ma", "ma_excl"),
    ("product_launch", "prod", "prod_excl"),
    ("buyback", "buyback", "buyback_excl"),
    ("rights_issue_ann", "rights", "rights_excl"),
    ("dividend_decl_ann", "divdecl", "divdecl_excl"),
]

CLOSE_MIN = 16 * 60 + 30   # 16:30 ICT


def study_date(dt_iso):
    """ISO +07:00 -> study date (16:30-roll forward)."""
    try:
        dt = datetime.fromisoformat(dt_iso)
    except (TypeError, ValueError):
        return None, None
    d = dt.date()
    if dt.hour * 60 + dt.minute >= CLOSE_MIN:
        d = d + timedelta(days=1)
    return d.isoformat(), dt_iso


def classify_title(title):
    """-> list of (class, subtype) hits."""
    hits = []
    for cls, inc, exc in CLASSES:
        if RX[inc].search(title) and not RX[exc].search(title):
            hits.append((cls, cls))
    return hits


def iter_filings():
    for fp in sorted(DATA.glob("set_newswire_*.jsonl")):
        # errors="replace": one torn line exists in 2023-03 (two-process
        # write race) — skip it rather than kill the whole pass.
        for line in open(fp, encoding="utf-8", errors="replace"):
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pool", action="store_true",
                    help="also scan Google-News pool for product_launch")
    args = ap.parse_args()

    panels = panel_tickers()
    print(f"panel tickers: {len(panels)}", flush=True)

    # class -> {(sym, date): {titles:[], filed_ats:[], subs:[]}}
    events = defaultdict(lambda: defaultdict(
        lambda: {"titles": [], "filed_ats": [], "subs": set()}))
    stats = defaultdict(lambda: {"raw": 0, "panel": 0, "cluster": 0,
                                 "nonpanel": 0})

    for it in iter_filings():
        sym = (it.get("symbol") or "").upper()
        title = (it.get("headline") or "").strip()
        if not sym or not title:
            continue
        hits = classify_title(title)
        if not hits:
            continue
        d, raw = study_date(it.get("datetime") or "")
        if not d:
            continue
        in_panel = sym in panels
        for cls, _sub in hits:
            st = stats[cls]
            st["raw"] += 1
            if not in_panel:
                st["nonpanel"] += 1
                continue
            st["panel"] += 1
            ev = events[cls][(sym, d)]
            ev["titles"].append(title)
            ev["filed_ats"].append(raw)
            ev["subs"].add(cls)

    # ---- cluster filing chains: same (class,symbol) events within
    # CLUSTER_DAYS collapse to the FIRST filing date (the true PIT
    # anchor). SET companies file resolution -> convening notice ->
    # progress reports over ~2-6 weeks for ONE economic event;
    # without clustering n inflates 2-3x with near-duplicate anchors.
    # Single-linkage chaining; disclose n_raw vs n_clustered.
    CLUSTER_DAYS = 30
    clustered = {}
    n_raw = n_cl = 0
    for cls, by_key in events.items():
        by_sym = defaultdict(list)
        for (sym, d), ev in by_key.items():
            by_sym[sym].append((d, ev))
        out = {}
        for sym, items in by_sym.items():
            items.sort(key=lambda x: x[0])
            cur_d, cur_ev = items[0]
            for d, ev in items[1:]:
                gap = (datetime.fromisoformat(d)
                       - datetime.fromisoformat(cur_d)).days
                if gap <= CLUSTER_DAYS:
                    cur_ev["titles"] += ev["titles"]
                    cur_ev["filed_ats"] += ev["filed_ats"]
                    cur_ev["subs"] |= ev["subs"]
                else:
                    out[(sym, cur_d)] = cur_ev
                    cur_d, cur_ev = d, ev
            out[(sym, cur_d)] = cur_ev
        clustered[cls] = out
        n_raw += sum(len(v) for v in by_key.values())
        n_cl += sum(len(v) for v in out.values())
    print(f"clustering: {n_raw} (sym,date) cells -> {n_cl} events "
          f"({CLUSTER_DAYS}d single-linkage)", flush=True)
    events = clustered

    # ---- write catalogs ----
    index = {}
    for cls in sorted(events):
        rows = []
        for (sym, d), ev in sorted(events[cls].items(),
                                   key=lambda kv: (kv[0][1], kv[0][0])):
            key = f"{cls}|{sym}|{d}"
            eid = "ev-" + hashlib.sha1(key.encode()).hexdigest()[:12]
            rows.append({
                "id": eid,
                "class": cls,
                "ann_date": d,
                "effective_date": None,
                "entity": sym,
                "entities": [sym],
                "title": ev["titles"][0][:200],
                "source": "set.or.th newswire",
                "confidence": "high",
                "subtype": cls,
                "card_ref": "OPS-2704",
                "market": "th",
                "meta": {
                    "filed_at": min(ev["filed_ats"]),
                    "n_filings": len(ev["titles"]),
                    "titles": ev["titles"][:5],
                },
            })
            index[eid] = cls
        out = CAT / f"{cls}.jsonl"
        with open(out, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        st = stats[cls]
        print(f"{cls:20s} clusters={len(rows):5d} "
              f"(raw hits={st['raw']} panel={st['panel']} "
              f"nonpanel={st['nonpanel']}) -> {out.name}", flush=True)

    # ---- precision samples ----
    rng = __import__("random").Random(7)
    for cls in sorted(events):
        rows = []
        for (sym, d), ev in events[cls].items():
            rows.append((sym, d, ev["titles"]))
        samp = rng.sample(rows, min(40, len(rows)))
        fp = DATA / f"classify_samples_{cls}.txt"
        with open(fp, "w", encoding="utf-8") as f:
            for sym, d, titles in sorted(samp):
                f.write(f"{d} {sym}: " + " || ".join(titles[:2]) + "\n")
        print(f"  sample -> {fp.name}", flush=True)

    # ---- optional: Google-News pool for product_launch ----
    if args.pool and NEWS_POOL.exists():
        # News headlines are editorial, not formulaic filings — need
        # tighter product-launch semantics or M&A news leaks in via
        # "COD"/"เปิด" tokens (precision pass 2026-12-19).
        RX_PN = re.compile(
            r"เปิดตัว|สินค้าใหม่|ผลิตภัณฑ์ใหม่|บริการใหม่|นวัตกรรมใหม่|"
            r"SKUs?|แพลตฟอร์มใหม่|โมเดลใหม่|บริการ\w{0,4}ใหม่|"
            r"รุก(ออก|สินค้า|ผลิตภัณฑ์|บริการ)|เจาะตลาดใหม่|"
            r"launch|เปิดตัวสินค้า")
        RX_PEX = re.compile(
            r"ซื้อหุ้น|ควบรวม|COD|โรงไฟฟ้า|-merger|JV|ร่วมทุน|"
            r"ปันผล|ลดทุน|เพิ่มทุน")
        pev = defaultdict(lambda: {"titles": [], "pubs": []})
        n_pool = n_hit = 0
        for line in open(NEWS_POOL, encoding="utf-8"):
            try:
                d = json.loads(line)
            except json.JSONDecodeError:
                continue
            if d.get("market") != "th":
                continue
            title = (d.get("title") or "").strip()
            if not RX_PN.search(title) or RX_PEX.search(title):
                continue
            tick = d.get("ticker_hint") or []
            tick = [t.upper() for t in tick if t.upper() in panels]
            if not tick:
                continue
            try:
                dt = parsedate_to_datetime(d.get("pub") or "")
            except (TypeError, ValueError):
                continue
            dd = dt.date().isoformat()
            n_pool += 1
            for t in tick[:1]:
                key = (t, dd)
                pev[key]["titles"].append(title)
                pev[key]["pubs"].append(d.get("pub"))
                n_hit += 1
        rows = []
        for (sym, d), ev in sorted(pev.items()):
            key = f"product_launch|{sym}|{d}|news"
            eid = "ev-" + hashlib.sha1(key.encode()).hexdigest()[:12]
            rows.append({
                "id": eid, "class": "product_launch", "ann_date": d,
                "effective_date": None, "entity": sym,
                "entities": [sym], "title": ev["titles"][0][:200],
                "source": "google-news pool", "confidence": "medium",
                "subtype": "product_launch_news",
                "card_ref": "OPS-2704", "market": "th",
                "meta": {"n_filings": len(ev["titles"]),
                         "titles": ev["titles"][:5]},
            })
        out = CAT / "product_launch_news.jsonl"
        with open(out, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"product_launch_news clusters={len(rows)} "
              f"(pool hits={n_hit}) -> {out.name}", flush=True)


if __name__ == "__main__":
    main()
