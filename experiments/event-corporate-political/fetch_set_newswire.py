#!/usr/bin/env python3
"""SET newswire (set.or.th) market-wide disclosure backfill
(card lab-corporate-political-events, OPS-2704).

Pulls GET /api/set/news/search for explicit [from,to] ranges through a
warmed headed-Chrome session (Incapsula-walled — same pattern as
experiments/fdi-sector-impact/primary_source_feeds.py, which this
reuses for _warm/_api_get/_dmy). One JSONL per month under data/:

  {"id","symbol","headline","datetime","url","category"}

Run on tony-dell under xvfb (gold-lab venv or any playwright env):
  xvfb-run -a python3 fetch_set_newswire.py --from 2022-01-01 \
      --to 2026-12-19 [--per-page 100] [--chunk monthly]

Resumable: months whose output file exists are skipped (--force
overrides). Per-page sleep mirrors primary_source_feeds.SET_SLEEP.
"""
import argparse
import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "fdi-sector-impact"))
import primary_source_feeds as psf  # noqa: E402

OUT = ROOT / "data"
OUT.mkdir(exist_ok=True)


def months_between(d0, d1):
    y, m = d0.year, d0.month
    while (y, m) <= (d1.year, d1.month):
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        yield date(y, m, 1), date(ny, nm, 1) - timedelta(days=1)
        y, m = ny, nm


def fetch_range(pg, d0, d1, per_page):
    """All newsInfoList rows for [d0,d1] -> list of raw dicts.

    Robust to soft-throttle: an empty page is retried (same page index,
    after a pause); only 2 consecutive empty retries or reaching
    totalCount ends the range. Ids deduped at the end."""
    items, seen = [], set()
    page, empty_streak, total = 0, 0, None
    while page < 2000:
        path = ("/api/set/news/search?perPage=%d&page=%d"
                "&fromDate=%s&toDate=%s&lang=th"
                % (per_page, page, psf._dmy(d0), psf._dmy(d1)))
        s, body = psf._api_get(pg, path)
        if s != 200:
            print(f"    page {page} http {s} — rewarm+retry", flush=True)
            try:
                psf._warm(pg)
            except Exception:
                pass
            time.sleep(2)
            s, body = psf._api_get(pg, path)
            if s != 200:
                print(f"    page {page} http {s} again — stop range",
                      flush=True)
                break
        try:
            d = json.loads(body)
        except ValueError:
            print(f"    page {page} non-JSON — stop range", flush=True)
            break
        lst = d.get("newsInfoList") or []
        total = d.get("totalCount") or total
        if page == 0 and total:
            print(f"    totalCount={total} perPage={per_page}",
                  flush=True)
        if not lst:
            empty_streak += 1
            if empty_streak >= 2:
                break
            time.sleep(1.5)
            continue          # retry same page index
        empty_streak = 0
        for it in lst:
            k = str(it.get("id") or "") or (it.get("headline") or "")
            if k and k not in seen:
                seen.add(k)
                items.append(it)
        if total and (page + 1) * per_page >= total:
            break
        page += 1
        time.sleep(psf.SET_SLEEP)
    return items


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="d0", required=True)
    ap.add_argument("--to", dest="d1", required=True)
    ap.add_argument("--per-page", type=int, default=100)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    from playwright.sync_api import sync_playwright
    d0 = date.fromisoformat(args.d0)
    d1 = date.fromisoformat(args.d1)
    ranges = list(months_between(d0, d1))
    print(f"[setbf] {len(ranges)} monthly chunks "
          f"{ranges[0][0]}..{ranges[-1][1]}", flush=True)

    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome",
                              headless=False, args=["--no-sandbox"])
        ctx = b.new_context(locale="th-TH")
        pg = ctx.new_page()
        try:
            for a, z in ranges:
                fp = OUT / f"set_newswire_{a:%Y-%m}.jsonl"
                if fp.exists() and fp.stat().st_size > 2 and \
                        not args.force:
                    print(f"[setbf] skip {a:%Y-%m} (exists)", flush=True)
                    continue
                a = max(a, d0)
                z = min(z, d1)
                t0 = time.time()
                try:
                    psf._warm(pg)
                    items = fetch_range(pg, a, z, args.per_page)
                except Exception as ex:
                    print(f"[setbf] {a:%Y-%m} FAILED: {ex}", flush=True)
                    continue
                tmp = fp.with_suffix(".tmp")
                with open(tmp, "w", encoding="utf-8") as f:
                    for it in items:
                        f.write(json.dumps({
                            "id": str(it.get("id") or ""),
                            "symbol": (it.get("symbol") or "").upper(),
                            "headline": it.get("headline") or "",
                            "datetime": it.get("datetime") or "",
                            "url": it.get("url") or "",
                            "category": it.get("category") or "",
                        }, ensure_ascii=False) + "\n")
                tmp.rename(fp)
                print(f"[setbf] {a:%Y-%m}: {len(items)} items "
                      f"({time.time() - t0:.0f}s)", flush=True)
        finally:
            b.close()


if __name__ == "__main__":
    main()
