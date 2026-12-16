#!/usr/bin/env python3
"""Fetch Thailand monthly trade statistics -> data/moc_trade_monthly.csv.

Card lab-macro-release-events (OPS-2596 increment 5). Tony ask: evaluate
how Thailand export increases historically affected stocks; collect +
catalog government trade reports for the trade project.

Primary source: tradereport.moc.go.th public JSON API (documented at
/opendata/summarycountries — the same 'API Trade overview' the MOC
open-data pages advertise). One request per (year, month) returns all
~271 partner-country rows with USD+THB export/import/balance values and
year-to-date accumulators.

  GET /api/summarycountries?year=YYYY&month=M&limit=0
  GET /api/exportharmonizecountries?year=YYYY&month=M&hs_code=CC&limit=0
      (optional commodity breadth; HS chapter totals = sum over partners)

Release dates: /en|/th/documentpublish table ("Table of publication of
Thai international trade statistics") — scraped to
data/moc_trade_releases.csv. Releases are ~24-28th of month M+1 for
data month M (NOT the 5th-8th the card spec guessed — verified from the
official table 2022-2026).

Fallback chain per card spec (all probed 2026-12-16):
  1. dataservices.mof.go.th/export/csv/menu6  -> 503 whole-domain down
  2. dataapi.moc.go.th/summary-countries      -> {"error":"Bad Request."}
     for all tried param combos
  3. tradereport.moc.go.th/api/*              -> WORKS (this script)
  4. gdcatalog.go.th CKAN                     -> catalog only, resources
     point back to the dead MOF host

Outputs (data/, gitignored):
  moc_trade_raw/YYYY-MM.json          raw per-month API payloads
  moc_trade_raw/chapter_<CC>_YYYY-MM.json   raw HS-chapter payloads
  moc_trade_monthly.csv               one row per data month:
      date, exports_thb, exports_usd, imports_thb, imports_usd,
      balance_usd, n_countries,
      exports_yoy_pct, imports_yoy_pct,
      breadth_pos_country (share of partners w/ export y/y > 0),
      breadth_pos_chapter (share of fetched HS chapters w/ y/y > 0)
  moc_trade_releases.csv              data_month,pub_date,pub_time
      scraped from the documentpublish table

Run: python3 fetch_moc_trade.py [--from 2019-01] [--to 2026-10]
     [--chapters 84,85,...] [--sleep 0.25]
"""
import csv
import json
import os
import re
import sys
import time
import urllib.request
import urllib.error
from datetime import date

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "data")
RAW = os.path.join(OUT, "moc_trade_raw")
API = "https://tradereport.moc.go.th/api"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-lab-collector"}

# HS chapters worth tracking for export breadth (Thailand's big ones).
DEFAULT_CHAPTERS = ["09", "27", "30", "39", "40", "61", "62", "72", "73",
                    "84", "85", "87"]

MONTHS_EN = {m: i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July",
     "August", "September", "October", "November", "December"], 1)}
MONTHS_TH = {"มกราคม": 1, "กุมภาพันธ์": 2, "มีนาคม": 3, "เมษายน": 4,
             "พฤษภาคม": 5, "มิถุนายน": 6, "กรกฎาคม": 7,
             "สิงหาคม": 8, "กันยายน": 9, "ตุลาคม": 10, "พฤศจิกายน": 11,
             "ธันวาคม": 12}


def http_get(url, timeout=60, retries=4):
    for a in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if (e.code == 429 or e.code >= 500) and a < retries - 1:
                time.sleep(5 * (a + 1))
                continue
            raise
        except Exception:
            if a < retries - 1:
                time.sleep(2 * (a + 1))
                continue
            raise
    return None


def api(path, params, timeout=60):
    q = "&".join(f"{k}={v}" for k, v in params.items())
    return json.loads(http_get(f"{API}/{path}?{q}", timeout=timeout))


def month_iter(y0, m0, y1, m1):
    y, m = y0, m0
    while (y, m) <= (y1, m1):
        yield y, m
        m += 1
        if m > 12:
            y, m = y + 1, 1


def fnum(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return 0.0


# ------------------------------------------------------------- releases

def _parse_pub_date(s):
    """'Friday, 23 January 2026' or 'วันศุกร์ที่ 23 มกราคม พ.ศ.2569' -> ISO."""
    s = re.sub(r"\s+", " ", s).strip()
    m = re.search(r"(\d{1,2})\s+([A-Za-z]+|[^\s]+)\s+(พ\.\s?ศ\.\s?)?(\d{4})", s)
    if not m:
        return None
    day, mon, _, yr = m.groups()
    mon = mon.strip()
    mm = MONTHS_EN.get(mon) or MONTHS_TH.get(mon)
    if mm is None:
        return None
    year = int(yr)
    if "พ.ศ." in s:
        year -= 543
    try:
        return date(year, mm, int(day)).isoformat()
    except ValueError:
        return None


def _parse_month_info(s):
    """'October 2026' / 'ตุลาคม 2569' / 'January 2025 - June 2025' ->
    (y, m) for SINGLE-month rows only, else None."""
    s = re.sub(r"\s+", " ", s).strip()
    if "-" in s:
        return None  # range / annual consolidated row
    parts = s.split()
    if len(parts) != 2:
        return None
    name, yr = parts
    mm = MONTHS_EN.get(name) or MONTHS_TH.get(name)
    if mm is None:
        return None
    year = int(yr)
    if year > 2400:      # พ.ศ. year written bare
        year -= 543
    return year, mm


def fetch_releases():
    """Scrape documentpublish (en + th) -> {data_month_iso: (pub_date,
    pub_time, label)}."""
    rel = {}
    for lang in ("en", "th"):
        url = f"https://tradereport.moc.go.th/{lang}/documentpublish"
        html = http_get(url, timeout=60).decode("utf-8", "replace")
        for r in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S):
            cells = [re.sub(r"<[^>]+>", "", c).strip()
                     for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>",
                                         r, re.S)]
            if len(cells) < 3 or not re.match(r"^\d+\.?$", cells[0]):
                continue
            ym = _parse_month_info(cells[1])
            pd_ = _parse_pub_date(cells[2])
            if not ym or not pd_:
                continue
            key = f"{ym[0]:04d}-{ym[1]:02d}"
            rel.setdefault(key, (pd_, cells[3] if len(cells) > 3 else "",
                                 cells[1]))
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "moc_trade_releases.csv"), "w",
              newline="") as f:
        w = csv.writer(f)
        w.writerow(["data_month", "pub_date", "pub_time", "label"])
        for k in sorted(rel):
            w.writerow([k, *rel[k]])
    print(f"releases: {len(rel)} monthly rows -> moc_trade_releases.csv")
    return rel


# ---------------------------------------------------------------- fetch

def fetch_month(y, m, sleep):
    """Return (month_iso, rows) for one data month; [] rows if none."""
    cache = os.path.join(RAW, f"{y:04d}-{m:02d}.json")
    os.makedirs(RAW, exist_ok=True)
    if os.path.exists(cache):
        return f"{y:04d}-{m:02d}", json.load(open(cache))
    rows = api("summarycountries",
               {"year": y, "month": m, "limit": 0}, timeout=90)
    if rows:
        with open(cache, "w") as f:
            json.dump(rows, f)
    time.sleep(sleep)
    return f"{y:04d}-{m:02d}", rows or []


def fetch_chapter(y, m, ch, sleep):
    cache = os.path.join(RAW, f"chapter_{ch}_{y:04d}-{m:02d}.json")
    if os.path.exists(cache):
        return json.load(open(cache))
    rows = api("exportharmonizecountries",
               {"year": y, "month": m, "hs_code": ch, "limit": 0},
               timeout=90)
    if rows:
        with open(cache, "w") as f:
            json.dump(rows, f)
    time.sleep(sleep)
    return rows or []


def aggregate(rows):
    """Sum per-country rows -> month totals + breadth numerator."""
    ex_usd = ex_thb = im_usd = im_thb = 0.0
    n = 0
    for r in rows:
        ex_usd += fnum(r.get("value_usd_export"))
        ex_thb += fnum(r.get("value_baht_export"))
        im_usd += fnum(r.get("value_usd_import"))
        im_thb += fnum(r.get("value_baht_import"))
        n += 1
    return dict(exports_usd=ex_usd, exports_thb=ex_thb,
                imports_usd=im_usd, imports_thb=im_thb,
                balance_usd=ex_usd - im_usd, n_countries=n)


def chapter_total(rows):
    return sum(fnum(r.get("value_usd")) for r in rows)


def main():
    args = sys.argv[1:]
    y0, m0 = 2019, 1
    y1, m1 = date.today().year, date.today().month - 1
    for i, a in enumerate(args):
        if a == "--from":
            y0, m0 = map(int, args[i + 1].split("-"))
        elif a == "--to":
            y1, m1 = map(int, args[i + 1].split("-"))
        elif a == "--chapters":
            pass  # handled below via global
    chapters = DEFAULT_CHAPTERS
    if "--chapters" in args:
        chapters = args[args.index("--chapters") + 1].split(",")
    sleep = 0.25
    if "--sleep" in args:
        sleep = float(args[args.index("--sleep") + 1])

    releases = fetch_releases()

    months = list(month_iter(y0, m0, y1, m1))
    store = {}
    for y, m in months:
        try:
            key, rows = fetch_month(y, m, sleep)
        except Exception as ex:
            print(f"{y:04d}-{m:02d}: {type(ex).__name__} {ex}",
                  flush=True)
            continue
        if not rows:
            print(f"{key}: no data", flush=True)
            continue
        agg = aggregate(rows)
        agg["date"] = key
        # per-partner export values for breadth
        store[key] = {"agg": agg, "partners": {
            r["country_code"]: fnum(r.get("value_usd_export"))
            for r in rows}}
        print(f"{key}: exp_usd={agg['exports_usd']/1e9:.1f}bn "
              f"imp_usd={agg['imports_usd']/1e9:.1f}bn "
              f"n={agg['n_countries']}", flush=True)

    # commodity chapters (only for months with data) — parallel fetch,
    # cache-aware; 6 workers is polite for a government API
    from concurrent.futures import ThreadPoolExecutor
    ch_tot = {k: {} for k in store}
    tasks = [(ch, y, m, f"{y:04d}-{m:02d}")
             for ch in chapters for y, m in months
             if f"{y:04d}-{m:02d}" in store]

    def _one(t):
        ch, y, m, key = t
        try:
            rows = fetch_chapter(y, m, ch, 0)
            return key, ch, chapter_total(rows)
        except Exception as ex:
            print(f"  chapter {ch} {key}: {type(ex).__name__} "
                  f"{ex} — skipping", flush=True)
            return key, ch, 0.0

    done = 0
    with ThreadPoolExecutor(max_workers=6) as exr:
        for key, ch, tot in exr.map(_one, tasks):
            ch_tot[key][ch] = tot
            done += 1
            if done % 200 == 0:
                print(f"  chapters {done}/{len(tasks)}", flush=True)
    print("chapters done", flush=True)

    # y/y + breadth
    out_rows = []
    keys = sorted(store)
    for i, key in enumerate(keys):
        y, m = int(key[:4]), int(key[5:7])
        py, pm = (y - 1, m)
        pkey = f"{py:04d}-{pm:02d}"
        a = store[key]["agg"]
        row = {"date": key, **{k: a[k] for k in
               ("exports_thb", "exports_usd", "imports_thb",
                "imports_usd", "balance_usd", "n_countries")}}
        prev = store.get(pkey, {}).get("agg")
        if prev and prev["exports_usd"]:
            row["exports_yoy_pct"] = round(
                100 * (a["exports_usd"] / prev["exports_usd"] - 1), 3)
            row["imports_yoy_pct"] = round(
                100 * (a["imports_usd"] / prev["imports_usd"] - 1), 3)
        else:
            row["exports_yoy_pct"] = row["imports_yoy_pct"] = ""
        # country breadth: share of partners whose export y/y > 0
        ppartners = store.get(pkey, {}).get("partners", {})
        if ppartners:
            pos = tot = 0
            for c, v in store[key]["partners"].items():
                pv = ppartners.get(c)
                if pv and pv > 0 and v > 0:
                    tot += 1
                    if v > pv:
                        pos += 1
            row["breadth_pos_country"] = round(pos / tot, 4) if tot else ""
        else:
            row["breadth_pos_country"] = ""
        # chapter breadth
        pch = ch_tot.get(pkey, {})
        cur = ch_tot.get(key, {})
        if pch and cur:
            pos = tot = 0
            for ch, v in cur.items():
                pv = pch.get(ch)
                if pv and pv > 0 and v > 0:
                    tot += 1
                    if v > pv:
                        pos += 1
            row["breadth_pos_chapter"] = round(pos / tot, 4) if tot else ""
        else:
            row["breadth_pos_chapter"] = ""
        pub = releases.get(key)
        row["pub_date"] = pub[0] if pub else ""
        row["pub_time"] = pub[1] if pub else ""
        out_rows.append(row)

    cols = ["date", "exports_thb", "exports_usd", "imports_thb",
            "imports_usd", "balance_usd", "n_countries",
            "exports_yoy_pct", "imports_yoy_pct",
            "breadth_pos_country", "breadth_pos_chapter",
            "pub_date", "pub_time"]
    with open(os.path.join(OUT, "moc_trade_monthly.csv"), "w",
              newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(out_rows)
    print(f"wrote {len(out_rows)} months -> data/moc_trade_monthly.csv")


if __name__ == "__main__":
    main()
