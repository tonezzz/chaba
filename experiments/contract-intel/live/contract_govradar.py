#!/usr/bin/env python3
"""contract_govradar.py — Thai government e-procurement collector.

Card contract-intelligence-pipeline-governmen-b10102 (OPS-2449).

SOURCE: gov-radar.app — third-party aggregator that mirrors the official
Department of Comptroller General e-GP system (www.gprocurement.go.th,
1.7M+ projects). Verified 2026-12-15: plain HTTPS, server-rendered
Next.js, no auth for list views AND for award rows (winner name +
agreed price are in the list HTML — the Pro paywall only gates bidder
lists and PDF documents on detail pages).

OFFICIAL-SOURCE STATUS (documented coverage gap): the canonical e-GP
apps — process3.gprocurement.go.th/egp2procmainWeb/procsearch.sch and
www.gprocurement.go.th WPS portal — sit behind F5 BIG-IP ASM (the
f5_cspm cookie challenge) and need a real browser session. gov-radar
is the pragmatic v1 path; an official-source playwright collector is a
documented follow-up (see docs/ssot/jobs/experiments/
2026-12-15-contract-intel-pipeline.yml).

WHAT IT COLLECTS (per run, polite ~1.2s pacing):
  /tenders                    all open categories, newest 60
  /tenders/{it,construction,medical,vehicle,service,energy}
                              per-category newest 60 (catches items the
                              all-page window scrolls past)
  /tenders/{tor,invite,awarded}
                              per-stage newest ~50-60 — the awarded
                              stage carries winner + agreed price
  /tenders/construction?g={road,building,water,supply,electric,
                           material,other}
                              construction sub-groups (opt-in via
                              --deep; overlaps category page but keeps
                              the finer group tag)

Each .tn-row -> one catalog event:
  pill s-tor      -> program_announcement (stage=tor)
  pill s-invite   -> bid_notice           (stage=invite)
  pill s-awarded  -> award                (stage=award, winner+price)

Thai Buddhist-year dates (ธ.ค. 69 = 2026-12) are converted to ISO.
Values "27.44 ล้าน บาท" / "455,700 บาท" -> value_thb.

Idempotent: contract_store.upsert dedupes on
(date|type|issuer|value|source_url); the same project appearing on
multiple list pages collapses to one row per stage.

Usage:
  python3 contract_govradar.py [--deep] [--dry-run]
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract_store as store  # noqa: E402

BASE = "https://www.gov-radar.app"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
PACE = 15.0  # gov-radar 403s bursts; ~1 req/15s stayed clean 2026-12-15


def fetch(url: str, timeout: int = 30, retries: int = 3) -> str:
    """GET with 403-aware backoff — gov-radar throttles bursts (~6 fast
    page loads) with HTTP 403; backing off ~20s clears it (verified
    2026-12-15)."""
    last = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 403 and attempt < retries:
                wait = 60 + 30 * attempt
                print(f"  403 backoff {wait}s: {url}", file=sys.stderr)
                time.sleep(wait)
                continue
            raise
        except Exception:
            if attempt < retries:
                time.sleep(5)
                continue
            raise
    raise last

CATEGORIES = ["it", "construction", "medical", "vehicle", "service",
              "energy"]
CONSTRUCTION_GROUPS = ["road", "building", "water", "supply", "electric",
                       "material", "other"]
STAGES = ["tor", "invite", "awarded"]

# Default daily set: the three stage pages cover ALL categories' newest
# ~50 rows each — the complete recent window at minimal request count.
# Category pages only reach ~10 rows further back per category; they
# are opt-in via --full. Construction sub-groups via --deep.
STAGE_PAGES = [(f"/tenders/{s}", f"stage:{s}") for s in STAGES]
FULL_PAGES = ([("/tenders", "all")]
              + [(f"/tenders/{c}", f"cat:{c}") for c in CATEGORIES])
DEEP_PAGES = [(f"/tenders/construction?g={g}", f"congrp:{g}")
              for g in CONSTRUCTION_GROUPS]

MONTHS_TH = {
    "ม.ค.": 1, "ก.พ.": 2, "มี.ค.": 3, "เม.ย.": 4, "พ.ค.": 5, "มิ.ย.": 6,
    "ก.ค.": 7, "ส.ค.": 8, "ก.ย.": 9, "ต.ค.": 10, "พ.ย.": 11, "ธ.ค.": 12,
    # unpunctuated variants sometimes appear
    "มกราคม": 1, "กุมภาพันธ์": 2, "มีนาคม": 3, "เมษายน": 4, "พฤษภาคม": 5,
    "มิถุนายน": 6, "กรกฎาคม": 7, "สิงหาคม": 8, "กันยายน": 9,
    "ตุลาคม": 10, "พฤศจิกายน": 11, "ธันวาคม": 12,
}

STAGE_MAP = {
    "tor": ("program_announcement", "tor"),
    "invite": ("bid_notice", "invite"),
    "awarded": ("award", "award"),
    "contract": ("award", "contract_signed"),
}
PILL_STAGE = {"tor": "tor", "invite": "invite", "awarded": "awarded",
              "contract": "contract"}

# tn-tag (Thai sub-category) -> (sector_tags, project_type_hint)
TAG_MAP = {
    "อาคารและสิ่งปลูกสร้าง": (["property", "construction"], "building"),
    "ถนนและสะพาน": (["transport", "construction"], "road"),
    "แหล่งน้ำ ชลประทาน ระบายน้ำ": (["utilities", "construction"],
                                    "water"),
    "ประปาและท่อส่งน้ำ": (["utilities"], "water_supply"),
    "ไฟฟ้าและแสงสว่าง": (["energy", "utilities"], "electric"),
    "วัสดุก่อสร้าง": (["materials", "construction"], "materials"),
    "งานโยธาอื่น ๆ": (["construction"], "civil_other"),
}
CATEGORY_SECTOR = {
    "it": ["it"],
    "construction": ["construction"],
    "medical": ["healthcare"],
    "vehicle": ["industrial"],
    "service": ["other"],
    "energy": ["energy", "utilities"],
}

# keyword boosts scanned on the project name (Thai + English)
NAME_KEYWORDS = [
    (["รถไฟฟ้า", "รถไฟ", "ราง", "ทางพิเศษ", "มอเตอร์เวย์", "ทางหลวง",
      "สนามบิน", "ท่าเรือ", "ทางด่วน", "รถไฟความเร็วสูง"],
     ["transport"]),
    (["โรงพยาบาล", "สาธารณสุข", "การแพทย์", "โรงเรียน", "มหาวิทยาลัย",
      "สถานศึกษา"], ["healthcare", "education"]),
    (["ห้าง", "ศูนย์การค้า", "คอนโด", "ที่ดิน", "อาคารสำนักงาน",
      "สำนักงาน", "โรงแรม", "รีสอร์ท", "ที่พัก"],
     ["property"]),
    (["โรงงาน", "อุตสาหกรรม", "คลังสินค้า", "โลจิสติกส์"],
     ["industrial"]),
    (["เขื่อน", "ประปา", "น้ำประปา", "ระบายน้ำ", "ชลประทาน"],
     ["utilities"]),
    (["โซลาร์", "พลังงาน", "ไฟฟ้า"], ["energy"]),
    (["ไอที", "คอมพิวเตอร์", "ซอฟต์แวร์", "ระบบสารสนเทศ"], ["it"]),
]

ROW_RE = re.compile(
    r'<li><a class="tn-row" href="(/project/\d+)">(.*?)</a></li>', re.S)
TAG_RE = re.compile(r'<span class="tn-tag">(.*?)</span>', re.S)
PILL_RE = re.compile(r'<span class="pill s-(\w+)">(.*?)</span>', re.S)
WIN_RE = re.compile(r'<span class="tn-win">(.*?)</span>', re.S)
NUM_RE = re.compile(r'<span class="num">(.*?)</span>', re.S)
BOLD_RE = re.compile(r'<b class="num">(.*?)</b>', re.S)
ANY_SPAN_RE = re.compile(r'<span[^>]*>(.*?)</span>', re.S)


def clean(s: str) -> str:
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(re.sub(r"\s+", " ", s)).strip()


def parse_thai_date(text: str):
    """'30 ธ.ค. 69' / 'ประกาศ 1 ธ.ค. 69' -> '2026-12-30' (Buddhist yr)."""
    m = re.search(r"(\d{1,2})\s+([ก-๙\.]+?)\s+(\d{2,4})", text)
    if not m:
        return None
    day, mon, yr = int(m.group(1)), m.group(2).strip(), int(m.group(3))
    mon = MONTHS_TH.get(mon)
    if mon is None:
        return None
    if yr < 100:
        yr += 2500  # BE short year (69 -> 2569)
    ce = yr - 543 if yr > 2400 else yr
    try:
        return date(ce, mon, day).isoformat()
    except ValueError:
        return None


def parse_value_thb(text: str):
    """'27.44 ล้าน บาท' / '455,700 บาท' / '1.2 พันล้านบาท' -> THB."""
    t = clean(text).replace(",", "")
    m = re.search(r"([\d.]+)\s*(พันล้าน|ล้าน|พัน|หมื่น|แสน|ล้านบาท|"
                  r"บาท)?", t)
    if not m:
        return None
    try:
        v = float(m.group(1))
    except ValueError:
        return None
    unit = m.group(2) or ""
    if "พันล้าน" in unit:
        v *= 1e9
    elif "ล้าน" in unit:
        v *= 1e6
    elif unit in ("พัน", "หมื่น", "แสน"):
        v *= {"พัน": 1e3, "หมื่น": 1e4, "แสน": 1e5}[unit]
    return v


META_RE = re.compile(
    r'<span class="tn-name">(.*?)</span><span class="tn-meta">(.*)'
    r'</span>\s*$', re.S)
PLAIN_SPAN_RE = re.compile(r"<span>(.*?)</span>", re.S)


def parse_row(project_path: str, inner: str, page_tag: str):
    m = META_RE.search(inner)
    if not m:
        return None
    name = clean(m.group(1))
    meta = m.group(2)

    pill_m = PILL_RE.search(meta)
    stage = PILL_STAGE.get(pill_m.group(1)) if pill_m else None
    if stage is None:
        return None
    ev_type, stage_name = STAGE_MAP[stage]

    tag_m = TAG_RE.search(meta)
    tag_th = clean(tag_m.group(1)) if tag_m else ""
    sectors, proj_hint = TAG_MAP.get(tag_th, ([], tag_th or None))
    cat = page_tag.split(":", 1)[1] if ":" in page_tag else ""
    sectors = list(dict.fromkeys(
        sectors + CATEGORY_SECTOR.get(cat, [])))

    win_m = WIN_RE.search(meta)
    winner = None
    if win_m:
        w = clean(win_m.group(1))
        winner = re.sub(r"^ผู้ชนะ\s*", "", w).strip() or None

    nums = [clean(x) for x in NUM_RE.findall(meta)]
    bolds = [clean(x) for x in BOLD_RE.findall(meta)]
    # agency/location = classless <span>TEXT</span> in document order
    meta_wo = PILL_RE.sub("", meta, count=1)
    meta_wo = TAG_RE.sub("", meta_wo, count=1)
    meta_wo = WIN_RE.sub("", meta_wo)
    meta_wo = BOLD_RE.sub("", meta_wo)
    meta_wo = NUM_RE.sub("", meta_wo)
    plain = [clean(x) for x in PLAIN_SPAN_RE.findall(meta_wo)]
    plain = [s for s in plain if s]

    agency, location = None, None
    if plain:
        agency = plain[0]
        if len(plain) > 1:
            location = plain[1]

    ev_date = None
    for n in nums:
        ev_date = parse_thai_date(n)
        if ev_date:
            break
    value = None
    for b in bolds:
        value = parse_value_thb(b)
        if value:
            break

    # sector keyword boosts on the project name
    for kws, add in NAME_KEYWORDS:
        if any(k in name for k in kws):
            sectors = list(dict.fromkeys(sectors + add))
    if not sectors:
        sectors = ["other"]

    pid = project_path.rsplit("/", 1)[-1]
    return {
        "event_date": ev_date,
        "type": ev_type,
        "issuer": agency or f"e-GP:{pid}",
        "agency": agency,
        "sector_tags": sectors,
        "value_thb": value,
        "winner": winner,
        "related_symbols": [],
        "headline": name,
        "project_type": proj_hint or tag_th or None,
        "stage": stage_name,
        "source": "govradar",
        "source_name": "GovRadar/e-GP",
        "source_url": BASE + project_path,
        "raw_ref": pid,
        "raw": {"page": page_tag, "row_html": inner[:4000],
                "dates": nums, "tag_th": tag_th,
                "location": location},
    }


def collect(pages, dry_run=False):
    conn = None if dry_run else store.connect()
    stats = {"pages": 0, "rows": 0, "new": 0, "merged": 0, "skipped": 0,
             "errors": []}
    seen_rows = set()
    for path, tag in pages:
        url = BASE + path
        try:
            html_doc = fetch(url)
        except Exception as e:  # noqa: BLE001
            stats["errors"].append(f"{url}: {e}")
            print(f"  FETCH FAIL {url}: {e}", file=sys.stderr)
            time.sleep(PACE)
            continue
        stats["pages"] += 1
        rows = ROW_RE.findall(html_doc)
        n_page = 0
        for project_path, inner in rows:
            key = (project_path, PILL_RE.search(inner).group(1)
                   if PILL_RE.search(inner) else "?")
            if key in seen_rows:
                continue
            seen_rows.add(key)
            ev = parse_row(project_path, inner, tag)
            if ev is None:
                stats["skipped"] += 1
                continue
            stats["rows"] += 1
            n_page += 1
            if dry_run:
                stats["new"] += 1
                continue
            try:
                r = store.upsert(conn, ev)
                stats[r] += 1
            except Exception as e:  # noqa: BLE001
                stats["errors"].append(f"{project_path}: {e}")
        print(f"  {tag:16s} rows={len(rows):3d} parsed={n_page:3d}",
              flush=True)
        time.sleep(PACE)
    if conn is not None:
        store.export_jsonl()
        conn.close()
    return stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deep", action="store_true",
                    help="stage pages + categories + construction "
                         "sub-groups (widest coverage, ~20 requests)")
    ap.add_argument("--full", action="store_true",
                    help="stage pages + all/categories (~13 requests)")
    ap.add_argument("--dry-run", action="store_true",
                    help="parse only, write nothing")
    a = ap.parse_args()
    if a.deep:
        pages = STAGE_PAGES + FULL_PAGES + DEEP_PAGES
    elif a.full:
        pages = STAGE_PAGES + FULL_PAGES
    else:
        pages = STAGE_PAGES
    t0 = time.time()
    stats = collect(pages, dry_run=a.dry_run)
    stats["elapsed_s"] = round(time.time() - t0, 1)
    print("GOVRADAR DONE", json.dumps(stats, ensure_ascii=False))


if __name__ == "__main__":
    main()
