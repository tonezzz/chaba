#!/usr/bin/env python3
"""vi_value_panel.py — point-in-time fundamentals+valuation panel, SET50.

Phase-0 deliverable for card vi-value-investor: one row per
(ticker, month-end) joining price, filed fundamentals (TTM), balance
sheet, dividends and derived valuation ratios — all point-in-time.

DATA SOURCES (all under --data, default experiment data dir):
  set50_factsheets/xlsx_panel.jsonl      audited filing IS/BS/CF
      (parse_set_filings_xlsx.py; authoritative for statements)
  set50_factsheets/filing_urls_pre2023.jsonl  zip -> SET disclosure date
  set50_factsheets/fundamentals_panel.jsonl   stock_divhist (DPS events),
      highlight (paidupCapital = share count)
  set50_factsheets/valuation_panel.jsonl      Wayback official PE/PB/DY
      (validation only — sparse)
  set50_stocks/<T>.csv                  daily OHLCV (close used)
  set50.csv                            index benchmark calendar

PIT RULES
  * A filing's numbers are usable from its SET disclosure date
    (filing_urls filing_date; the date the zip hit weblink). No
    publication lag is added — disclosure date IS the public date.
  * For each (ticker, statement, period_end) several filing versions can
    exist (original + restatements + annual-report-bound copies); at
    snapshot D the version with max filing_date <= D wins.
  * TTM flow metrics use the Thai-YTD convention:
        TTM(q of Y) = FY(Y-1) + YTD_q(Y) - YTD_q(Y-1)
    with FY = Dec-31 year-end (verified: all 51 tickers have Dec period
    ends; GULF has one April stub period that never matches a quarter
    end and is ignored). Requires the three period ends above; any
    missing -> TTM is None (no imputation).
  * Balance-sheet metrics are point-in-time at the latest filed period
    end (not TTM).
  * DPS_TTM sums stock_divhist cash dividends whose ex-date (xdate, else
    recordDate, else paymentDate) falls in the trailing 366 days.
    divhist coverage starts 2021-02 -> DY is unavailable before ~mid-2022
    even where prices go back decades.
  * Shares = latest paidupCapital (SET share count; verified ==
    marketCap/price on highlight rows). Held constant over history —
    corporate actions (XB bonus etc.) are NOT applied; PB is approximate
    for serial issuers. Documented limitation.

SCREEN-READY OUTPUT: data/set50_factsheets/vi_value_panel.jsonl
(one JSON per ticker x month-end trading day) plus optional CSV.
Coverage realistically starts ~mid-2023 (needs FY(Y-1)+same-quarter
(Y-1)+current-quarter filings); the ~5y filing-enum cap
(card set-fundamentals-pre2023-backfill) is the binding constraint.

Usage:
  vi_value_panel.py [--data DIR] [--from 2023-01-01] [--to DATE]
                    [--validate] [--out PATH]
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from bisect import bisect_right
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "data"
FACT = "set50_factsheets"

# statement -> metric fields we keep (xlsx_panel extracts only these)
IS_METRICS = ("total_revenue", "net_profit_parent", "eps")
BS_METRICS = ("equity_parent", "total_assets", "total_liabilities")
CF_METRICS = ("ocf",)
QUARTER_END_MONTH = {3, 6, 9, 12}          # Mar/Jun/Sep/Dec (calendar FY)
MAX_PX_STALE_DAYS = 45                     # skip suspended/halted names


def d(s):
    return datetime.strptime(s[:10], "%Y-%m-%d").date() if s else None


def load_filing_dates(data: Path) -> dict:
    """file_name -> earliest disclosure date (a zip is filed once)."""
    out = {}
    f = data / FACT / "filing_urls_pre2023.jsonl"
    for line in open(f):
        r = json.loads(line)
        name = r.get("file_name") or (r.get("url") or "").rsplit("/", 1)[-1]
        fd = r.get("filing_date")
        if name and fd:
            fd_d = d(fd)
            if name not in out or fd_d < out[name]:
                out[name] = fd_d
    return out


Q4_SINGLE = re.compile(r"^Q[1-4]")


def label_coverage(period, end_ym):
    """xlsx_panel `period` label + endDate -> obs coverage key.

    Returns (q_start, q_end) for unambiguous obs, ("A", q_end) for the
    Q9-fallback ambiguity (resolved later by value), or None when the
    obs is unusable. Coverage is in calendar-FY quarters (all 51
    tickers have Dec year-ends).

    Label semantics (parse_set_filings_xlsx.py + SET API map):
      Q1..Q4<y> = header saw "สามเดือน" -> 3-month SINGLE quarter
                  (API-sourced rows never carry Q1-Q4 labels)
      6M<y>      = 6-month YTD (Jan-Jun); requires Jun end
      9M<y>      = 9-month YTD (Jan-Sep); requires Sep end
      Q9<y>      = SET-API annual convention OR parser fallback when
                  the month phrase was unreadable (n==0). Dec end ->
                  FY (1,4); Mar end -> (1,1) either way; Jun/Sep end
                  -> ambiguous single-vs-YTD, resolved by value.
      mismatched endmonth (e.g. 9M ending Dec) -> None (unreliable)."""
    p = period or ""
    try:
        _y, mth, _d = end_ym.split("-")
        m = int(mth)
    except (ValueError, AttributeError):
        return None
    if m not in QTR_OF_MONTH:
        return None
    qe = QTR_OF_MONTH[m]
    if Q4_SINGLE.match(p):
        return (qe, qe)
    if p.startswith("6M"):
        return (1, 2) if m == 6 else None
    if p.startswith("9M"):
        return (1, 3) if m == 9 else None
    if p.startswith("Q9"):
        if m == 12:
            return (1, 4)
        if m == 3:
            return (1, 1)
        if m in (6, 9):
            return ("A", qe)
    return None


def load_xlsx(data: Path, fdates: dict):
    """-> {ticker: {stmt: {(endDate, coverage): [(filing_date, metrics)]}}}

    IS/CF obs are keyed by (period-end, coverage) so single-quarter,
    YTD-cumulative and FY conventions coexist; ambiguous Q9-fallback
    obs get coverage ("A", q_end) until resolve_coverage() rewrites
    them. BS ignores coverage (as-of snapshot) under (endDate, None)."""
    panel = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    f = data / FACT / "xlsx_panel.jsonl"
    n_skip = 0
    for line in open(f):
        r = json.loads(line)
        if r.get("kind") != "xlsx_fs" or not r.get("endDate"):
            n_skip += 1
            continue
        stmt = r.get("statement")
        metrics = {m: r.get(m) for m in
                   (IS_METRICS if stmt == "income_statement"
                    else BS_METRICS if stmt == "balance_sheet"
                    else CF_METRICS)}
        fd = fdates.get(r.get("source_zip") or "")
        if fd is None:
            n_skip += 1
            continue
        cov = None if stmt == "balance_sheet" \
            else label_coverage(r.get("period"), r["endDate"])
        if stmt != "balance_sheet" and cov is None:
            n_skip += 1
            continue
        panel[r["ticker"]][stmt][(r["endDate"], cov)].append(
            (fd, metrics))
    # sort versions by filing date
    for t in panel.values():
        for stmt in t.values():
            for key, vers in stmt.items():
                vers.sort(key=lambda x: x[0])
    if n_skip:
        print(f"note: skipped {n_skip} xlsx rows (no endDate/filing date "
              f"or unparseable period)", file=sys.stderr)
    return panel


def load_dividends(data: Path):
    """-> {ticker: sorted [(ex_date, amount_thb_per_share)]}"""
    divs = defaultdict(list)
    f = data / FACT / "fundamentals_panel.jsonl"
    seen = set()
    for line in open(f):
        r = json.loads(line)
        if r.get("kind") != "stock_divhist":
            continue
        amt = r.get("dividend")
        if amt is None:
            amt = r.get("dividendPayment")
        try:
            amt = float(amt)
        except (TypeError, ValueError):
            continue
        if amt <= 0:
            continue
        ex = d(r.get("xdate")) or d(r.get("recordDate")) \
            or d(r.get("paymentDate"))
        if ex is None:
            continue
        key = (r["ticker"], ex, round(amt, 4))
        if key in seen:
            continue
        seen.add(key)
        divs[r["ticker"]].append((ex, amt))
    for t in divs.values():
        t.sort()
    return divs


def load_shares(data: Path):
    """Share count per ticker = paidupCapital / par.

    paidupCapital is paid-up capital in BAHT; `par` (stock_info) is the
    par value per share, so shares = paidupCapital / par. Verified
    2026-12-13: paidupCapital/par == marketCap/last for all 51 tickers
    (par ranges 0.1..10 — banks/EGCO/etc are par-10, BDMS/DELTA par-0.1).
    Held constant over history (corporate actions not applied)."""
    best = {}
    par = {}
    f = data / FACT / "fundamentals_panel.jsonl"
    for line in open(f):
        r = json.loads(line)
        k = r.get("kind")
        if k == "highlight" and r.get("paidupCapital"):
            t = r["ticker"]
            ad = r.get("asOfDate") or ""
            if t not in best or ad > best[t][0]:
                best[t] = (ad, float(r["paidupCapital"]))
        elif k == "stock_info" and r.get("par"):
            par[r["ticker"]] = float(r["par"])
    out = {}
    for t, (_, cap) in best.items():
        p = par.get(t, 1.0)
        out[t] = cap / p if p else cap
    return out


def load_prices(data: Path, stocks_sub="set50_stocks"):
    """-> ({ticker: close Series}, bench Series) indexed by date."""
    px = {}
    for f in sorted((data / stocks_sub).glob("*.csv")):
        df = pd.read_csv(f, parse_dates=["date"]).set_index("date")
        px[f.stem] = df["close"].astype(float).sort_index()
    bench = pd.read_csv(data / "set50.csv", parse_dates=["date"]) \
        .set_index("date")["close"].astype(float).sort_index()
    return px, bench


def versions_at(versions, asof: date):
    """versions = sorted [(filing_date, metrics)]; latest filing <= asof."""
    dates = [v[0] for v in versions]
    i = bisect_right(dates, asof) - 1
    return versions[i][1] if i >= 0 else None


QTR_OF_MONTH = {3: 1, 6: 2, 9: 3, 12: 4}


def solve_sq(obs):
    """obs: {(q_start, q_end): value} covering subsets of FY quarters.

    Each value is the SUM over its quarter range. Greedy fixpoint:
    single-quarter obs fill directly; wider obs yield their last
    unknown quarter once the rest are known. Direct (a==b) obs are
    applied in a final pass so reported singles beat FY-minus-9M
    derivations. Returns [sq_q1..sq_q4] with None for unsolved."""
    sq = [None] * 5
    wides = sorted(((a, b, v) for (a, b), v in obs.items()
                    if a != b), key=lambda t: -(t[1] - t[0]))
    singles = [(a, b, v) for (a, b), v in obs.items() if a == b]
    # fixpoint: wides fill still-None slots, singles always write
    # (directly reported quarter beats a FY-minus-9M derivation)
    changed = True
    while changed:
        changed = False
        for a, b, v in wides:
            rng = range(a, b + 1)
            unk = [q for q in rng if sq[q] is None]
            if len(unk) == 1:
                sq[unk[0]] = v - sum(sq[q] for q in rng
                                     if sq[q] is not None)
                changed = True
        for a, b, v in singles:
            if sq[a] != v:
                sq[a] = v
                changed = True
    return sq[1:]


def _latest_val(vers, metric):
    """Value of `metric` in the latest-filed version (any asof)."""
    if not vers:
        return None
    return vers[-1][1].get(metric)


def _pick_coverage(fy_obs, qe, v):
    """Choose (qe,qe) single vs (1,qe) YTD for an ambiguous obs.

    fy_obs: {(a,b): value} of the FY's RELIABLE obs (latest version).
    Scores each candidate by how plausible the implied single-quarter
    value at qe is vs the median of the FY's other known singles
    (log-distance; revenue-scale positive metric assumed). Falls back
    to YTD — Thai Q3 filings are predominantly 9M-cumulative."""
    base = solve_sq(fy_obs)
    others = [base[q - 1] for q in range(1, 5)
              if q != qe and base[q - 1] is not None]
    others = [x for x in others if x]
    if len(others) < 2:
        return (1, qe)
    med = sorted(others)[len(others) // 2]
    best, best_d = (1, qe), float("inf")
    for cov in ((qe, qe), (1, qe)):
        obs2 = dict(fy_obs)
        obs2[cov] = v
        sq2 = solve_sq(obs2)
        impl = sq2[qe - 1]
        if impl is None or impl <= 0 or med <= 0:
            continue
        d = abs(math.log(impl / med))
        if d < best_d:
            best, best_d = cov, d
    return best


def resolve_coverage(panel):
    """Rewrite ("A", qe) ambiguous coverage keys to concrete (a, b).

    Coverage is a filing property shared across statements: IS obs
    resolve on total_revenue (always >=0, smooth); CF obs inherit the
    IS decision for the same endDate, else self-resolve on ocf, else
    default YTD. Mutates `panel` in place; returns a decision log."""
    log = []
    is_dec = {}   # (ticker, endDate, qe) -> (a, b)   [from income_statement]
    for t, stmts in panel.items():
        is_obs = stmts.get("income_statement", {})
        # group reliable obs per FY for context
        for (ed, cov), vers in list(is_obs.items()):
            if not (isinstance(cov, tuple) and cov
                    and cov[0] == "A"):
                continue
            qe = cov[1]
            fy = int(ed[:4])
            fy_obs = {}
            for (ed2, cov2), vers2 in is_obs.items():
                if ed2[:4] != ed[:4] or cov2 is None \
                        or cov2[0] == "A":
                    continue
                v = _latest_val(vers2, "total_revenue")
                if v is not None:
                    fy_obs.setdefault(cov2, v)
            v = _latest_val(vers, "total_revenue")
            new_cov = _pick_coverage(fy_obs, qe, v) if v is not None \
                else (1, qe)
            is_dec[(t, ed, qe)] = new_cov
            log.append({"ticker": t, "stmt": "income_statement",
                        "endDate": ed, "qe": qe, "coverage": new_cov,
                        "value": v})
    # apply IS decisions (merge into existing coverage keys)
    for t, stmts in panel.items():
        is_obs = stmts.get("income_statement", {})
        for (ed, cov), vers in list(is_obs.items()):
            if isinstance(cov, tuple) and cov and cov[0] == "A":
                new_cov = is_dec[(t, ed, cov[1])]
                tgt = is_obs.setdefault((ed, new_cov), [])
                tgt.extend(vers)
                tgt.sort(key=lambda x: x[0])
                del is_obs[(ed, cov)]
        # CF: inherit IS decision by endDate, else self-resolve, else YTD
        cf_obs = stmts.get("cash_flow", {})
        cf_dec = {}
        for (ed, cov), vers in list(cf_obs.items()):
            if not (isinstance(cov, tuple) and cov
                    and cov[0] == "A"):
                continue
            qe = cov[1]
            inh = is_dec.get((t, ed, qe))
            if inh:
                new_cov = inh
            else:
                fy = ed[:4]
                fy_obs = {}
                for (ed2, cov2), vers2 in cf_obs.items():
                    if ed2[:4] != fy or cov2 is None or cov2[0] == "A":
                        continue
                    v = _latest_val(vers2, "ocf")
                    if v is not None:
                        fy_obs.setdefault(cov2, v)
                v = _latest_val(vers, "ocf")
                new_cov = _pick_coverage(fy_obs, qe, v) if v is not None \
                    else (1, qe)
            cf_dec[(ed, cov)] = new_cov
            log.append({"ticker": t, "stmt": "cash_flow",
                        "endDate": ed, "qe": qe, "coverage": new_cov,
                        "inherited": bool(inh)})
        for (ed, cov), new_cov in cf_dec.items():
            tgt = cf_obs.setdefault((ed, new_cov), [])
            tgt.extend(cf_obs.pop((ed, cov)))
            tgt.sort(key=lambda x: x[0])
    return log


class TtmEngine:
    """Point-in-time TTM resolver for one (ticker, statement).

    stmt_obs: {(endDate, (q_start, q_end)): [(filing_date, metrics)]}.
    At each snapshot date the latest filed version of every obs is
    resolved, single-quarter series are solved per FY, and TTM through
    the latest fully-covered quarter end is returned."""

    def __init__(self, stmt_obs):
        self.keys = sorted(stmt_obs)
        self.versions = stmt_obs
        self.qends = sorted({k[0] for k in self.keys})
        # (fy, key, q_start, q_end) precomputed once; coverage is the
        # resolved (a, b) stored as the key's second element
        self.by_fy = defaultdict(list)
        for key in self.keys:
            cov = key[1]
            if not (isinstance(cov, tuple) and len(cov) == 2
                    and isinstance(cov[0], int)):
                continue
            self.by_fy[int(key[0][:4])].append((key, cov[0], cov[1]))

    def _obs_value(self, key, metric, asof):
        vers = self.versions.get(key)
        if not vers:
            return None
        m = versions_at(vers, asof)
        return m.get(metric) if m else None

    def _sq_for_fy(self, fy, metric, asof):
        fy_obs = {}
        for key, a, b in self.by_fy.get(fy, []):
            v = self._obs_value(key, metric, asof)
            if v is None:
                continue
            if (a, b) not in fy_obs:
                fy_obs[(a, b)] = v
        sq = solve_sq(fy_obs)
        return {i + 1: sq[i] for i in range(4)} if sq else {}

    def ttm_at(self, metric, asof, ed):
        """TTM through specific quarter-end ed -> value or None."""
        try:
            y, mth, _ = ed.split("-")
        except (ValueError, AttributeError):
            return None
        if int(mth) not in QTR_OF_MONTH:
            return None
        y, q_e = int(y), QTR_OF_MONTH[int(mth)]
        sq_by_fy = {fy: self._sq_for_fy(fy, metric, asof)
                    for fy in (y - 1, y)}
        vals = []
        for k in range(4):
            qq = q_e - 3 + k
            fy, q = (y - 1, qq + 4) if qq <= 0 else (y, qq)
            v = sq_by_fy[fy].get(q)
            if v is None:
                return None
            vals.append(v)
        return sum(vals)

    def ttm(self, metric, asof):
        """-> (endDate_through, ttm_value) for the latest complete TTM."""
        for ed in reversed(self.qends):
            v = self.ttm_at(metric, asof, ed)
            if v is not None:
                return ed, v
        return None


def latest_bs(panel_t, asof):
    """Latest filed balance-sheet period end <= asof -> metrics dict."""
    best_ed, best_m = None, None
    for (ed, _months), vers in panel_t.get("balance_sheet", {}).items():
        m = versions_at(vers, asof)
        if m is not None and (best_ed is None or ed > best_ed):
            best_ed, best_m = ed, m
    return best_ed, best_m


def dps_ttm(divs, asof: date, days=366):
    lo = asof - timedelta(days=days)
    return sum(a for ex, a in divs if lo < ex <= asof)


def build_panel(data: Path, start: date, end: date,
                stocks_sub="set50_stocks"):
    fdates = load_filing_dates(data)
    panel = load_xlsx(data, fdates)
    amb_log = resolve_coverage(panel)
    divs = load_dividends(data)
    shares = load_shares(data)
    px, bench = load_prices(data, stocks_sub)

    # snapshot calendar: month-end trading days (bench index = SET calendar)
    cal = bench.index
    month_ends = cal.to_series().resample("ME").last().dropna().index
    snaps = [d for d in month_ends.date
             if start <= d <= end]

    # precompute per-ticker price lookup
    px_dates = {t: s.index for t, s in px.items()}

    rows = []
    for t in sorted(panel):
        if t not in px:
            continue
        sh = shares.get(t)
        pxs = px[t]
        pxd = px_dates[t]
        panel_t = panel[t]
        is_eng = TtmEngine(panel_t.get("income_statement", {}))
        cf_eng = TtmEngine(panel_t.get("cash_flow", {}))
        for sd in snaps:
            # price: last close <= sd (ffill); staleness flag
            i = pxs.index.searchsorted(pd.Timestamp(sd), side="right") - 1
            if i < 0:
                continue
            pdate = pxd[i]
            price = float(pxs.iloc[i])
            stale = (sd - pdate.date()).days
            if stale > MAX_PX_STALE_DAYS:
                continue  # suspended/halted — no meaningful valuation
            np_res = is_eng.ttm("net_profit_parent", sd)
            is_end, np_ttm = np_res if np_res else (None, None)
            rev_ttm = rev_ttm_ly = None
            if is_end:
                try:
                    ly = "%d-%s" % (int(is_end[:4]) - 1, is_end[5:])
                except ValueError:
                    ly = None
                rev_ttm = is_eng.ttm_at("total_revenue", sd, is_end)
                rev_ttm_ly = is_eng.ttm_at("total_revenue", sd, ly) \
                    if ly else None
            ocf_res = cf_eng.ttm("ocf", sd)
            ocf_end, ocf_ttm = ocf_res if ocf_res else (None, None)
            bs_ed, bs = latest_bs(panel_t, sd)
            eq = bs.get("equity_parent") if bs else None
            ta = bs.get("total_assets") if bs else None
            tl = bs.get("total_liabilities") if bs else None
            if eq is None and np_ttm is None:
                continue
            mktcap = price * sh if sh else None
            row = {
                "ticker": t, "date": sd.isoformat(),
                "price": price, "px_date": pdate.date().isoformat(),
                "px_stale_days": stale,
                "shares": sh, "mktcap": mktcap,
                "is_end": is_end, "bs_end": bs_ed,
                "np_ttm": np_ttm, "rev_ttm": rev_ttm,
                "ocf_ttm": ocf_ttm,
                "equity": eq, "assets": ta, "liabilities": tl,
                "dps_ttm": dps_ttm(divs.get(t, []), sd) if t in divs else 0.0,
            }
            # derived valuation/quality ratios
            if mktcap and np_ttm is not None:
                row["pe"] = mktcap / np_ttm if np_ttm else None
                row["ey"] = np_ttm / mktcap
                row["roe_ttm"] = np_ttm / eq if eq else None
            if mktcap and eq:
                row["pb"] = mktcap / eq
                row["book_yield"] = eq / mktcap
                row["bvps"] = eq / sh if sh else None
            if price and row["dps_ttm"]:
                row["dy"] = row["dps_ttm"] / price
            if ta:
                row["lev_assets"] = tl / ta if tl is not None else None
            if eq:
                row["lev_equity"] = tl / eq if (tl is not None and eq) \
                    else None
            if np_ttm is not None and ta:
                row["roa_ttm"] = np_ttm / ta
            if ocf_ttm is not None and np_ttm:
                row["ocf_to_ni"] = ocf_ttm / np_ttm
            if rev_ttm and rev_ttm_ly:
                row["rev_growth_yoy"] = rev_ttm / rev_ttm_ly - 1
            rows.append(row)
    return rows


def validate(rows, data: Path):
    """Compare computed pe/pb/dy vs Wayback official valuation_panel."""
    vp = defaultdict(list)
    for line in open(data / FACT / "valuation_panel.jsonl"):
        r = json.loads(line)
        vp[r["ticker"]].append(r)
    by_td = defaultdict(list)
    for r in rows:
        by_td[r["ticker"]].append(r)
    flat = []
    for t, snaps in vp.items():
        prow = sorted(by_td.get(t, []), key=lambda r: r["date"])
        if not prow:
            continue
        for v in snaps:
            vd = v["asOfDate"][:10]
            cand = [p for p in prow if p["date"] <= vd]
            if not cand:
                continue
            p = cand[-1]
            gap = (datetime.strptime(vd, "%Y-%m-%d").date()
                   - datetime.strptime(p["date"], "%Y-%m-%d").date()).days
            if gap > 45:
                continue
            for m, k, scale in (("pe", "peRatio", 1.0),
                                ("pb", "pbRatio", 1.0),
                                ("dy", "dividendYield", 100.0)):
                # official dividendYield is a PERCENT; ours a fraction
                cv = p.get(m)
                if cv is not None:
                    cv = cv * scale
                if v.get(k) is not None and cv is not None \
                        and v[k] > 0 and cv > 0:
                    flat.append({"ticker": t, "asof": vd,
                                 "panel_date": p["date"],
                                 "metric": m, "official": v[k],
                                 "computed": cv})
    return flat


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(DEFAULT_DATA))
    ap.add_argument("--from", dest="start", default="2022-01-01")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--stocks", default="set50_stocks")
    ap.add_argument("--out", default=None,
                    help="output jsonl (default <data>/set50_factsheets/"
                         "vi_value_panel.jsonl)")
    ap.add_argument("--csv", default=None, help="optional csv output")
    ap.add_argument("--validate", action="store_true")
    a = ap.parse_args()

    data = Path(a.data)
    end = d(a.end) if a.end else date.today()
    rows = build_panel(data, d(a.start), end, a.stocks)
    out = Path(a.out) if a.out else \
        data / FACT / "vi_value_panel.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    tickers = {r["ticker"] for r in rows}
    dates = sorted({r["date"] for r in rows})
    print(f"wrote {len(rows)} rows, {len(tickers)} tickers, "
          f"{dates[0]}..{dates[-1]} -> {out}")
    if a.csv:
        pd.DataFrame(rows).to_csv(a.csv, index=False)
        print(f"csv -> {a.csv}")
    if a.validate:
        flat = validate(rows, data)
        stats = defaultdict(list)
        for r in flat:
            stats[r["metric"]].append(
                (r["computed"], r["official"]))
        for m, pairs in stats.items():
            diffs = [abs(c - o) / abs(o) for c, o in pairs if o]
            diffs.sort()
            if diffs:
                n = len(diffs)
                print(f"validate {m}: n={n} "
                      f"med|rel err|={diffs[n//2]:.3f} "
                      f"p90={diffs[int(n*0.9)]:.3f}")
            else:
                print(f"validate {m}: n=0")
        if flat:
            vp = Path(a.csv or (out.with_suffix(".validation.jsonl")))
            with open(out.with_suffix(".validation.jsonl"), "w") as f:
                for r in flat:
                    f.write(json.dumps(r) + "\n")
            print(f"validation pairs -> "
                  f"{out.with_suffix('.validation.jsonl')}")


if __name__ == "__main__":
    main()
