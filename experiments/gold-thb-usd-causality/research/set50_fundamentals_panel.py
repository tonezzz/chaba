#!/usr/bin/env python3
"""set50_fundamentals_panel.py — quarterly point-in-time fundamentals panel.

Card set50-filings-fundamentals-extract (enables God set-fundamental-value).
Turns the harvested SET factsheet store into one row per
(ticker, calendar-quarter-end snapshot): the fundamentals that were
PUBLICLY FILED on or before that date — no lookahead.

INPUTS (--data, default experiment data dir):
  set50_factsheets/xlsx_panel.jsonl         audited filing IS/BS/CF
      (parse_set_filings_xlsx.py; authoritative for statements)
  set50_factsheets/xlsx_panel_is_patch.jsonl  optional re-parse patch
      (service-revenue predicate fix for BEM/TLI/QTCG)
  set50_factsheets/fundamentals_panel.jsonl SET API payloads
      (stock_divhist dividends, highlight paidupCapital, ...)
      ALSO the fallback fundamentals source: factsheet_fin_{is,bs,cf}
      rows cover tickers/periods the filing-zip harvest missed
      (e.g. MRDIYT/TFG/THAI — SET50 members added after the backfill).
      API 6xx amounts are thousand THB -> x1000 = baht; eps stays
      baht/share. Filing stamp decoded from the row's downloadUrl zip
      name (same DDMMYYYYHHMMSS scheme).
  set50_factsheets/filing_urls_pre2023.jsonl  zip -> SET disclosure date
      (every filing zip name also embeds DDMMYYYYHHMMSS — used as
      fallback so 100% of xlsx rows get a filing stamp)
  set50_stocks/<T>.csv, set50.csv           daily closes (data tier)
  set_pit_stocks/<T>.csv                    fallback closes for names
      missing from set50_stocks (e.g. MRDIYT/TFG/THAI)
  set_constituents_pit.csv                  SET50/SET100 membership ->
      in_set50 flag per snapshot

OUTPUTS:
  data/set50_fundamentals_panel.parquet|csv   the panel
  data/set50_factsheets/set50_fundamentals_panel.manifest.json  provenance

ROW SEMANTICS (snapshot panel, vi_value_panel conventions):
  date            last SET trading day of the calendar quarter
  *_ttm           trailing-twelve-month flows solved from filed
                  single-quarter/YTD/FY observations (Thai-YTD
                  convention; see vi_value_panel.solve_sq)
  *_q             latest reported single quarter (same solve)
  *_ytd           latest filed cumulative-from-January report
                  (Q1/6M/9M/FY obs) — the only flow view available
                  for fs-fallback tickers whose API window lacks
                  Q1/6M periods; *_growth_ytd_yoy compares same
                  coverage YoY
  equity_*        latest filed balance-sheet snapshot (as-of, not TTM)
  pe/pb/roe_ttm   derived at the snapshot: mktcap = close * shares
  dividend_yield  TTM cash DPS / close
  *_filed_through PIT stamp: max filing date among that statement's
                  filed versions incorporated at the snapshot
  is_end/bs_end   period-end dates backing the TTM / balance sheet
  in_set50        ticker was a SET50 constituent at `date`
                  (set_constituents_pit.csv)

Coverage is bounded by the SET factsheet window (~filings disclosed
since 2021-12; ~5 recent filings per ticker) — expect ~3-4y of usable
TTM history, not decades. Documented limitation, same as
vi_value_panel.

Usage:
  set50_fundamentals_panel.py [--data DIR] [--from 2022-01-01]
      [--to DATE] [--out PREFIX] [--manifest PATH]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from bisect import bisect_right
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import vi_value_panel as vv  # noqa: E402  (PIT engine + loaders)

FACT = vv.FACT
MAX_PX_STALE_DAYS = vv.MAX_PX_STALE_DAYS

ZIP_TS = re.compile(
    r".*FIN(\d{2})(\d{2})(\d{4})(\d{2})(\d{2})(\d{2})\d+T\.zip$")
QEND_MD = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}


def zip_filing_ts(zname):
    """Decode DDMMYYYYHHMMSS embedded in a SET filing zip name.

    Verified 2026-12-31 against filing_urls_pre2023.jsonl: the embedded
    stamp is the SET disclosure datetime (Asia/Bangkok). Returns a
    'YYYY-MM-DD HH:MM:SS' string or None."""
    m = ZIP_TS.match(zname or "")
    if not m:
        return None
    dd, mm, yy, hh, mi, ss = m.groups()
    return "%s-%s-%s %s:%s:%s" % (yy, mm, dd, hh, mi, ss)


def load_filing_dates_full(data: Path) -> dict:
    """source_zip -> filing date. filing_urls_pre2023.jsonl first (date
    granularity, covers restatements/duplicates); zip-name timestamp
    fills every remaining gap."""
    out = {}
    f = data / FACT / "filing_urls_pre2023.jsonl"
    if f.exists():
        for line in open(f):
            r = json.loads(line)
            name = r.get("file_name") or (r.get("url") or "").rsplit(
                "/", 1)[-1]
            fd = r.get("filing_date")
            if name and fd:
                fd_d = vv.d(fd)
                if name not in out or (fd_d and fd_d < out[name]):
                    out[name] = fd_d
    n_zip = 0
    xfp = data / FACT / "xlsx_panel.jsonl"
    if xfp.exists():
        for line in open(xfp):
            r = json.loads(line)
            z = r.get("source_zip")
            if not z or z in out:
                continue
            ts = zip_filing_ts(z)
            if ts:
                out[z] = vv.d(ts)
                n_zip += 1
    print(f"filing dates: {len(out)} zips mapped "
          f"({n_zip} recovered from zip-name timestamps)",
          file=sys.stderr)
    return out


def filed_through(stmt_obs, asof: date):
    """Max filing date among versions selected (latest <= asof) across
    all period observations of one statement — the 'data filed through'
    PIT stamp for that statement at the snapshot."""
    best = None
    for vers in stmt_obs.values():
        if not vers:
            continue
        dates = [v[0] for v in vers]
        i = bisect_right(dates, asof) - 1
        if i >= 0 and (best is None or vers[i][0] > best):
            best = vers[i][0]
    return best


def latest_sq_multi(is_obs, metrics, asof):
    """Latest reported single-quarter value per metric.

    Solves each fiscal year's single quarters at `asof` (same machinery
    as TtmEngine/solve_sq) and returns the newest (fy, q) holding a
    value per metric: {metric: (fy, q, endDate, value)}."""
    fys = sorted({int(ed[:4]) for (ed, _c) in is_obs})
    best = {m: None for m in metrics}
    for fy in fys:
        fobs = {m: {} for m in metrics}
        for (ed, cov), vers in is_obs.items():
            if int(ed[:4]) != fy or cov is None or cov[0] == "A":
                continue
            for m in metrics:
                c = (cov[0], cov[1])
                if c in fobs[m]:
                    continue
                mm = vv.versions_at(vers, asof)
                v = mm.get(m) if mm else None
                if v is not None:
                    fobs[m][c] = v
        for m in metrics:
            if not fobs[m]:
                continue
            sq = vv.solve_sq(fobs[m])
            for qi, v in enumerate(sq):
                if v is None:
                    continue
                cur = best[m]
                if cur is None or (fy, qi + 1) > (cur[0], cur[1]):
                    best[m] = (fy, qi + 1, "%d-%s" % (fy, QEND_MD[qi + 1]),
                               v)
    return best


def latest_ytd(is_obs, metrics, asof):
    """Latest filed YTD-cumulative IS observation per metric.

    Considers only coverage (1, b) — cumulative-from-January reports
    (Q1/6M/9M/FY). Returns {metric: (endDate, value, endDate_ly,
    value_ly)} where *_ly is the same coverage one year earlier (for
    YoY growth)."""
    ytd = {m: {} for m in metrics}   # metric -> {(ed, cov): value}
    for (ed, cov), vers in is_obs.items():
        if not (isinstance(cov, tuple) and len(cov) == 2
                and cov[0] == 1):
            continue
        for m in metrics:
            mm = vv.versions_at(vers, asof)
            v = mm.get(m) if mm else None
            if v is not None:
                ytd[m][(ed, cov)] = v
    out = {}
    for m in metrics:
        keys = sorted(ytd[m])
        if not keys:
            out[m] = (None, None, None, None)
            continue
        ed, cov = keys[-1]
        try:
            ly_ed = "%d-%s" % (int(ed[:4]) - 1, ed[5:])
        except ValueError:
            ly_ed = None
        ly = (ly_ed, cov) if ly_ed else None
        out[m] = (ed, ytd[m][(ed, cov)],
                  ly_ed if ly in ytd[m] else None,
                  ytd[m].get(ly) if ly else None)
    return out


def quarter_end_dates(cal: pd.DatetimeIndex, start: date,
                      end: date) -> list:
    """Actual last trading day of each calendar quarter within range."""
    s = pd.Series(cal, index=cal)
    out = []
    for _key, grp in s.groupby([s.dt.year, s.dt.quarter]):
        dmax = grp.index.max().date()
        if start <= dmax <= end:
            out.append(dmax)
    return sorted(out)


def load_set50_membership(data: Path):
    """-> {ticker: [(valid_from, valid_to_or_None)]} for index == SET50."""
    f = data / "set_constituents_pit.csv"
    mem = defaultdict(list)
    if not f.exists():
        return mem
    df = pd.read_csv(f, dtype=str).fillna("")
    for _, r in df.iterrows():
        if r.get("index") != "SET50":
            continue
        vf = vv.d(r.get("valid_from"))
        vt = vv.d(r.get("valid_to")) if r.get("valid_to") else None
        if vf:
            mem[r["symbol"]].append((vf, vt))
    for t in mem:
        mem[t].sort()
    return mem


def in_set50(mem, ticker, asof):
    for vf, vt in mem.get(ticker, []):
        if vf <= asof and (vt is None or asof <= vt):
            return True
        if vf > asof:
            break
    return False


def _iso(x):
    return x.isoformat() if isinstance(x, date) else x


# ---- API factsheet_fin_* fallback -------------------------------------
# endpoint -> (statement, metric fields, amount scale). API 6xx amounts
# are thousand THB; eps (634) is already baht/share.
FS_SOURCES = {
    "factsheet_fin_is": ("income_statement",
                         ("total_revenue", "net_profit_parent", "eps"),
                         1000.0),
    "factsheet_fin_bs": ("balance_sheet",
                         ("equity_parent", "total_assets",
                          "total_liabilities"), 1000.0),
    "factsheet_fin_cf": ("cash_flow", ("ocf",), 1000.0),
}
FSTYPE_RANK = {"C": 0, "U": 1, "E": 2}


def _q_of_month(m):
    return (m + 2) // 3


def fs_coverage(begin, end):
    """fs row beginDate/endDate -> (q_start, q_end) within calendar FY.

    API periods are YTD-cumulative (Q1=3M, 6M, 9M, Q9=FY), so begin is
    always January; the pair still derives correctly if a filer reports
    a mid-year stub."""
    if not begin or not end:
        return None
    try:
        bm = int(begin[5:7])
        em = int(end[5:7])
    except (ValueError, IndexError):
        return None
    if em not in vv.QTR_OF_MONTH:
        return None
    return (_q_of_month(bm), vv.QTR_OF_MONTH[em])


def load_fs_fallback(data: Path, fdates: dict):
    """fundamentals_panel.jsonl factsheet_fin_* rows ->
    {ticker: {stmt: {(endDate, cov): [(filing_date, metrics)]}}}.

    Only keys NOT already present in the xlsx panel are emitted (xlsx
    stays authoritative); within fs rows the best fsType per key wins
    (C consolidated > U uncons > E)."""
    obs = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    cand = defaultdict(dict)  # (t, stmt, ed, cov) -> (rank, fd, metrics)
    f = data / FACT / "fundamentals_panel.jsonl"
    if not f.exists():
        return obs
    for line in open(f):
        r = json.loads(line)
        if r.get("kind") != "fs":
            continue
        src = FS_SOURCES.get(r.get("endpoint"))
        if not src:
            continue
        stmt, fields, scale = src
        ed = (r.get("endDate") or "")[:10]
        if not ed:
            continue
        cov = None if stmt == "balance_sheet" \
            else fs_coverage(r.get("beginDate"), r.get("endDate"))
        if stmt != "balance_sheet" and cov is None:
            continue
        dl = r.get("downloadUrl") or ""
        zname = dl.rsplit("/", 1)[-1].split("?")[0]
        fd = fdates.get(zname) or vv.d(zip_filing_ts(zname) or "")
        if fd is None:
            continue
        metrics = {}
        for m in fields:
            v = r.get(m)
            if v is None:
                continue
            try:
                v = float(v)
            except (TypeError, ValueError):
                continue
            metrics[m] = v if m == "eps" else v * scale
        if not metrics:
            continue
        key = (r["ticker"], stmt, ed, cov)
        rank = FSTYPE_RANK.get(r.get("fsType"), 9)
        cur = cand.get(key)
        if cur is None or rank < cur[0]:
            cand[key] = (rank, fd, metrics)
    for (t, stmt, ed, cov), (_rank, fd, metrics) in cand.items():
        obs[t][stmt][(ed, cov)].append((fd, metrics))
    for t in obs.values():
        for stmt in t.values():
            for vers in stmt.values():
                vers.sort(key=lambda x: x[0])
    return obs


def add_fs_fallback(panel, data: Path, fdates: dict,
                    allowed_new=None):
    """Merge API fs obs into `panel` for (ticker, stmt, endDate, cov)
    keys the xlsx harvest does not already cover.

    Tickers absent from the xlsx panel are admitted only if in
    `allowed_new` (SET50-ever members) — keeps the panel scoped to the
    SET universe instead of all ~900 API names. Returns counts."""
    fs = load_fs_fallback(data, fdates)
    added = skipped = skipped_t = 0
    for t, stmts in fs.items():
        if t not in panel and (allowed_new is None or t not in allowed_new):
            skipped_t += 1
            continue
        for stmt, keys in stmts.items():
            tgt = panel[t].setdefault(stmt, {})
            for k, vers in keys.items():
                if k in tgt:
                    skipped += 1
                    continue
                tgt[k] = vers
                added += 1
    print(f"fs fallback: +{added} obs keys ({skipped} already covered "
          f"by xlsx; {skipped_t} non-universe tickers skipped)",
          file=sys.stderr)
    return added, skipped


def apply_xlsx_patch(panel, data: Path, fdates: dict):
    """Merge xlsx_panel_is_patch.jsonl into the obs panel.

    The patch is a re-parse of a ticker subset's filing zips with an
    updated revenue predicate (adds "รายได้จากการให้บริการ" — service
    revenue used by BEM/TLI). Rows share the xlsx_panel schema; each
    patch version fills None metrics on the version filed by the same
    zip, or appends a new (fd, metrics) version when the re-parse
    recovered a row the original pass missed. Returns (filled,
    versions_added)."""
    pf = data / FACT / "xlsx_panel_is_patch.jsonl"
    if not pf.exists():
        return 0, 0
    metrics_of = {"income_statement": vv.IS_METRICS,
                  "balance_sheet": vv.BS_METRICS,
                  "cash_flow": vv.CF_METRICS}
    filled = added = 0
    for line in open(pf):
        r = json.loads(line)
        stmt = r.get("statement")
        fields = metrics_of.get(stmt)
        ed = r.get("endDate")
        if fields is None or not ed:
            continue
        fd = fdates.get(r.get("source_zip") or "") \
            or vv.d(zip_filing_ts(r.get("source_zip")) or "")
        if fd is None:
            continue
        cov = None if stmt == "balance_sheet" \
            else vv.label_coverage(r.get("period"), ed)
        if stmt != "balance_sheet" and cov is None:
            continue
        metrics = {m: r.get(m) for m in fields}
        vers = panel[r["ticker"]][stmt].setdefault((ed, cov), [])
        hit = next((v for v in vers if v[0] == fd), None)
        if hit is not None:
            if any(metrics[m] is not None and hit[1].get(m) is None
                   for m in fields):
                for m in fields:
                    if metrics[m] is not None and hit[1].get(m) is None:
                        hit[1][m] = metrics[m]
                filled += 1
        else:
            vers.append((fd, metrics))
            vers.sort(key=lambda x: x[0])
            added += 1
    print(f"xlsx patch: {filled} versions filled, {added} versions added",
          file=sys.stderr)
    return filled, added


def load_prices_with_fallback(data: Path):
    """vv.load_prices + set_pit_stocks fallback for names absent from
    set50_stocks (MRDIYT/TFG/THAI are SET50 members missing there)."""
    px, bench = vv.load_prices(data)
    pit = data / "set_pit_stocks"
    added = []
    if pit.exists():
        for f in sorted(pit.glob("*.csv")):
            t = f.stem
            if t in px:
                continue
            try:
                df = pd.read_csv(f, parse_dates=["date"]) \
                    .set_index("date")
                px[t] = df["close"].astype(float).sort_index()
                added.append(t)
            except Exception:
                continue
    if added:
        print(f"price fallback: +{len(added)} tickers from "
              f"set_pit_stocks ({', '.join(added[:8])}"
              f"{'...' if len(added) > 8 else ''})", file=sys.stderr)
    return px, bench


def build_panel(data: Path, start: date, end: date):
    fdates = load_filing_dates_full(data)
    panel = vv.load_xlsx(data, fdates)
    patch_filled, patch_added = apply_xlsx_patch(panel, data, fdates)
    amb_log = vv.resolve_coverage(panel)
    membership = load_set50_membership(data)
    set50_ever = set(membership)
    fs_added, fs_skipped = add_fs_fallback(panel, data, fdates,
                                           allowed_new=set50_ever)
    divs = vv.load_dividends(data)
    shares = vv.load_shares(data)
    px, bench = load_prices_with_fallback(data)

    cal = bench.index
    qends = quarter_end_dates(cal, start, end)
    print(f"quarter-end snapshots: {len(qends)} "
          f"({qends[0]} .. {qends[-1]})", file=sys.stderr)

    rows = []
    for t in sorted(panel):
        if t not in px:
            continue
        sh = shares.get(t)
        pxs = px[t]
        pxd = pxs.index
        panel_t = panel[t]
        is_eng = vv.TtmEngine(panel_t.get("income_statement", {}))
        cf_eng = vv.TtmEngine(panel_t.get("cash_flow", {}))
        is_obs = panel_t.get("income_statement", {})
        bs_obs = panel_t.get("balance_sheet", {})
        cf_obs = panel_t.get("cash_flow", {})
        for sd in qends:
            i = pxd.searchsorted(pd.Timestamp(sd), side="right") - 1
            if i < 0:
                continue
            pdate = pxd[i].date()
            price = float(pxs.iloc[i])
            stale = (sd - pdate).days
            if stale > MAX_PX_STALE_DAYS:
                continue
            np_res = is_eng.ttm("net_profit_parent", sd)
            is_end, np_ttm = np_res if np_res else (None, None)
            rev_ttm = rev_ttm_ly = np_ttm_ly = None
            if is_end:
                try:
                    ly = "%d-%s" % (int(is_end[:4]) - 1, is_end[5:])
                except ValueError:
                    ly = None
                rev_ttm = is_eng.ttm_at("total_revenue", sd, is_end)
                np_ttm_ly = is_eng.ttm_at("net_profit_parent", sd, ly) \
                    if ly else None
                rev_ttm_ly = is_eng.ttm_at("total_revenue", sd, ly) \
                    if ly else None
            eps_res = is_eng.ttm("eps", sd)
            eps_ttm = eps_res[1] if eps_res else None
            ocf_res = cf_eng.ttm("ocf", sd)
            ocf_end, ocf_ttm = ocf_res if ocf_res else (None, None)
            bs_ed, bs = vv.latest_bs(panel_t, sd)
            eq = bs.get("equity_parent") if bs else None
            ta = bs.get("total_assets") if bs else None
            tl = bs.get("total_liabilities") if bs else None
            # latest filed YTD-cumulative obs (covers fs-only tickers
            # whose API window lacks Q1/6M singles -> no TTM solve)
            lytd = latest_ytd(
                is_obs, ("total_revenue", "net_profit_parent", "eps"),
                sd)
            if (eq is None and np_ttm is None and rev_ttm is None
                    and lytd["total_revenue"][1] is None):
                continue

            # latest reported single quarter (IS obs as of sd)
            lq = latest_sq_multi(
                is_obs,
                ("total_revenue", "net_profit_parent", "eps"), sd)

            mktcap = price * sh if sh else None
            row = {
                "ticker": t, "date": sd.isoformat(),
                "quarter": "Q%d-%d" % ((sd.month + 2) // 3, sd.year),
                "price": price, "px_date": pdate.isoformat(),
                "px_stale_days": stale,
                "shares": sh, "mktcap_thb": mktcap,
                "is_end": is_end, "bs_end": bs_ed,
                "revenue_ttm": rev_ttm, "net_profit_ttm": np_ttm,
                "eps_ttm": eps_ttm, "ocf_ttm": ocf_ttm,
                "equity_parent": eq, "total_assets": ta,
                "total_liabilities": tl,
                "revenue_q_end": lq["total_revenue"][2]
                if lq["total_revenue"] else None,
                "revenue_q": lq["total_revenue"][3]
                if lq["total_revenue"] else None,
                "net_profit_q_end": lq["net_profit_parent"][2]
                if lq["net_profit_parent"] else None,
                "net_profit_q": lq["net_profit_parent"][3]
                if lq["net_profit_parent"] else None,
                "eps_q_end": lq["eps"][2] if lq["eps"] else None,
                "eps_q": lq["eps"][3] if lq["eps"] else None,
                "ytd_end": lytd["total_revenue"][0],
                "revenue_ytd": lytd["total_revenue"][1],
                "net_profit_ytd": lytd["net_profit_parent"][1],
                "eps_ytd": lytd["eps"][1],
                "dps_ttm": vv.dps_ttm(divs.get(t, []), sd)
                if t in divs else 0.0,
                # PIT stamps: newest filing incorporated per statement
                "is_filed_through": _iso(filed_through(is_obs, sd)),
                "bs_filed_through": _iso(filed_through(bs_obs, sd)),
                "cf_filed_through": _iso(filed_through(cf_obs, sd)),
                "in_set50": in_set50(membership, t, sd),
            }
            # derived valuation/quality ratios (same formulas as
            # vi_value_panel; THB throughout)
            if mktcap and np_ttm is not None:
                row["pe"] = mktcap / np_ttm if np_ttm else None
                row["earnings_yield"] = np_ttm / mktcap if np_ttm else None
            if mktcap and eq:
                row["pb"] = mktcap / eq
                row["roe_ttm"] = np_ttm / eq if np_ttm is not None else None
                row["book_yield"] = eq / mktcap
            if ta:
                row["roa_ttm"] = np_ttm / ta if np_ttm is not None else None
                row["lev_assets"] = tl / ta if tl is not None else None
            if eq and tl is not None:
                row["lev_equity"] = tl / eq if eq else None
            if price and row["dps_ttm"]:
                row["dividend_yield"] = row["dps_ttm"] / price
            if np_ttm is not None and np_ttm_ly:
                row["profit_growth_yoy"] = np_ttm / np_ttm_ly - 1
            if rev_ttm and rev_ttm_ly:
                row["rev_growth_yoy"] = rev_ttm / rev_ttm_ly - 1
            rv, rv_ly = (lytd["total_revenue"][1],
                         lytd["total_revenue"][3])
            nv, nv_ly = (lytd["net_profit_parent"][1],
                         lytd["net_profit_parent"][3])
            if rv and rv_ly:
                row["rev_growth_ytd_yoy"] = rv / rv_ly - 1
            if nv and nv_ly:
                row["np_growth_ytd_yoy"] = nv / nv_ly - 1
            rows.append(row)
    stats = {"ambiguous_coverage_resolved": len(amb_log),
             "xlsx_patch_versions_filled": patch_filled,
             "xlsx_patch_versions_added": patch_added,
             "fs_fallback_obs_added": fs_added,
             "fs_fallback_obs_skipped": fs_skipped}
    return rows, stats


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(vv.DEFAULT_DATA))
    ap.add_argument("--from", dest="start", default="2022-01-01")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--out", default=None,
                    help="output prefix (default <data>/"
                         "set50_fundamentals_panel)")
    ap.add_argument("--manifest", default=None)
    ap.add_argument("--csv-only", action="store_true",
                    help="skip parquet (debug)")
    a = ap.parse_args()

    data = Path(a.data)
    end = vv.d(a.end) if a.end else date.today()
    rows, stats = build_panel(data, vv.d(a.start), end)

    out = Path(a.out) if a.out else \
        data / "set50_fundamentals_panel"
    df = pd.DataFrame(rows)
    df.to_csv(str(out) + ".csv", index=False)
    if not a.csv_only:
        df.to_parquet(str(out) + ".parquet", index=False)
    tickers = sorted(df["ticker"].unique()) if len(df) else []
    dates = sorted(df["date"].unique()) if len(df) else []
    print(f"wrote {len(df)} rows, {len(tickers)} tickers, "
          f"{dates[0] if dates else '-'}..{dates[-1] if dates else '-'} "
          f"-> {out}.{{csv,parquet}}", file=sys.stderr)

    cov = {}
    for m in ("revenue_ttm", "net_profit_ttm", "eps_ttm",
              "revenue_ytd", "net_profit_ytd", "equity_parent",
              "pe", "pb", "roe_ttm", "profit_growth_yoy",
              "dividend_yield"):
        if m in df:
            cov[m] = int(df[m].notna().sum())
    per_t = df.groupby("ticker").size().to_dict() if len(df) else {}

    manifest = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "script": "experiments/gold-thb-usd-causality/research/"
                  "set50_fundamentals_panel.py",
        "engine": "experiments/gold-thb-usd-causality/research/"
                  "vi_value_panel.py (PIT TTM solver, reused)",
        "params": {"data": str(data), "from": a.start, "to": str(end)},
        "row_semantics": "one row per (ticker, last SET trading day of "
                         "calendar quarter); fundamentals = latest "
                         "filed on/before `date` (no lookahead); "
                         "*_filed_through = newest filing date "
                         "incorporated per statement",
        "sources": {},
        "outputs": {"csv": str(out) + ".csv",
                    "parquet": None if a.csv_only else str(out)
                    + ".parquet"},
        "coverage": {
            "rows": int(len(df)), "tickers": tickers,
            "first_date": dates[0] if dates else None,
            "last_date": dates[-1] if dates else None,
            "quarters": int(df["quarter"].nunique()) if len(df) else 0,
            "rows_per_ticker_min": min(per_t.values()) if per_t else 0,
            "rows_per_ticker_max": max(per_t.values()) if per_t else 0,
            "non_null": cov,
        },
        **stats,
        "limitations": [
            "SET factsheet window ~filings disclosed since 2021-12 "
            "(~5 recent filings/ticker) — TTM history starts ~2023",
            "shares held constant (latest paidupCapital/par); "
            "corporate actions not applied — PB approximate for "
            "serial issuers (same as vi_value_panel)",
            "dividend_yield needs divhist coverage (starts ~2021-02) "
            "plus 366d trailing window",
            "prices are unadjusted closes; suspended names skipped "
            "when stale >%dd" % MAX_PX_STALE_DAYS,
            "xlsx_panel_is_patch.jsonl is a re-parse of a ticker "
            "subset's filing zips with parser fixes (service-revenue "
            "label, TAS-standard-ref column shift); base "
            "xlsx_panel.jsonl on the exec checkout predates those "
            "fixes — regenerating it there supersedes the patch",
            "TFRS17 insurance filers (TLI from FY2025) report revenue "
            "under new labels the parser does not total — revenue_ttm "
            "stops at FY2024 for TLI; np/pe/roe/dy unaffected",
            "BEM filings carry no EPS line — eps_ttm/pe-via-eps "
            "absent (pe uses net profit, unaffected)",
            "MRDIYT listed ~2025 — only ~8 filings exist; TTM covers "
            "its short history completely",
        ],
    }
    fact_dir = data / FACT
    for name in ("xlsx_panel.jsonl", "xlsx_panel_is_patch.jsonl",
                 "fundamentals_panel.jsonl",
                 "filing_urls_pre2023.jsonl", "set50_factsheet_panel.jsonl",
                 "valuation_panel.jsonl"):
        p = fact_dir / name
        if p.exists():
            manifest["sources"][name] = {
                "path": str(p), "bytes": p.stat().st_size,
                "sha256": sha256_of(p),
                "rows": sum(1 for _ in open(p, "rb"))}
    for name in ("set50.csv", "set_constituents_pit.csv"):
        p = data / name
        if p.exists():
            manifest["sources"][name] = {
                "path": str(p.resolve()), "bytes": p.stat().st_size,
                "sha256": sha256_of(p),
                "note": "shared data tier (read-only mirror)"}
    stocks = data / "set50_stocks"
    if stocks.exists():
        manifest["sources"]["set50_stocks/"] = {
            "path": str(stocks.resolve()),
            "files": len(list(stocks.glob("*.csv"))),
            "note": "shared data tier (read-only mirror)"}
    pit = data / "set_pit_stocks"
    if pit.exists():
        manifest["sources"]["set_pit_stocks/"] = {
            "path": str(pit.resolve()),
            "files": len(list(pit.glob("*.csv"))),
            "note": "shared data tier (read-only mirror); price "
                    "fallback for names absent from set50_stocks"}
    reparse = fact_dir / "filings_reparse"
    if reparse.exists():
        n_zips = len(list(reparse.rglob("*.zip")))
        manifest["sources"]["filings_reparse/"] = {
            "path": str(reparse.resolve()), "zip_files": n_zips,
            "note": "filing zips re-parsed into "
                    "xlsx_panel_is_patch.jsonl (BEM/MTC/TLI/QTCG "
                    "parser fixes + TFG/THAI/MRDiyt post-SET50-entry "
                    "backfill via enum_set_filings.py)"}
    mpath = Path(a.manifest) if a.manifest else \
        fact_dir / "set50_fundamentals_panel.manifest.json"
    mpath.parent.mkdir(parents=True, exist_ok=True)
    mpath.write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
    print(f"manifest -> {mpath}", file=sys.stderr)


if __name__ == "__main__":
    main()
