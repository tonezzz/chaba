#!/usr/bin/env python3
"""contract_set_news.py — SET listed-company announcement collector.

Card contract-intelligence-pipeline-governmen-b10102 (OPS-2449).
Spec source #1: Thai listed companies MUST file material-event
announcements (SET notification rules) — major contract wins appear
here. Authoritative, structured, covers every scored name.

ACCESS (verified 2026-12-13/15, same as enum_set_filings.py):
  set.or.th is Nuxt behind Incapsula — plain curl gets 403. The working
  path is ONE warmed headed-Chrome session under xvfb-run on tony-dell
  (gold-thb-usd-causality/.venv has playwright+chrome), then
  page-context fetch() of the JSON API shares the Incapsula cookies:

    GET /api/set/news/search?symbol=<T>&perPage=20&page=<N>
        &fromDate=DD/MM/YYYY&toDate=DD/MM/YYYY&lang=th
      -> {"totalCount":N,"newsInfoList":[{id,datetime,symbol,
         headline,url,...}]}
      page is ZERO-indexed; perPage>20 silently returns empty; the
      server enforces a rolling ~5y window.

    GET /api/set/stock/<T>/overview?lang=th  (company names + sector —
      refreshes data/contract-intel/set_names.json used by
      contract_scan.py for Thai-name matching)

WHAT IT COLLECTS:
  For every symbol in the watch universe (contract_universe.json):
  news items from the last --days days (default 14) whose headline
  matches contract/project keywords -> type=material_disclosure with
  related_symbols=[SYM]. Non-matching headlines are counted, not
  stored (coverage honesty: we catalog contract-relevant disclosures,
  not every SET filing — filing enumeration lives in
  enum_set_filings.py).

Contract keyword set (TH): สัญญา | ลงนาม | MOU | ความร่วมมือ | ผู้รับเหมา
| ผู้ชนะการประมูล | ประกวดราคา | จัดซื้อจัดจ้าง | TOR | งานก่อสร้าง |
| โครงการ | ผลงาน | backlog | order | ซ่อมแซม | บำรุงรักษา
(EN mirrors for the occasional EN headline.)

Resumable/idempotent via contract_store.upsert (news_id in raw_ref;
dedupe_key covers date|type|issuer|value|url — SET news items have no
value so issuer+date+url is the effective key).

Usage (on tony-dell, from repo root):
  cd experiments/gold-thb-usd-causality && \
    xvfb-run -a .venv/bin/python ../contract-intel/live/contract_set_news.py
    [--days 14] [--symbols A,B] [--max-pages N]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract_store as store  # noqa: E402

ORIGIN = "https://www.set.or.th"
PER_PAGE = 20
MAX_PAGES = 10          # 14d window rarely exceeds a few pages/symbol
SLEEP = 0.4
LIVE = Path(__file__).resolve().parent
UNIVERSE = LIVE / "contract_universe.json"
NAMES_OUT = store.HOME / "set_names.json"

CONTRACT_KW = [
    "สัญญา", "ลงนาม", "mou", "ความร่วมมือ", "ผู้รับเหมา", "ผู้ชนะการประมูล",
    "ประกวดราคา", "จัดซื้อจัดจ้าง", "จัดซื้อ", "tor", "งานก่อสร้าง",
    "โครงการ", "ผลงาน", "backlog", "order", "ซ่อมแซม", "บำรุงรักษา",
    "contract", "award", "procurement", "joint venture", "jv",
]
KW_RE = re.compile("|".join(re.escape(k) for k in CONTRACT_KW), re.I)

FETCH_JS = """async (u) => {
    const x = await fetch(u, {headers: {Accept: "application/json"}});
    const t = await x.text();
    return {s: x.status, ct: x.headers.get("content-type") || "", b: t};
}"""


def load_symbols(only=None):
    if only:
        return [s.strip().upper() for s in only.split(",") if s.strip()]
    uni = json.loads(UNIVERSE.read_text())
    return sorted(uni.get("symbols", {}).keys())


def dmy(d):
    return "%02d/%02d/%04d" % (d.day, d.month, d.year)


def warm(pg):
    pg.goto(ORIGIN + "/th/market", wait_until="domcontentloaded",
            timeout=60000)
    pg.wait_for_timeout(5000)


def api_get(pg, path, retries=3):
    """Same-origin JSON fetch; re-warms on challenge/HTML/5xx."""
    r = {"s": 0, "ct": "", "b": ""}
    for attempt in range(retries + 1):
        try:
            r = pg.evaluate(FETCH_JS, ORIGIN + path)
        except Exception:
            r = {"s": 0, "ct": "", "b": ""}
        body = r["b"]
        if r["s"] == 200 and ("json" in r["ct"] or body.lstrip()[:1]
                              in "[{"):
            return r["s"], body
        if 400 <= r["s"] < 500:
            return r["s"], body
        if attempt < retries:
            warm(pg)
            time.sleep(3)
    return r["s"], r["b"]


def search_page(pg, t, fd, td, page):
    path = ("/api/set/news/search?symbol=%s&perPage=%d&page=%d"
            "&fromDate=%s&toDate=%s&lang=th"
            % (t.replace(".BK", ""), PER_PAGE, page, dmy(fd), dmy(td)))
    s, body = api_get(pg, path)
    if s != 200:
        return None, s
    try:
        return json.loads(body), s
    except Exception:
        return None, s


def _dig(obj, keys):
    """Find first matching key (case-insensitive) in nested JSON."""
    if isinstance(obj, dict):
        low = {str(k).lower(): v for k, v in obj.items()}
        for k in keys:
            if k in low and low[k] not in (None, ""):
                return low[k]
        for v in obj.values():
            r = _dig(v, keys)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = _dig(v, keys)
            if r is not None:
                return r
    return None


def refresh_names(pg, symbols):
    """Pull company name (TH/EN) + sector per symbol -> set_names.json.
    Tolerant: SET endpoint shape varies; we take what we can find."""
    names = {}
    if NAMES_OUT.exists():
        try:
            names = json.loads(NAMES_OUT.read_text())
        except Exception:
            names = {}
    changed = False
    for t in symbols:
        sym = t.replace(".BK", "")
        try:
            s, body = api_get(
                pg, "/api/set/stock/%s/overview?lang=th" % sym.lower())
            if s != 200:
                continue
            d = json.loads(body)
        except Exception:
            continue
        rec = names.get(sym) or {}
        en = _dig(d, ["companynameen", "nameen", "company_name_en",
                      "name_en", "companyname"])
        th = _dig(d, ["companynameth", "nameth", "company_name_th",
                      "name_th"])
        sec = _dig(d, ["sectorname", "sector_name", "sector",
                       "industryname"])
        if th and rec.get("name_th") != th:
            rec["name_th"] = th
            changed = True
        if en and rec.get("name_en") != en:
            rec["name_en"] = en
            changed = True
        if sec and rec.get("sector") != sec:
            rec["sector"] = sec
            changed = True
        names[sym] = rec
        time.sleep(SLEEP)
    if changed or not NAMES_OUT.exists():
        NAMES_OUT.parent.mkdir(parents=True, exist_ok=True)
        NAMES_OUT.write_text(json.dumps(names, ensure_ascii=False,
                                        indent=1, sort_keys=True))
    return names


def collect_symbol(pg, t, fd, td, conn, stats, seen_ids):
    sym = t.replace(".BK", "")
    page, items_total, written = 0, 0, 0
    while page < MAX_PAGES:
        d, s = search_page(pg, sym, fd, td, page)
        if d is None:
            stats["errors"] += 1
            break
        lst = d.get("newsInfoList") or []
        total = d.get("totalCount") or 0
        items_total = total
        if not lst:
            break
        for it in lst:
            nid = str(it.get("id") or "")
            if not nid or (sym, nid) in seen_ids:
                continue
            seen_ids.add((sym, nid))
            headline = it.get("headline") or ""
            stats["items"] += 1
            if not KW_RE.search(headline):
                stats["skipped_kw"] += 1
                continue
            dt = (it.get("datetime") or "")[:10]
            ev = {
                "event_date": dt or None,
                "type": "material_disclosure",
                "issuer": t,
                "agency": None,
                "sector_tags": [],
                "value_thb": None,
                "related_symbols": [t],
                "headline": headline[:300],
                "project_type": None,
                "stage": "disclosure",
                "source": "set_news",
                "source_name": "SET company announcements",
                "source_url": it.get("url"),
                "raw_ref": nid,
                "raw": {"symbol": sym, "news_id": nid,
                        "datetime": it.get("datetime"),
                        "page_url": it.get("url")},
            }
            try:
                r = store.upsert(conn, ev)
                stats[r] += 1
                written += 1
            except Exception:
                stats["errors"] += 1
        if len(lst) < PER_PAGE or (page + 1) * PER_PAGE >= total:
            break
        page += 1
        time.sleep(SLEEP)
    return items_total, written


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--symbols", default=None,
                    help="comma list, overrides universe file")
    ap.add_argument("--skip-names", action="store_true",
                    help="don't refresh set_names.json")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    symbols = load_symbols(a.symbols)
    if not symbols:
        sys.exit("no symbols — check contract_universe.json")
    fd = date.today() - timedelta(days=a.days)
    td = date.today()

    from playwright.sync_api import sync_playwright
    conn = None if a.dry_run else store.connect()
    # Incursions: the warmed Chrome page can crash outright (TargetClosedError
    # on goto/evaluate — seen 2026-12-30 06:52, renderer died on warm). The
    # store upsert is idempotent on dedupe_key, so a full-session retry is
    # safe; stats/seen_ids reset per attempt.
    for attempt in range(2):
        stats = {"symbols": 0, "items": 0, "skipped_kw": 0, "new": 0,
                 "merged": 0, "errors": 0, "total_items": 0}
        seen_ids = set()
        try:
            with sync_playwright() as p:
                b = p.chromium.launch(executable_path="/usr/bin/google-chrome",
                                      headless=False, args=["--no-sandbox"])
                ctx = b.new_context(locale="th-TH")
                pg = ctx.new_page()
                warm(pg)
                if not a.skip_names:
                    names = refresh_names(pg, symbols)
                    got = sum(1 for v in names.values() if v.get("name_th"))
                    print(f"names cache: {got}/{len(symbols)} with Thai names",
                          flush=True)
                for i, t in enumerate(symbols):
                    tot, wr = collect_symbol(pg, t, fd, td, conn, stats,
                                             seen_ids)
                    stats["symbols"] += 1
                    stats["total_items"] += tot
                    print(f"[{i + 1}/{len(symbols)}] {t}: news={tot} "
                          f"stored+{wr} (cum new={stats['new']} kw-skip="
                          f"{stats['skipped_kw']})", flush=True)
                b.close()
            break
        except Exception as e:
            if attempt == 1:
                raise
            print(f"SETNEWS browser session crashed ({type(e).__name__}: "
                  f"{str(e)[:120]}); retrying once with a fresh browser",
                  flush=True)
            time.sleep(5)
    if conn is not None:
        store.export_jsonl()
        conn.close()
    print("SETNEWS DONE", json.dumps(stats, ensure_ascii=False))


if __name__ == "__main__":
    main()
