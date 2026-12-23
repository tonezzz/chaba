#!/usr/bin/env python3
"""Harvest SET company-page snapshots from the Wayback Machine.

VI value-investor data layer (card set50-factsheet-wayback-history,
parent vi-value-investor). For each SET50 constituent, pull every archived
capture under  set.or.th/<lang>/market/product/stock/quote/<T>/  for the
sub-pages that carry SSR'd fundamentals:

  factsheet                      -> quote.stock.factsheet.highlightData
                                    (point-in-time PE/PB/EV-EBITDA/mcap/52wk)
                                    + .profile (static company attrs)
  financial-statement/*          -> quote.stock.financial.balanceSheet /
                                    incomeStatement / cashFlow — FULL
                                    account-level statements for the latest
                                    filed period AS OF the crawl date
  company-profile/*              -> profile/board/shareholder subtrees
  major-shareholders             -> ownership snapshot

Deep-link lazy /api/set/* calls are NOT in archived HTML (Wayback does not
run JS; live API is Incapsula-walled) — but the financial-statement PAGES
are server-rendered, so fundamentals DO survive in Wayback. Each capture
yields the latest filed period; assembling captures across time rebuilds
the filing timeline.

Layout under data/set50_factsheets/ (gitignored):
  cdx_index.json                        cached CDX rows (key pfx/<lang>/<T>)
  raw/<T>/<lang>__<page>__<ts>.html.gz  original capture (provenance)
  snaps/<T>/<lang>__<page>__<ts>.json   normalized quote subtree + status
  set50_factsheet_panel.jsonl           one flattened row per parsed snap
  harvest_summary.json                  counts/yield per ticker

PANEL AUTHORITY: this panel owns point-in-time factsheet snapshots —
especially valuation/price history predating the live-API window.
Audited IS/BS/CF line items prefer xlsx_panel.jsonl; ratios,
valuation highlights and dividend events prefer
fundamentals_panel.jsonl.

Usage (from experiments/gold-thb-usd-causality/):
  python3 live/fetch_set_factsheets_wayback.py [--tickers AOT,PTT]
      [--langs th,en] [--limit N] [--delay 0.2] [--workers 6]
      [--refresh-cdx] [--no-keep-raw] [--panel-only]
"""
import gzip
import json
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "set50_factsheets"
RAW = OUT / "raw"
SNAPS = OUT / "snaps"
CDX_CACHE = OUT / "cdx_index.json"
PANEL = OUT / "set50_factsheet_panel.jsonl"
SUMMARY = OUT / "harvest_summary.json"
NODE_EXTRACT = Path(__file__).resolve().parent / "nuxt_extract.js"

from fetch_set50_stocks import TICKERS  # noqa: E402  (51 SET50 names)

UA = {"User-Agent": "chaba-lab-collector/1.0 (wayback factsheet harvest)"}
CDX_API = ("https://web.archive.org/cdx/search/cdx?url={url}"
           "&output=json&fl=timestamp,original,statuscode,digest"
           "&filter=statuscode:200&matchType=prefix&collapse=digest")
WB_URL = "https://web.archive.org/web/{ts}id_/{orig}"
LANGS = ("th", "en")

# sub-path (after /quote/<T>/) prefixes worth harvesting
WANTED = ("factsheet", "financial-statement/", "company-profile/",
          "major-shareholders")


def http_get(url, timeout=90, retries=3):
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001 — harvest must survive flakes
            last = e
            time.sleep(2 * (i + 1))
    raise last


def cdx_prefix_rows(lang, ticker, refresh=False):
    """All digest-unique 200 captures under quote/<T>/ for one lang."""
    cache = {}
    if CDX_CACHE.exists() and not refresh:
        try:
            cache = json.loads(CDX_CACHE.read_text())
        except Exception:  # noqa: BLE001
            cache = {}
    key = f"pfx/{lang}/{ticker}"
    if key in cache and cache[key] is not None:
        return cache[key]
    url = (f"set.or.th/{lang}/market/product/stock/quote/{ticker}/")
    api = CDX_API.format(url=urllib.parse.quote(url, safe=""))
    try:
        rows = json.loads(http_get(api, timeout=90))
        out = [{"ts": r[0], "original": r[1], "digest": r[3]}
               for r in rows[1:]]
    except Exception as e:  # noqa: BLE001
        print(f"  !! CDX {key}: {e}")
        out = None  # None = retry next run; [] = genuinely empty
    cache[key] = out
    CDX_CACHE.parent.mkdir(parents=True, exist_ok=True)
    CDX_CACHE.write_text(json.dumps(cache))
    time.sleep(0.4)
    return out


def subpath_of(original, ticker):
    """Path after /quote/<ticker>/ in the archived URL."""
    m = re.search(r"/quote/" + re.escape(ticker) + r"/([^?#]+)",
                  original, re.I)
    return m.group(1) if m else ""


def wanted(sub):
    return (sub == "factsheet"
            or sub.startswith("financial-statement/")
            or sub.startswith("company-profile/")
            or sub == "major-shareholders"
            or sub.startswith("major-shareholders/"))


def slug(sub):
    return sub.replace("/", "__") or "index"


def prune(o):
    """Drop None/empty dict/list recursively — slim stored subtree."""
    if isinstance(o, dict):
        return {k: prune(v) for k, v in o.items()
                if prune(v) not in (None, {}, [])}
    if isinstance(o, list):
        return [prune(v) for v in o]
    return o


def extract_payload(html_path):
    try:
        p = subprocess.run(
            ["node", str(NODE_EXTRACT), str(html_path)],
            capture_output=True, text=True, timeout=120)
    except Exception as e:  # noqa: BLE001
        return False, False, f"node failed: {e}"
    try:
        env = json.loads(p.stdout)
    except Exception:  # noqa: BLE001
        return False, False, f"bad extractor output: {p.stderr[:200]}"
    if env.get("ok"):
        return True, False, env["nuxt"]
    return False, bool(env.get("truncated")), env.get("reason", "?")


def quote_subtree(nuxt):
    st = (nuxt or {}).get("state") or {}
    q = st.get("quote") or {}
    out = {"info": q.get("info")}
    stock = q.get("stock") or {}
    for k, v in stock.items():
        pv = prune(v)
        if pv not in (None, {}, []):
            out[k] = pv
    return out


def period_of(financial):
    """Latest filed period metadata from financial.* subtrees."""
    per = {}
    for stmt in ("balanceSheet", "incomeStatement", "cashFlow"):
        v = (financial or {}).get(stmt) or {}
        if isinstance(v, dict) and v.get("endDate"):
            per[stmt] = {k: v.get(k) for k in
                         ("quarter", "year", "beginDate", "endDate",
                          "fsTypeDescription", "status", "downloadUrl")}
            per[stmt]["accounts"] = len(v.get("accounts") or [])
    lf = (financial or {}).get("lastestFinancial") or {}
    if isinstance(lf, dict) and lf.get("endDate"):
        per["lastestFinancial"] = {k: lf.get(k) for k in
                                   ("quarter", "year", "beginDate",
                                    "endDate", "status", "downloadUrl")}
    return per


def snapshot_record(ticker, lang, sub, ts, original, digest,
                    keep_raw=True):
    """Thread-safe: unique raw/tmp paths per (lang,page,ts)."""
    rec = {"ticker": ticker, "lang": lang, "page": sub,
           "snapshot_ts": ts, "original": original, "digest": digest,
           "snapshot_date": f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}",
           "status": "ok"}
    name = f"{lang}__{slug(sub)}__{ts}"
    raw_file = RAW / ticker / f"{name}.html.gz"
    if keep_raw and raw_file.exists():
        html_bytes = gzip.open(raw_file, "rb").read()
    else:
        try:
            html_bytes = http_get(WB_URL.format(ts=ts, orig=original))
        except Exception as e:  # noqa: BLE001
            rec["status"] = f"download_error: {e}"
            return rec
        if keep_raw:
            raw_file.parent.mkdir(parents=True, exist_ok=True)
            with gzip.open(raw_file, "wb") as f:
                f.write(html_bytes)
        time.sleep(0.3)
    tmp = Path("/tmp") / f"fs_{ticker}_{name}.html"
    tmp.write_bytes(html_bytes)
    ok, trunc, nuxt = extract_payload(tmp)
    tmp.unlink(missing_ok=True)
    if not ok:
        rec["status"] = "truncated" if trunc else f"extract_fail: {nuxt}"
        return rec
    q = quote_subtree(nuxt)
    rec["quote"] = q
    st = (nuxt.get("state") or {})
    fin = ((q.get("financial") or {}))
    rec["periods"] = period_of(fin if isinstance(fin, dict) else {})
    fs = (q.get("factsheet") or {})
    hd = fs.get("highlightData") or {}
    if hd:
        rec["highlight"] = {k: hd.get(k) for k in
                            ("asOfDate", "symbol", "price", "peRatio",
                             "pbRatio", "dividendYield", "paidupCapital",
                             "marketCap", "ev", "ebitda",
                             "evToEbitdaRatio", "ytdTurnoverRatio",
                             "ytdAverageValue", "yearHighPrice",
                             "yearHighDate", "yearLowPrice", "yearLowDate")}
    if sub == "factsheet" and not hd:
        rec["status"] = "no_highlight_data"
    return rec


def flatten(rec):
    h = rec.get("highlight") or {}
    info = (rec.get("quote") or {}).get("info") or {}
    row = {"ticker": rec["ticker"], "lang": rec["lang"],
           "page": rec["page"], "snapshot_ts": rec["snapshot_ts"],
           "snapshot_date": rec["snapshot_date"], "status": rec["status"]}
    for k in ("asOfDate", "symbol", "price", "peRatio", "pbRatio",
              "dividendYield", "paidupCapital", "marketCap", "ev",
              "ebitda", "evToEbitdaRatio", "ytdTurnoverRatio",
              "ytdAverageValue", "yearHighPrice", "yearHighDate",
              "yearLowPrice", "yearLowDate"):
        row[k] = h.get(k)
    for stmt, p in (rec.get("periods") or {}).items():
        row[f"{stmt}_period"] = (
            f"{p.get('year')}-{str(p.get('quarter') or '')} "
            f"{str(p.get('beginDate') or '')[:10]}.."
            f"{str(p.get('endDate') or '')[:10]}")
        row[f"{stmt}_accounts"] = p.get("accounts")
    for k in ("last", "percentChange", "totalVolume", "marketCap",
              "industryName", "nameTH", "nameEN", "marketDateTime"):
        row["q_" + k] = info.get(k)
    return row


def build_panel():
    rows = []
    for f in sorted(SNAPS.glob("*/*.json")):
        try:
            rec = json.loads(f.read_text())
        except Exception:  # noqa: BLE001
            continue
        rows.append(flatten(rec))
    PANEL.parent.mkdir(parents=True, exist_ok=True)
    with PANEL.open("w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    ok = sum(1 for r in rows if r["status"] == "ok")
    print(f"panel: {len(rows)} rows ({ok} ok) -> {PANEL}")
    return rows


def main():
    args = sys.argv[1:]
    def opt(name, default=None):
        return args[args.index(name) + 1] if name in args else default
    tickers = opt("--tickers")
    tickers = (tickers.replace(",", " ").split()
               if tickers else list(TICKERS))
    langs = (opt("--langs", "th,en")).split(",")
    limit = int(opt("--limit", "0") or 0)
    delay = float(opt("--delay", "0.2") or 0.2)
    workers = int(opt("--workers", "6") or 6)
    refresh = "--refresh-cdx" in args
    keep_raw = "--no-keep-raw" not in args

    if "--panel-only" in args:
        build_panel()
        return

    summary = {"queued": 0, "ok": 0, "with_highlight": 0,
               "with_periods": 0, "truncated": 0, "errors": 0,
               "pages": {}, "per_ticker": {}}
    processed = 0
    for lang in langs:
        for t in tickers:
            rows = cdx_prefix_rows(lang, t, refresh=refresh)
            if rows is None:
                continue
            jobs = []
            for r in rows:
                sub = subpath_of(r["original"], t)
                if wanted(sub):
                    jobs.append((sub, r))
            if not jobs:
                continue
            summary["queued"] += len(jobs)
            pending = []
            for sub, r in sorted(jobs, key=lambda j: j[1]["ts"]):
                name = f"{lang}__{slug(sub)}__{r['ts']}"
                out_file = SNAPS / t / f"{name}.json"
                if out_file.exists():
                    processed += 1
                    continue
                pending.append((sub, r, name, out_file))
            if limit:
                pending = pending[:max(0, limit - processed)]

            def work(item):
                sub, r, name, _ = item
                rec = snapshot_record(t, lang, sub, r["ts"],
                                      r["original"], r.get("digest"),
                                      keep_raw)
                time.sleep(delay)
                return item, rec

            with ThreadPoolExecutor(max_workers=workers) as ex:
                for (sub, r, name, out_file), rec in ex.map(work, pending):
                    out_file.parent.mkdir(parents=True, exist_ok=True)
                    out_file.write_text(
                        json.dumps(rec, ensure_ascii=False))
                    processed += 1
                    st = rec["status"]
                    pt = summary["per_ticker"].setdefault(
                        t, {"ok": 0, "truncated": 0, "errors": 0})
                    summary["pages"][sub] = \
                        summary["pages"].get(sub, 0) + 1
                    if st == "ok":
                        summary["ok"] += 1
                        pt["ok"] += 1
                        if rec.get("highlight", {}).get("asOfDate"):
                            summary["with_highlight"] += 1
                        if rec.get("periods"):
                            summary["with_periods"] += 1
                    elif st == "truncated":
                        summary["truncated"] += 1
                        pt["truncated"] += 1
                    else:
                        summary["errors"] += 1
                        pt["errors"] += 1
                    if processed % 25 == 0:
                        print(f"  {processed} done ok={summary['ok']} "
                              f"hd={summary['with_highlight']} "
                              f"per={summary['with_periods']} "
                              f"trunc={summary['truncated']} "
                              f"err={summary['errors']}", flush=True)
            print(f"[{lang}/{t}] {len(jobs)} pages queued "
                  f"(processed {processed})", flush=True)
            if limit and processed >= limit:
                break
        if limit and processed >= limit:
            break

    SUMMARY.write_text(json.dumps(summary, indent=1))
    build_panel()
    print(f"summary -> {SUMMARY}")


if __name__ == "__main__":
    main()
