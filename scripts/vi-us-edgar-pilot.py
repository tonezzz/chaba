#!/usr/bin/env python3
"""vi-us-edgar-pilot.py — PILOT scorer for the VI-US extension design card.

ADVISORY ONLY. Scores ~12 hand-picked US large caps through the SAME
Layer-1 score()/intrinsic_value() math as scripts/vi-score.py (imported,
not modified), but sources fundamentals from SEC EDGAR companyfacts
(free, filed-dated, PIT-capable) instead of Yahoo. No changes to the
live vi-score.py gate, selection, or paper book. US names stay out of
the paper track until a separate promotion decision.

Concept -> metric mapping mirrors compute_metrics() in vi-score.py.
Known gaps vs the Yahoo path (documented in
docs/reports/vi-us-extension-2026-12-14.md):
  - insider ownership % is NOT in companyfacts -> held_insiders=None
    (scorer falls back to neutral 0.3)
  - no sector/industry tags -> GICS map is hardcoded per pilot name
  - bank/REIT income statements lack GrossProfit/OperatingIncomeLoss/
    capex tags -> margin-CV, capex/rev, FCF terms degrade to defaults
  - debt is approximated (LTD noncurrent+current + DebtCurrent/STD);
    meaningless for financials anyway
  - trailing_pe uses latest-FY NI/share (no TTM tag chain built)

Usage:
    python3 scripts/vi-us-edgar-pilot.py            # score all pilot names
    python3 scripts/vi-us-edgar-pilot.py --json out.json
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import statistics
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "vi-us-pilot"
FACTS = DATA / "facts"
BARS = DATA / "bars"
UA = {"User-Agent": "chaba-vi-us-pilot research contact@tony.local"}

# GICS-ish sector per pilot name (hardcoded — EDGAR has no sector tag).
PILOT = {
    "JPM": "Financials", "BAC": "Financials",
    "CAT": "Industrials", "HON": "Industrials",
    "MSFT": "Information Technology",
    "WMT": "Consumer Staples", "KO": "Consumer Staples",
    "JNJ": "Health Care",
    "XOM": "Energy",
    "NEE": "Utilities",
    "PLD": "Real Estate",
    "V":   "Financials",
}

# concept fallback lists, first tag with >=3 annual points wins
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
}

FIN_SECTORS = {"Financials"}

# Hand-filled share counts for pilot names whose XBRL share tags are
# absent/stale (verified 2026-12-14). V: implied from Nasdaq-reported
# market cap $772.68B / ~$429.4 = ~1.80B; dei cover-page count is a
# stale 2009 value and no wavg-share/EPS tag exists. Production build
# needs a real shares source (see design doc).
SHARES_OVERRIDE = {"V": 1.80e9}


def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def annual_series(facts: dict, tag: str, unit: str = "USD",
                  min_pts: int = 1) -> dict[str, float]:
    """companyfacts tag -> {end_date: value} for ANNUCLY facts only.

    Duration facts: keeps entries spanning ~1 fiscal year (330-380d),
    deduped per (start,end) by latest 'filed' (handles 10-K/A
    restatements — still not true PIT, see design doc). Instant facts:
    no 'start', dedupe per 'end'."""
    node = ((facts.get("facts") or {}).get("us-gaap") or {}).get(tag) \
        or ((facts.get("facts") or {}).get("dei") or {}).get(tag)
    if not node:
        return {}
    units = node.get("units") or {}
    entries = units.get(unit) or next(iter(units.values()), [])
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
            # sheet dates — keep only fp=='FY' entries (fall back to
            # unfiltered if a filer doesn't tag fp).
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
        return annual_series_unfiltered(facts, tag, unit)
    return out


def annual_series_unfiltered(facts: dict, tag: str, unit: str
                             ) -> dict[str, float]:
    node = ((facts.get("facts") or {}).get("us-gaap") or {}).get(tag) \
        or ((facts.get("facts") or {}).get("dei") or {}).get(tag)
    if not node:
        return {}
    units = node.get("units") or {}
    entries = units.get(unit) or next(iter(units.values()), [])
    best: dict[str, float] = {}
    for e in entries:
        end, v = e.get("end"), e.get("val")
        if end and isinstance(v, (int, float)):
            best[end] = float(v)
    return best


def pick(facts: dict, key: str, unit: str = "USD",
         min_pts: int = 3) -> tuple[str | None, dict[str, float]]:
    """First fallback-list tag wins, EXCEPT we prefer the candidate whose
    series reaches the most recent fiscal year — filers migrate between
    tags over time (e.g. V stopped tagging StockholdersEquity ~2011 and
    moved to ...IncludingPortionAttributableToNoncontrollingInterest)."""
    cands = []
    for tag in CONCEPTS[key]:
        s = annual_series(facts, tag, unit)
        if len(s) >= min_pts:
            cands.append((tag, s))
    if not cands:
        return None, {}
    tag, s = max(cands, key=lambda ts: max(ts[1]))
    return tag, s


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


def extract_metrics(sym: str, facts: dict, price: float,
                    sector: str) -> dict:
    """Build the metric dict score()/intrinsic_value() consume — same
    keys compute_metrics() emits in vi-score.py."""
    m: dict = {"symbol": sym, "region": "US", "sector": sector,
               "price": price}
    tags: dict[str, str] = {}

    def S(key, unit="USD", n=3):
        tag, s = pick(facts, key, unit, n)
        tags[key] = tag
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
    tag_sh, shares_w = pick(facts, "shares_wavg", "shares")
    tags["shares_wavg"] = tag_sh
    # dei EntityCommonStockSharesOutstanding is an instant fact; the
    # fp=='FY' filter inside annual_series keeps only cover-page FY dates
    _, eps_s = S("eps_dil", "USD/shares", n=1)
    dei = ((facts.get("facts") or {}).get("dei") or {})
    ents = annual_series(facts, "EntityCommonStockSharesOutstanding",
                         "shares") if "EntityCommonStockSharesOutstanding" in dei else {}
    ni_latest_end = sorted(ni)[-1] if ni else None
    shares = None
    if sym in SHARES_OVERRIDE:
        shares = SHARES_OVERRIDE[sym]
        tags["shares_src"] = "manual_override"
    elif shares_w:
        shares = sorted(shares_w.items())[-1][1]
    elif ents and (not ni_latest_end
                   or max(ents) >= _minus_days(ni_latest_end, 550)):
        # dei cover count is only trusted if fresh vs latest FY end —
        # filers let it go stale for years (V: last tagged 2010)
        shares = sorted(ents.items())[-1][1]
    elif eps_s and ni:
        # EPS-implied diluted shares = NI / EPS (V has no wavg-share tag)
        ni_e = ni[sorted(ni)[-1]] if ni else None
        eps_e = eps_s[sorted(eps_s)[-1]] if eps_s else None
        if ni_e and eps_e and eps_e > 0:
            shares = ni_e / eps_e
            tags["shares_src"] = "eps_implied"
    m["shares"] = shares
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
    m["held_insiders"] = None          # NOT available in EDGAR
    m["held_institutions"] = None
    # dividends: total-cash-paid / wavg shares per FY -> DPS -> yield vs
    # CURRENT price (approximation — historical prices not fetched)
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


def _load_vi_score():
    spec = importlib.util.spec_from_file_location(
        "vi_score", ROOT / "scripts" / "vi-score.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_cb():
    spec = importlib.util.spec_from_file_location(
        "candle_backtest", ROOT / "scripts" / "candle-backtest.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--scorer", choices=("v1", "v2", "v3"), default="v1")
    ap.add_argument("--json", type=Path, default=None)
    ap.add_argument("--tickers", nargs="*", default=None)
    args = ap.parse_args()

    vi = _load_vi_score()
    cb = _load_cb()
    today = datetime.now().strftime("%Y-%m-%d")
    names = args.tickers or list(PILOT)

    out = []
    for sym in names:
        fpath = FACTS / f"{sym}.json"
        if not fpath.exists():
            print(f"{sym}: no companyfacts cache", file=sys.stderr)
            continue
        facts = json.loads(fpath.read_text())
        try:
            bars = cb.fetch_bars(sym, "2025-06-01", today,
                                 cache_dir=BARS)
            price = bars[-1].c
        except Exception as e:  # noqa: BLE001
            print(f"{sym}: price fetch failed {e}", file=sys.stderr)
            continue
        m = extract_metrics(sym, facts, price, PILOT.get(sym, "?"))
        total, comps = vi.score(m, "US", args.scorer)
        iv, iv_fcf, iv_earn = vi.intrinsic_value(m, "US", args.scorer)
        px = m["price"]
        mos = bool(iv and px <= vi.MOS_RATIO * iv)
        rec = {k: m.get(k) for k in (
            "symbol", "sector", "price", "market_cap", "roe", "roic",
            "net_debt_ebitda", "interest_coverage", "ni_frac_pos",
            "ni_years", "ni_swing", "fcf_frac_pos", "fcf_years",
            "fcf_yield", "earnings_yield", "trailing_pe", "price_book",
            "dividend_yield", "div5y_avg_yield", "capex_rev", "rd_rev",
            "revenue", "equity", "debt", "cash", "ebitda", "shares",
            "ni_avg3", "fcf_avg3", "ni_norm", "earnings_yield_norm")}
        rec.update({"score": round(total, 1),
                    "components": {k: round(v, 3) for k, v in comps.items()},
                    "iv": iv, "iv_fcf": iv_fcf, "iv_earn": iv_earn,
                    "mos_flag": mos,
                    "gate": bool(total >= vi.GATE_SCORE and mos),
                    "p_iv": (px / iv) if iv else None,
                    "missing": [k for k, t in m["tags"].items() if not t]})
        out.append(rec)
        gate = "GATE" if rec["gate"] else "    "
        print(f"{gate} {sym:5s} score={total:5.1f} px={px:>9.2f} "
              f"iv={iv and round(iv,2)} roe={m.get('roe') and round(m['roe'],3)} "
              f"nd/ebitda={m.get('net_debt_ebitda') and round(m['net_debt_ebitda'],2)}",
              flush=True)

    out.sort(key=lambda r: -r["score"])
    payload = {"generated_at": datetime.now(timezone.utc).isoformat(),
               "scorer": args.scorer, "source": "SEC EDGAR companyfacts",
               "results": out}
    jpath = args.json or DATA / f"vi-us-edgar-pilot-{args.scorer}-{today}.json"
    jpath.parent.mkdir(parents=True, exist_ok=True)
    jpath.write_text(json.dumps(payload, indent=1, default=str))
    print(f"\nwrote {jpath}  scored={len(out)} "
          f"gated={sum(1 for r in out if r['gate'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
