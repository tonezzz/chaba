#!/usr/bin/env python3
"""vi-us-edgar.py — SEC EDGAR fundamentals adapter for the VI-US extension.

Productionised version of the extraction half of
scripts/trading/vi/vi-us-edgar-pilot.py (card vi-us-build-edgar-adapter-universe-
secto-3c0d75, design: docs/reports/vi-us-extension-2026-12-14.md).
ADVISORY ONLY — nothing here touches the live vi-score.py gate or the
paper book; US names produce scores/reports only.

Capabilities over the pilot:
  - ticker -> CIK resolution via SEC company_tickers.json with a
    filings guard: the mapped CIK must actually file periodic reports
    (10-K/10-Q/20-F/40-F family). The pilot found company_tickers.json
    can point at a post-reorg holdco that files only Form 4s (XOM ->
    CIK 2115436 "ExxonMobil Holdings Corp"; real filers at CIK 34088).
    CIK_OVERRIDE carries verified manual fixes; guard failures are
    flagged in the record instead of silently scoring an empty facts
    blob.
  - filed-date PIT filtering: every fact carries `filed`; pass
    asof=YYYY-MM-DD to keep only facts filed on/before that date
    (companyfacts keeps latest-restated values per (start,end) — true
    as-filed PIT needs the SEC Financial Statement Data Sets; this is
    the cheap approximation, documented in the design doc).
  - fp=='FY' instant filter for balance-sheet dates (companyfacts mixes
    quarterly instants), with unfiltered fallback for filers that don't
    tag fp.
  - fallback chains + missing-data flags for XBRL tag heterogeneity
    (CONCEPTS below is the pilot's ~80%-of-the-work map).
  - shares fallback chain: wavg diluted -> wavg basic -> fresh dei
    cover count -> NI/EPS implied -> Yahoo quoteSummary secondary fill
    (sharesOutstanding / impliedSharesOutstanding). The Yahoo fill also
    returns heldPercentInsiders/Institutions and the sector label —
    closing the owner-alignment gap for US names in one call.

Rate limiting: SEC fair access = <=10 req/s with a descriptive UA.
We sleep REQUEST_SLEEP between calls and cache aggressively under
data/vi-us/ (gitignored) — fundamentals move slowly; monthly refresh
is plenty.

Usage:
    vi-us-edgar.py fetch AAPL MSFT ...        # populate facts cache
    vi-us-edgar.py resolve XOM                # show CIK + guard verdict
    vi-us-edgar.py facts XOM --asof 2025-12-31 # dump filtered series keys
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import statistics
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = ROOT / "data" / "vi-us"
FACTS_DIR = DATA_DIR / "facts"
SEC_UA = {"User-Agent": "chaba-vi-us research contact@tony.local"}
COMPANY_TICKERS = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS = "https://data.sec.gov/submissions/CIK{cik}.json"
FACTS_API = ("https://data.sec.gov/api/xbrl/companyfacts/"
             "CIK{cik}.json")
REQUEST_SLEEP = 0.15          # ~6-7 req/s, under the 10/s fair-access cap
CACHE_TTL_DAYS = 21           # fundamentals refresh ~monthly/quarterly

PERIODIC_FORMS = {"10-K", "10-K/A", "10-KT", "10-KT/A",
                  "10-Q", "10-Q/A", "20-F", "20-F/A",
                  "40-F", "40-F/A", "10-KSB", "10-QSB"}

# Verified manual CIK fixes — the mapped CIK files no periodic reports.
# XOM: company_tickers.json -> 2115436 "ExxonMobil Holdings Corp"
# (post-2025 holdco, Form-4-only); operating filer is CIK 34088
# (verified in the OPS-2407 pilot, 2026-12-14).
CIK_OVERRIDE = {
    "XOM": 34088,
}

# concept fallback lists, first tag covering the most recent FY wins
# (ported verbatim from vi-us-edgar-pilot.py — see that file's header
# for the per-tag caveats, esp. the *DividendsPerShare* misuse).
CONCEPTS = {
    "revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax",
                "Revenues", "SalesRevenueNet",
                "RevenueFromContractWithCustomerIncludingAssessedTax"],
    "ni":      ["NetIncomeLoss"],
    "opinc":   ["OperatingIncomeLoss",
                "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
                "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"],
    "gross":   ["GrossProfit"],
    "cost_rev": ["CostOfRevenue", "CostOfGoodsAndServicesSold"],
    "equity":  ["StockholdersEquity",
                "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "assets":  ["Assets"],
    "ltd":     ["LongTermDebt", "LongTermDebtNoncurrent"],
    "ltd_cur": ["LongTermDebtCurrent", "DebtCurrent"],
    "std":     ["ShortTermBorrowings", "OtherShortTermBorrowings",
                "ShortTermBankLoansAndNotesPayable"],
    "cash":    ["CashAndCashEquivalentsAtCarryingValue", "CashAndDueFromBanks"],
    "ocf":     ["NetCashProvidedByUsedInOperatingActivities",
                "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "capex":   ["PaymentsToAcquirePropertyPlantAndEquipment",
                "PaymentsToAcquireProductiveAssets",
                "PaymentsToAcquireOtherPropertyPlantAndEquipment",
                "PaymentsToAcquireAndDevelopRealEstate",
                "PaymentsToAcquireRealEstate",
                "PaymentsToDevelopRealEstateAssets"],
    "da":      ["DepreciationDepletionAndAmortization",
                "DepreciationAmortizationAndAccretionNet",
                "DepreciationAndAmortization"],
    "int_exp": ["InterestExpense", "InterestExpenseNonoperating",
                "InterestExpenseDebt", "InterestAndDebtExpense",
                "InterestPaidNet", "InterestExpenseOperating"],
    "rd":      ["ResearchAndDevelopmentExpense"],
    # DPS-per-share tags are unreliable in companyfacts: filers tag the
    # per-QUARTER rate even on FY-duration facts (verified V: FY2026
    # val=0.67 = quarterly dividend, not ~$2.7 annual). Derive DPS from
    # total dividends paid / shares instead.
    "div_pd":   ["PaymentsOfDividendsCommonStock",
                 "PaymentsOfOrdinaryDividends",
                 "PaymentsOfDividends"],
    "shares_wavg": ["WeightedAverageNumberOfDilutedSharesOutstanding",
                    "WeightedAverageNumberOfSharesOutstandingBasic"],
    "eps_dil": ["EarningsPerShareDiluted"],
    "goodwill": ["Goodwill"],
    "nppe":    ["PropertyPlantAndEquipmentNet"],
    # FFO building blocks for the REIT variant (unused in v1 scoring —
    # REITs are excluded — but kept so the data is there when the FFO
    # variant lands).
    "dep_re":  ["DepreciationDepletionAndAmortization",
                "DepreciationAndAmortization"],
}


def _get_json(url: str, headers: dict | None = None, timeout: int = 120
              ) -> dict:
    req = urllib.request.Request(url, headers=headers or SEC_UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def _cache_fresh(path: Path, ttl_days: int = CACHE_TTL_DAYS) -> bool:
    try:
        age = (datetime.now(timezone.utc).timestamp()
               - path.stat().st_mtime) / 86400
        return age < ttl_days
    except OSError:
        return False


# ------------------------------------------------------- CIK resolution --

def load_ticker_map(refresh: bool = False) -> dict[str, dict]:
    """SEC company_tickers.json -> {TICKER: {cik, title}} (cached)."""
    path = DATA_DIR / "company_tickers.json"
    if path.exists() and not refresh and _cache_fresh(path, 30):
        raw = json.loads(path.read_text())
    else:
        raw = _get_json(COMPANY_TICKERS)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(raw))
        time.sleep(REQUEST_SLEEP)
    out = {}
    for rec in raw.values():
        tk = (rec.get("ticker") or "").upper()
        if tk:
            out[tk] = {"cik": int(rec["cik_str"]),
                       "title": rec.get("title") or ""}
    return out


def resolve_cik(symbol: str, tmap: dict | None = None,
                check_filings: bool = True) -> dict:
    """ticker -> {cik, title, cik_src, cik_ok, guard_note}.

    Guard: fetch submissions JSON and require >=1 periodic-report form
    (10-K/10-Q/20-F/40-F family) in the most recent filings — catches
    holdco/rename mappings like XOM->2115436 that file only Form 4.
    """
    sym = symbol.upper()
    if sym in CIK_OVERRIDE:
        cik, src = CIK_OVERRIDE[sym], "override"
        title = ""
    else:
        tmap = tmap if tmap is not None else load_ticker_map()
        rec = tmap.get(sym)
        if not rec:
            return {"symbol": sym, "cik": None, "title": "",
                    "cik_src": "unmapped", "cik_ok": False,
                    "guard_note": "ticker absent from company_tickers.json"}
        cik, src, title = rec["cik"], "company_tickers", rec["title"]
    out = {"symbol": sym, "cik": cik, "title": title,
           "cik_src": src, "cik_ok": None, "guard_note": ""}
    if not check_filings:
        return out
    try:
        sub = _get_json(SUBMISSIONS.format(cik=f"{cik:010d}"))
        time.sleep(REQUEST_SLEEP)
        recent = ((sub.get("filings") or {}).get("recent")) or {}
        forms = recent.get("form") or []
        dates = recent.get("filingDate") or []
        hit = [f for f in forms if f in PERIODIC_FORMS]
        # also look through 'files' (older filing batches live there)
        if not hit:
            for fobj in (sub.get("filings") or {}).get("files") or []:
                try:
                    extra = _get_json(
                        "https://data.sec.gov/submissions/"
                        + fobj["name"])
                    time.sleep(REQUEST_SLEEP)
                    ef = ((extra.get("filings") or {})
                          .get("recent") or {})
                    hit += [f for f in (ef.get("form") or [])
                            if f in PERIODIC_FORMS]
                except Exception:  # noqa: BLE001
                    continue
                if hit:
                    break
        if hit:
            out["cik_ok"] = True
            out["guard_note"] = f"periodic forms: {sorted(set(hit))[:4]}"
        else:
            out["cik_ok"] = False
            out["guard_note"] = ("no 10-K/10-Q/20-F/40-F in recent "
                                 "filings — likely wrong entity "
                                 "(holdco/rename); needs CIK_OVERRIDE")
    except Exception as e:  # noqa: BLE001
        out["cik_ok"] = None
        out["guard_note"] = f"submissions fetch failed: {e}"
    return out


# --------------------------------------------------------- facts fetching --

def fetch_companyfacts(symbol: str, refresh: bool = False,
                       asof: str | None = None,
                       tmap: dict | None = None,
                       check_filings: bool = True) -> dict:
    """Return the cached (or freshly fetched) companyfacts JSON for a
    ticker, plus resolution metadata. Raises RuntimeError on unmapped
    ticker or failed guard."""
    sym = symbol.upper()
    res = resolve_cik(sym, tmap=tmap, check_filings=check_filings)
    if res["cik"] is None:
        raise RuntimeError(f"{sym}: {res['guard_note']}")
    path = FACTS_DIR / f"{sym}.json"
    facts = None
    if path.exists() and not refresh and _cache_fresh(path):
        try:
            facts = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            facts = None
    if facts is None:
        facts = _get_json(FACTS_API.format(cik=f"{res['cik']:010d}"))
        time.sleep(REQUEST_SLEEP)
        FACTS_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(facts))
    meta = {"symbol": sym, "cik": res["cik"], "title": res["title"],
            "cik_src": res["cik_src"], "cik_ok": res["cik_ok"],
            "guard_note": res["guard_note"],
            "fetched_at": datetime.now(timezone.utc).isoformat()}
    if asof:
        meta["asof"] = asof
    return {"facts": facts, "meta": meta}


# ------------------------------------------------------------- extraction --

def _fact_node(facts: dict, tag: str, ns: str = "us-gaap") -> dict | None:
    node = ((facts.get("facts") or {}).get(ns) or {}).get(tag)
    if not node and ns != "dei":
        node = ((facts.get("facts") or {}).get("dei") or {}).get(tag)
    return node


def _entries(facts: dict, tag: str, unit: str) -> list[dict]:
    node = _fact_node(facts, tag)
    if not node:
        return []
    units = node.get("units") or {}
    return units.get(unit) or next(iter(units.values()), [])


def _filed_ok(e: dict, asof: str | None) -> bool:
    if not asof:
        return True
    f = e.get("filed")
    return bool(f) and f <= asof


def annual_series(facts: dict, tag: str, unit: str = "USD",
                  min_pts: int = 1,
                  asof: str | None = None) -> dict[str, float]:
    """companyfacts tag -> {end_date: value} for ANNUAL facts only.

    Duration facts: keeps entries spanning ~1 fiscal year (330-380d),
    deduped per (start,end) by latest 'filed' <= asof (handles 10-K/A
    restatements; with asof set this approximates PIT — see module
    docstring). Instant facts: no 'start', keep only fp=='FY' entries
    (fall back to unfiltered if the filer doesn't tag fp).
    """
    entries = [e for e in _entries(facts, tag, unit)
               if _filed_ok(e, asof)]
    best: dict[tuple, dict] = {}
    for e in entries:
        end = e.get("end")
        if not end:
            continue
        start = e.get("start")
        if start:
            try:
                days = (datetime.fromisoformat(end)
                        - datetime.fromisoformat(start)).days
            except ValueError:
                continue
            if not (330 <= days <= 380):
                continue
            key = (start, end)
        else:
            # instant fact: companyfacts mixes FY and quarterly balance-
            # sheet dates — keep only fp=='FY' entries.
            if e.get("fp") and e.get("fp") != "FY":
                continue
            key = (None, end)
        prev = best.get(key)
        if prev is None or (e.get("filed") or "") > (prev.get("filed") or ""):
            best[key] = e
    out: dict[str, float] = {}
    for (s, end), e in best.items():
        v = e.get("val")
        if isinstance(v, (int, float)):
            out[end] = float(v)
    if not out:  # fp filter too strict for this filer — retry unfiltered
        return annual_series_unfiltered(facts, tag, unit, asof=asof)
    return out


def annual_series_unfiltered(facts: dict, tag: str, unit: str,
                             asof: str | None = None
                             ) -> dict[str, float]:
    best: dict[str, float] = {}
    for e in _entries(facts, tag, unit):
        if not _filed_ok(e, asof):
            continue
        end, v = e.get("end"), e.get("val")
        if end and isinstance(v, (int, float)):
            best[end] = float(v)
    return best


def pick(facts: dict, key: str, unit: str = "USD", min_pts: int = 3,
         asof: str | None = None) -> tuple[str | None, dict[str, float],
                                           list[str]]:
    """First fallback-list tag whose series reaches the most recent FY
    wins — filers migrate between tags over time (V stopped tagging
    StockholdersEquity ~2011 and moved to the NCI-including variant).
    Returns (tag, series, missing_tags)."""
    cands = []
    missing = []
    for tag in CONCEPTS[key]:
        s = annual_series(facts, tag, unit, asof=asof)
        if len(s) >= min_pts:
            cands.append((tag, s))
        else:
            missing.append(tag)
    if not cands:
        return None, {}, missing
    tag, s = max(cands, key=lambda ts: max(ts[1]))
    return tag, s, missing


def _minus_days(date_str: str, days: int) -> str:
    from datetime import timedelta
    return (datetime.fromisoformat(date_str) - timedelta(days=days)
            ).date().isoformat()


def latest(series: dict) -> tuple[str | None, float | None]:
    if not series:
        return None, None
    k = max(series)
    return k, series[k]


def avg_last(series: dict, n: int = 3) -> float | None:
    vals = [v for _, v in sorted(series.items())[-n:]]
    return sum(vals) / len(vals) if vals else None


def frac_pos(series: dict, years: int = 5) -> tuple[float, int]:
    rows = sorted(series.items())[-years:]
    if not rows:
        return 0.0, 0
    return sum(1 for _, v in rows if v > 0) / len(rows), len(rows)


def ratio_cv(num: dict, den: dict, years: int = 5) -> float | None:
    dates = sorted(set(num) & set(den))[-years:]
    rats = [num[d] / den[d] for d in dates if den[d]]
    if len(rats) < 3:
        return None
    mu = statistics.mean(rats)
    if mu == 0:
        return None
    return statistics.pstdev(rats) / abs(mu)


# ------------------------------------------------------------- metrics ----

def extract_metrics(sym: str, facts: dict, price: float,
                    sector: str, asof: str | None = None,
                    shares_hint: float | None = None,
                    yahoo_fill: dict | None = None) -> dict:
    """Build the metric dict score()/intrinsic_value() consume — same
    keys compute_metrics() emits in vi-score.py, sourced from EDGAR.

    yahoo_fill (optional): {"shares":…, "held_insiders":…,
    "held_institutions":…} from quoteSummary — secondary fill only,
    applied when the XBRL chain can't produce the value.
    """
    m: dict = {"symbol": sym, "region": "US", "sector": sector,
               "price": price}
    tags: dict[str, object] = {}

    def S(key, unit="USD", n=3):
        tag, s, missing = pick(facts, key, unit, n, asof=asof)
        tags[key] = tag
        tags[f"{key}_missing"] = missing
        return tag, s

    _, rev = S("revenue")
    _, ni = S("ni")
    _, opinc = S("opinc")
    tag_g, gross = S("gross")
    _, cost_rev = S("cost_rev")
    if not gross and cost_rev and rev:
        # derive gross profit = revenue - cost of revenue (WMT case)
        gross = {d: rev[d] - cost_rev[d]
                 for d in sorted(set(rev) & set(cost_rev))}
        if len(gross) < 3:
            gross = {}
    tags["gross_derived"] = bool(gross and not tag_g)
    _, eq = S("equity")
    _, assets = S("assets")
    _, ltd = S("ltd")
    _, ltdc = S("ltd_cur")
    _, std = S("std")
    _, cash = S("cash")
    _, ocf = S("ocf")
    _, capex = S("capex")
    _, da = S("da")
    _, intexp = S("int_exp")
    _, rd = S("rd")
    _, div_pd = S("div_pd")
    tag_sh, shares_w, _ = pick(facts, "shares_wavg", "shares", 3,
                               asof=asof)
    tags["shares_wavg"] = tag_sh
    # dei EntityCommonStockSharesOutstanding is an instant fact; the
    # fp=='FY' filter inside annual_series keeps only cover-page FY dates
    _, eps_s = S("eps_dil", "USD/shares", n=1)
    dei = ((facts.get("facts") or {}).get("dei") or {})
    ents = (annual_series(facts, "EntityCommonStockSharesOutstanding",
                          "shares", asof=asof)
            if "EntityCommonStockSharesOutstanding" in dei else {})
    ni_latest_end = sorted(ni)[-1] if ni else None
    # XBRL unit heterogeneity: some filers tag wavg shares in actual
    # count, others in millions/thousands under the same "shares" unit
    # (verified MCD 2026-12-14: wavg=716.4 vs dei cover=705,784,744).
    # The dei cover count is the magnitude anchor — share counts don't
    # move 100x, so a >50x mismatch means a unit scale, not real drift.
    if shares_w and ents:
        w_last = sorted(shares_w.items())[-1][1]
        d_last = sorted(ents.items())[-1][1]
        if w_last and d_last and w_last > 0:
            ratio = d_last / w_last
            if ratio > 50 or ratio < 0.02:
                scale = 10 ** round(math.log10(ratio))
                shares_w = {d: v * scale for d, v in shares_w.items()}
                tags["shares_wavg_scaled"] = scale
    shares = None
    shares_src = None
    yf = yahoo_fill or {}
    # wavg-share series can go stale for years (BRK-B: last FY fact
    # 2014; V: tag absent entirely). Same freshness rule as dei: only
    # trust it if its latest end is within ~18mo of the latest FY end.
    shares_w_fresh = bool(
        shares_w and (not ni_latest_end
                      or max(shares_w) >= _minus_days(ni_latest_end, 550)))
    if not shares_w_fresh and shares_w:
        tags["shares_wavg_stale"] = max(shares_w)
        shares_w = {}
    if shares_hint:
        shares, shares_src = shares_hint, "manual_override"
    elif shares_w:
        shares, shares_src = sorted(shares_w.items())[-1][1], "xbrl_wavg"
    elif ents and (not ni_latest_end
                   or max(ents) >= _minus_days(ni_latest_end, 550)):
        # dei cover count only trusted if fresh vs latest FY end —
        # filers let it go stale for years (V: last tagged 2010)
        shares, shares_src = sorted(ents.items())[-1][1], "dei_cover"
    elif eps_s and ni:
        # EPS-implied diluted shares = NI / EPS (V has no wavg-share tag)
        ni_e = ni[sorted(ni)[-1]]
        eps_e = eps_s[sorted(eps_s)[-1]]
        if ni_e and eps_e and eps_e > 0:
            shares, shares_src = ni_e / eps_e, "eps_implied"
    if shares is None and yf.get("shares"):
        # secondary fill: Yahoo quoteSummary sharesOutstanding /
        # impliedSharesOutstanding — closes the tag-gap filer gap
        # (and, with heldPercentInsiders below, the owner-alignment gap)
        shares, shares_src = float(yf["shares"]), "yahoo_secondary"
    m["shares"] = shares
    tags["shares_src"] = shares_src or "none"
    m["tags"] = tags

    ni_rows = sorted(ni.items())
    m["ni_history"] = [v for _, v in ni_rows]
    m["ni_frac_pos"], m["ni_years"] = frac_pos(ni)
    ni_pos = [v for v in m["ni_history"] if v > 0]
    if len(ni_pos) >= 3:
        m["ni_swing"] = max(ni_pos) / min(ni_pos)
        m["ni_pos_median"] = statistics.median(ni_pos)
    else:
        m["ni_swing"] = None
        m["ni_pos_median"] = None

    fcf = {}
    for d in sorted(set(ocf) & set(capex)):
        fcf[d] = ocf[d] - abs(capex[d])
    fcf_rows = sorted(fcf.items())
    m["fcf_history"] = [v for _, v in fcf_rows]
    m["fcf_frac_pos"], m["fcf_years"] = frac_pos(fcf)

    _, ni_v = latest(ni)
    _, eq_v = latest(eq)
    _, ast_v = latest(assets)
    _, ltd_v = latest(ltd)
    _, ltdc_v = latest(ltdc)
    _, std_v = latest(std)
    _, cash_v = latest(cash)
    _, opinc_v = latest(opinc)
    _, da_v = latest(da)
    _, intexp_v = latest(intexp)
    _, rev_v = latest(rev)
    _, capex_v = latest(capex)
    _, rd_v = latest(rd)

    # debt approx: LTD(+noncurrent variant) + current slice + STD
    debt_parts = [v for v in (ltd_v, ltdc_v, std_v) if v]
    debt = sum(debt_parts) if debt_parts else None
    ebit = opinc_v
    ebitda = (ebit + da_v) if (ebit is not None and da_v is not None) else ebit
    m.update({"revenue": rev_v, "equity": eq_v, "assets": ast_v,
              "debt": debt, "cash": cash_v, "ebit": ebit, "da": da_v,
              "opinc": opinc_v, "int_exp": intexp_v, "ebitda": ebitda,
              "capex": capex_v, "rd": rd_v})

    if eq_v and ni_v is not None:
        m["roe"] = ni_v / eq_v
    else:
        m["roe"] = None
    nopat = opinc_v * 0.75 if opinc_v is not None else None
    ic = eq_v + (debt or 0) - (cash_v or 0) if eq_v is not None else None
    m["roic"] = nopat / ic if (nopat is not None and ic and ic > 0) else None
    net_debt = (debt or 0) - (cash_v or 0) if (debt is not None or cash_v) else None
    m["net_debt"] = net_debt
    m["net_debt_ebitda"] = (net_debt / ebitda
                            if net_debt is not None and ebitda and ebitda > 0
                            else None)
    m["interest_coverage"] = (opinc_v / intexp_v
                              if intexp_v and intexp_v > 0
                              and opinc_v is not None else None)

    fcf_avg3 = avg_last(fcf)
    ni_avg3 = avg_last(ni)
    m["fcf_avg3"], m["ni_avg3"] = fcf_avg3, ni_avg3
    mktcap = price * shares if (price and shares) else None
    m["market_cap"] = mktcap
    if shares and fcf_avg3 and price:
        m["fcf_yield"] = fcf_avg3 / (shares * price)
        m["oe_per_share"] = fcf_avg3 / shares
    else:
        m["fcf_yield"] = m["oe_per_share"] = None
    if shares and ni_avg3 and price:
        m["earnings_yield"] = ni_avg3 / (shares * price)
    else:
        m["earnings_yield"] = None

    # mid-cycle normalisation (mirror compute_metrics scorer="v2" leg)
    m["ni_norm"] = ni_avg3
    if (m.get("ni_swing") and m["ni_swing"] > 2.0
            and m.get("ni_pos_median") is not None):
        cands = [v for v in (ni_avg3, m["ni_pos_median"])
                 if v is not None and v > 0]
        if cands:
            m["ni_norm"] = min(cands)
    if shares and m.get("ni_norm") and price:
        m["earnings_yield_norm"] = m["ni_norm"] / (shares * price)
    else:
        m["earnings_yield_norm"] = None

    # margin CVs on revenue denominator
    m["op_margin_cv_ts"] = ratio_cv(opinc, rev)
    m["gp_margin_cv_ts"] = ratio_cv(gross, rev)
    m["op_margin_cv"] = m["gross_margin_cv"] = None

    if capex_v is not None and rev_v and rev_v > 0:
        m["capex_rev"] = abs(capex_v) / rev_v
    else:
        m["capex_rev"] = None
    m["has_rd"] = bool(rd_v and rev_v and rd_v / rev_v > 0.02)
    m["rd_rev"] = (rd_v / rev_v) if (rd_v and rev_v and rev_v > 0) else None

    m["has_fcf"], m["has_ni"], m["has_bs"] = bool(fcf), bool(ni), bool(eq or assets)

    # valuation approximations (no TTM PE in companyfacts)
    # owner alignment: EDGAR has no insider-ownership tag; the Yahoo
    # secondary fill supplies heldPercentInsiders/Institutions when
    # requested — else neutral via None.
    m["held_insiders"] = yf.get("held_insiders")
    m["held_institutions"] = yf.get("held_institutions")
    dps_hist: dict[str, float] = {}
    if div_pd and shares:
        sh_for = shares_w or {}
        latest_sh = shares
        for d, dv in sorted(div_pd.items()):
            sh = sh_for.get(d) or latest_sh
            if sh:
                dps_hist[d] = dv / sh
    _, dps_v = latest(dps_hist)
    if dps_v and shares and mktcap:
        m["dividend_yield"] = dps_v / m["price"]
        m["dividend_rate"] = dps_v
    else:
        m["dividend_yield"] = m["dividend_rate"] = None
    if dps_hist and m["price"]:
        vals = [v for v in dps_hist.values() if v > 0][-5:]
        m["div5y_avg_yield"] = (sum(vals) / len(vals) / m["price"]
                                if vals else None)
    else:
        m["div5y_avg_yield"] = None
    if ni_v and shares and price:
        m["trailing_pe"] = price / (ni_v / shares)   # latest-FY P/E
    else:
        m["trailing_pe"] = None
    m["price_book"] = (mktcap / eq_v) if (mktcap and eq_v) else None
    m["forward_pe"] = None
    return m


# ------------------------------------------------------- Yahoo secondary --

def _load_vi_score():
    spec = importlib.util.spec_from_file_location(
        "vi_score", ROOT / "scripts" / "trading" / "vi" / "vi-score.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def yahoo_secondary(symbol: str, y=None) -> dict:
    """One quoteSummary call for fields EDGAR lacks: sector label,
    sharesOutstanding/impliedSharesOutstanding (shares fallback),
    heldPercentInsiders/Institutions (owner alignment). Returns {} on
    failure — callers treat every field as optional."""
    try:
        if y is None:
            vi = _load_vi_score()
            y = vi.Yahoo()
        # quoteType isn't in vi-score's QS_MODULES — request it here so
        # the sector label comes back in the same call.
        import urllib.parse
        qs = {}
        for host in ("query2", "query1"):
            url = (f"https://{host}.finance.yahoo.com/v10/finance/"
                   "quoteSummary/" + urllib.parse.quote(symbol, safe="")
                   + "?modules=quoteType,summaryProfile,summaryDetail,"
                     "defaultKeyStatistics,financialData"
                   + f"&crumb={y.crumb}")
            try:
                d = y._get(url)
                qs = (((d.get("quoteSummary") or {})
                       .get("result")) or [{}])[0] or {}
                break
            except Exception:  # noqa: BLE001 — try next host
                continue
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)[:160]}
    sd = qs.get("summaryDetail") or {}
    ks = qs.get("defaultKeyStatistics") or {}
    sp = qs.get("summaryProfile") or {}
    vi = _load_vi_score()
    shares = (vi._raw(sd.get("sharesOutstanding"))
              or vi._raw(ks.get("impliedSharesOutstanding")))
    return {
        "sector": sp.get("sector") or None,
        "sector_disp": sp.get("sectorDisp") or None,
        "industry": sp.get("industryDisp") or sp.get("industry") or None,
        "shares": shares,
        "held_insiders": vi._pct(ks.get("heldPercentInsiders")),
        "held_institutions": vi._pct(ks.get("heldPercentInstitutions")),
    }


def sector_of(symbol: str, yfill: dict | None = None) -> str:
    """GICS-ish sector label: Yahoo quoteType (same surface the TH
    pipeline already reports). Falls back to 'Unknown'."""
    if yfill and yfill.get("sector"):
        return yfill["sector"]
    return "Unknown"


# ------------------------------------------------------------------ cli --

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("fetch", help="fetch+cache companyfacts")
    p.add_argument("symbols", nargs="+")
    p.add_argument("--refresh", action="store_true")
    p.add_argument("--asof", default=None,
                   help="PIT: only facts filed on/before this date")
    p.add_argument("--no-guard", action="store_true",
                   help="skip the periodic-filings CIK guard")

    p = sub.add_parser("resolve", help="show CIK resolution + guard")
    p.add_argument("symbols", nargs="+")

    p = sub.add_parser("facts", help="dump extracted annual series")
    p.add_argument("symbol")
    p.add_argument("--concept", default="revenue",
                   choices=sorted(CONCEPTS))
    p.add_argument("--unit", default="USD")
    p.add_argument("--asof", default=None)

    args = ap.parse_args()

    if args.cmd == "fetch":
        tmap = load_ticker_map()
        ok = bad = 0
        for sym in args.symbols:
            try:
                r = fetch_companyfacts(sym, refresh=args.refresh,
                                       asof=args.asof, tmap=tmap,
                                       check_filings=not args.no_guard)
                meta = r["meta"]
                verdict = ("OK " if meta["cik_ok"] else "BAD"
                           if meta["cik_ok"] is False else "?? ")
                print(f"{verdict} {sym:6s} cik={meta['cik']} "
                      f"src={meta['cik_src']} {meta['title'][:40]!r} "
                      f"tags={len((r['facts'].get('facts') or {}))}",
                      flush=True)
                ok += 1
            except Exception as e:  # noqa: BLE001
                bad += 1
                print(f"ERR  {sym:6s} {e}", file=sys.stderr, flush=True)
        print(f"fetch done: ok={ok} err={bad}")
        return 0 if bad == 0 else 1

    if args.cmd == "resolve":
        for sym in args.symbols:
            r = resolve_cik(sym)
            print(json.dumps(r, indent=1))
        return 0

    if args.cmd == "facts":
        r = fetch_companyfacts(args.symbol, asof=args.asof)
        tag, s, missing = pick(r["facts"], args.concept, args.unit,
                               asof=args.asof)
        print(f"{args.symbol} concept={args.concept} tag={tag} "
              f"missing={missing}")
        for d, v in sorted(s.items()):
            print(f"  {d}  {v:,.0f}")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
