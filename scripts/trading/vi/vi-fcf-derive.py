#!/usr/bin/env python3
"""vi-fcf-derive.py — derive FCF for SET names from BS/IS diffs.

Card: vi-thai-cashflow-fix (advisory only — does NOT touch vi-score.py
gate/selection or vi-paper.py).

Why: Yahoo's quoteSummary cashflowStatementHistory module is gutted for
.BK names. The fundamentals-timeseries endpoint still serves
annualFreeCashFlow/annualOperatingCashFlow/annualCapitalExpenditure for
most .BK names today, but coverage is spotty for a few names and there
is no independent check. This script derives a pre-financing cash-flow
estimate from SET factsheet balance-sheet / income-statement diffs and
stores it in the vi-score fundamentals cache as a new `set_fcf` field
for future scorer variants.

Formula (per consecutive pair of annual BS snapshots d0 -> d1, ~1y apart):

    fcf_derived = (Cash1 - Cash0) - (Debt1 - Debt0)
                  - (Equity1 - Equity0) + NI1          [+ OCI ignored]

Derivation: dCash = CFO + CFI + CFF, and CFF = dDebt + dEquity - NI -
OCI (dividends/buybacks/issuance are already inside the book-equity
delta), so dCash - dDebt - dEquity + NI = CFO + CFI — pre-financing
cash generation ~= OCF + ICF ~= OCF - capex when investing is mostly
capex.  The card's literal text said "+ dividends"; the accounting
identity actually carries "+ net income" (dividends cancel against the
equity delta).  Both variants are computed; validation picks the
better one empirically — see docs/reports/vi-fcf-derive-*.md.

Data sources (all read-only):
  * SET factsheet API harvest  <factsheet-root>/api/<T>/
      factsheet_fin_bs.json  — normalized 6xx accounts, thousand THB:
          601 cash_equivalents, 622 equity_parent, 623 minority_interest
          (NOTE: form-6 filings expose NO interest-bearing-debt line —
          only aggregate liabilities 611/612/613 — so debt comes from
          the Yahoo timeseries cache; see --debt-source)
      factsheet_fin_is.json  — 633 net_profit_parent (parent NI, pairs
          with parent equity 622)
      factsheet_fin_cf.json  — 635 OCF, 636 ICF, 637 net financing,
          638 net cash change  -> validation targets (disclosed CF)
      stock_divhist.json     — XD dividend events; dps attributed to the
          fiscal year via endOperation (falls back to paymentDate)
  * vi-score fundamentals cache <fund-dir>/<SYM>.json (Yahoo crumb
      caches): timeseries annualTotalDebt / annualCashAndCashEquivalents
      / annualStockholdersEquity / annualNetIncome / annualFreeCashFlow
      / annualOperatingCashFlow / annualCapitalExpenditure, plus
      defaultKeyStatistics.sharesOutstanding for DPS->THB conversion.

Only filings whose beginDate->endDate span is ~12 months (350-380d)
count as annual points; consecutive pairs must be 340-380d apart so
stub periods and FY-end changes don't produce bogus diffs.

Usage:
    vi-fcf-derive.py --factsheet-root <set50_factsheets> \
        --fund-dir <data/vi-score/fundamentals> [--enrich] [--report-md F]
    vi-fcf-derive.py --factsheet-root ... --fund-dir ... --panel-out F.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

THB = 1000.0  # normalized factsheet amounts are thousand THB

# Per-form account-code maps for the SET factsheet normalized series.
# accountFormId 6 = industrial/generic (23-account 6xx chart); 1 =
# commercial bank; 2 = finance company; 4 = insurance; 5 = investment
# fund/REIT-style (DIF) — the last has no real equity/NI lines, its
# "equity" is fund units, so FCF is not meaningful (still computed,
# flagged fi/fund in the row).
#   cash / equity_parent / minority / debt / ni / ocf / icf / ncc
FORM_MAP = {
    6: {"cash": "601", "equity_parent": "622", "minority": "623",
        "debt": None, "ni": "633", "ocf": "635", "icf": "636",
        "ncc": "638"},
    1: {"cash": "101", "equity_parent": "123", "minority": "124",
        "debt": "111", "ni": "139", "ocf": "141", "icf": "142",
        "ncc": "144"},
    2: {"cash": "201", "equity_parent": "216", "minority": None,
        "debt": "208", "ni": "228", "ocf": "230", "icf": "231",
        "ncc": "233"},
    4: {"cash": "401", "equity_parent": "416", "minority": None,
        "debt": None, "ni": "428", "ocf": "430", "icf": "431",
        "ncc": "433"},
    5: {"cash": "501", "equity_parent": "511", "minority": None,
        "debt": None, "ni": None, "ocf": "523", "icf": None,
        "ncc": "525"},
}
FI_FORMS = {1, 2, 4, 5}          # financial institutions / funds
FUND_FORM = 5                    # not an operating company

YAHOO_TS = {
    "debt": "annualTotalDebt",
    "cash": "annualCashAndCashEquivalents",
    "equity": "annualStockholdersEquity",
    "ni": "annualNetIncome",
    "fcf": "annualFreeCashFlow",
    "ocf": "annualOperatingCashFlow",
    "capex": "annualCapitalExpenditure",
}

ANNUAL_MIN_SPAN, ANNUAL_MAX_SPAN = 350, 380   # filing is a FY report
PAIR_MIN_GAP, PAIR_MAX_GAP = 340, 380         # consecutive FY ends ~1y


def _load_json(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def _dt(s) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def _accounts(filing: dict) -> dict[str, float | None]:
    out = {}
    for a in filing.get("accounts") or []:
        code = a.get("accountCode")
        amt = a.get("amount")
        if code is None:
            continue
        try:
            out[str(code)] = float(amt) * THB if amt is not None else None
        except (TypeError, ValueError):
            out[str(code)] = None
    return out


def annual_series(api_dir: Path, endpoint: str) -> dict[str, dict]:
    """endpoint JSON -> {endDate ISO: {accounts, form, meta}} for annual
    (12-month-span) filings only.  Dedupe by endDate: latest downloadUrl
    wins (restatements/audit upgrades supersede)."""
    rows = _load_json(api_dir / f"{endpoint}.json")
    if not isinstance(rows, list):
        return {}
    best: dict[str, dict] = {}
    for f in rows:
        if not isinstance(f, dict):
            continue
        b, e = _dt(f.get("beginDate")), _dt(f.get("endDate"))
        if not b or not e:
            continue
        span = (e - b).days
        if not (ANNUAL_MIN_SPAN <= span <= ANNUAL_MAX_SPAN):
            continue
        key = e.date().isoformat()
        cur = best.get(key)
        # prefer the later downloadUrl (later filing/restatement)
        if cur is None or str(f.get("downloadUrl") or "") >= str(
                cur.get("downloadUrl") or ""):
            best[key] = f
    out = {}
    for k, v in best.items():
        try:
            form = int(v.get("accountFormId"))
        except (TypeError, ValueError):
            form = 6
        out[k] = {"accounts": _accounts(v), "form": form, "meta": {
            "quarter": v.get("quarter"), "year": v.get("year"),
            "downloadUrl": v.get("downloadUrl"),
            "isRestatement": v.get("isRestatement")}}
    return out


def _field(series: dict[str, dict], field: str) -> dict[str, float]:
    """{endDate: value} for a canonical field, resolving the account
    code per filing's accountFormId.  Fields with no code for a form
    (e.g. debt on form 6) are simply absent."""
    out = {}
    for d, v in series.items():
        code = FORM_MAP.get(v["form"], {}).get(field)
        if code is None:
            continue
        amt = v["accounts"].get(code)
        if amt is not None:
            out[d] = amt
    return out


def _merge(a: dict[str, float], b: dict[str, float]) -> dict[str, float]:
    out = dict(a)
    out.update({k: v for k, v in b.items() if v is not None})
    return out


def yahoo_series(rec: dict | None) -> dict[str, dict[str, float]]:
    """fundamentals cache record -> {series_name: {date: value}}."""
    ts = (rec or {}).get("timeseries") or {}
    return {name: dict(ts.get(t) or {})
            for name, t in YAHOO_TS.items()}


def _near(series: dict[str, float], date: str,
          tol_days: int = 60) -> tuple[float | None, str | None]:
    """Exact-date value, else nearest within tol_days.
    Returns (value, matched_date|None); (None, None) when no match."""
    if date in series:
        return series[date], date
    try:
        d0 = datetime.fromisoformat(date).date()
    except ValueError:
        return None, None
    best, bdate = None, None
    for ds, v in series.items():
        try:
            dd = abs((datetime.fromisoformat(ds).date() - d0).days)
        except ValueError:
            continue
        if dd <= tol_days and (bdate is None or dd < bdate[0]):
            best, bdate = v, (dd, ds)
    if best is None:
        return None, None
    return best, bdate[1]


def dividends_by_fy(divhist, fy_ends: list[str]) -> dict[str, float | None]:
    """Sum DPS*shares per fiscal year.  A dividend belongs to the FY whose
    (prev_fy_end, fy_end] window contains its endOperation (the period the
    dividend is *for*); falls back to paymentDate inside the window."""
    rows = divhist if isinstance(divhist, list) else []
    out: dict[str, float | None] = {}
    bounds = [None] + fy_ends  # window for fy_ends[i] is (fy_ends[i-1], fy_ends[i]]
    for i, e in enumerate(fy_ends):
        lo = bounds[i]
        tot = 0.0
        seen = False
        for r in rows:
            if not isinstance(r, dict):
                continue
            dps = r.get("dividend")
            try:
                dps = float(dps)
            except (TypeError, ValueError):
                continue
            # prefer endOperation (period the dividend covers)
            ref = _dt(r.get("endOperation")) or _dt(r.get("paymentDate"))
            if not ref:
                continue
            rd = ref.date().isoformat()
            if rd > e or (lo and rd <= lo):
                continue
            tot += dps
            seen = True
        out[e] = tot if seen else 0.0
    return out


def derive_symbol(sym: str, ticker: str, api_root: Path,
                  fund_rec: dict | None) -> dict:
    """All annual BS/IS/CF diffs for one symbol -> panel rows + meta."""
    api_dir = api_root / ticker
    bs = annual_series(api_dir, "factsheet_fin_bs") if api_dir.is_dir() else {}
    isu = annual_series(api_dir, "factsheet_fin_is") if api_dir.is_dir() else {}
    cf = annual_series(api_dir, "factsheet_fin_cf") if api_dir.is_dir() else {}
    divhist = _load_json(api_dir / "stock_divhist.json") \
        if api_dir.is_dir() else None

    cash = _field(bs, "cash")
    eq_p = _field(bs, "equity_parent")
    eq_t = _merge(eq_p, _field(bs, "minority"))
    ni_set = _field(isu, "ni")
    ocf_set = _field(cf, "ocf")
    icf_set = _field(cf, "icf")
    ncc_set = _field(cf, "ncc")
    debt_set = _field(bs, "debt")   # FI forms only (111/208)

    # entity form for flagging (dominant form across BS filings)
    forms = [v["form"] for v in bs.values()]
    dom_form = max(set(forms), key=forms.count) if forms else None
    is_fi = dom_form in FI_FORMS
    is_fund = dom_form == FUND_FORM

    ys = yahoo_series(fund_rec)
    fy_ends = sorted(cash.keys() & eq_p.keys())
    divs_dps = dividends_by_fy(divhist, fy_ends)  # DPS per FY end

    # shares for DPS->THB (Yahoo defaultKeyStatistics first; values are
    # {raw, fmt} dicts)
    shares = None
    ks = (((fund_rec or {}).get("quoteSummary") or {})
          .get("defaultKeyStatistics") or {})
    for key in ("sharesOutstanding", "impliedSharesOutstanding"):
        node = ks.get(key)
        v = node.get("raw") if isinstance(node, dict) else node
        try:
            if v is not None:
                shares = float(v)
                break
        except (TypeError, ValueError):
            continue

    rows = []
    prev = None
    for e in fy_ends:
        if prev is not None:
            d0, d1 = prev, e
            gap = (_dt(d1) - _dt(d0)).days if _dt(d1) and _dt(d0) else 0
            if PAIR_MIN_GAP <= gap <= PAIR_MAX_GAP:
                # debt must come from ONE consistent source across the
                # pair — mixing SET-native (FI forms) and Yahoo
                # annualTotalDebt bases produces garbage diffs (seen on
                # TIDLOR: -69B phantom deleveraging).  Prefer the SET
                # filing's own debt line when it covers both ends,
                # else Yahoo timeseries when it covers both.
                dset = {d0: debt_set.get(d0), d1: debt_set.get(d1)}
                dyah = {d0: _near(ys["debt"], d0)[0],
                        d1: _near(ys["debt"], d1)[0]}
                if all(v is not None for v in dset.values()):
                    debt0, debt1 = dset[d0], dset[d1]
                    debt_src = "set-api/set-api"
                elif all(v is not None for v in dyah.values()):
                    debt0, debt1 = dyah[d0], dyah[d1]
                    debt_src = "yahoo/yahoo"
                else:
                    debt0 = debt1 = None
                    debt_src = "none/missing"
                ni1 = ni_set.get(d1)
                ni_src = "set-api"
                if ni1 is None:
                    ni1, _ = _near(ys["ni"], d1)
                    ni_src = "yahoo" if ni1 is not None else None
                div_dps = divs_dps.get(d1)
                div_thb = (div_dps * shares
                           if div_dps is not None and shares else None)

                dc = cash[d1] - cash[d0]
                dd = (debt1 - debt0) if (debt1 is not None
                                         and debt0 is not None) else None
                de_p = eq_p[d1] - eq_p[d0]
                de_t = (eq_t[d1] - eq_t[d0]
                        if d1 in eq_t and d0 in eq_t else None)

                # identity variant: +NI ; literal card variant: +dividends
                fcf_id = (dc - dd - de_p + ni1) if (
                    dd is not None and ni1 is not None) else None
                fcf_lit = (dc - dd - de_p + (div_thb or 0.0)) if (
                    dd is not None) else None

                ocf1 = ocf_set.get(d1)
                icf1 = icf_set.get(d1)
                prefin = (ocf1 + icf1) if (ocf1 is not None
                                           and icf1 is not None) else None
                fcf_y, _ = _near(ys["fcf"], d1)
                ocf_y, _ = _near(ys["ocf"], d1)
                capex_y, _ = _near(ys["capex"], d1)
                rows.append({
                    "symbol": sym, "fy_end": d1, "fy_start": d0,
                    "gap_days": gap, "form": dom_form,
                    "fi": is_fi, "fund": is_fund,
                    "delta_cash": dc, "delta_debt": dd,
                    "delta_equity_parent": de_p,
                    "delta_equity_total": de_t,
                    "ni": ni1, "dividends": div_thb,
                    "div_dps": div_dps,
                    "fcf_derived": fcf_id,          # identity (+NI)
                    "fcf_literal": fcf_lit,         # card literal (+div)
                    "disclosed": {
                        "ocf": ocf1, "icf": icf1,
                        "pre_fin_cf": prefin,        # OCF+ICF ~ target
                        "net_cash_change": ncc_set.get(d1),
                        "yahoo_fcf": fcf_y, "yahoo_ocf": ocf_y,
                        "yahoo_ocf_minus_capex": (
                            ocf_y + capex_y
                            if ocf_y is not None and capex_y is not None
                            else None),
                    },
                    "sources": {
                        "cash": "set-api", "equity": "set-api",
                        "ni": ni_src,
                        "debt": debt_src,
                        "dividends": "set-api:stock_divhist",
                    },
                })
        prev = e
    return {"symbol": sym, "ticker": ticker, "fy_ends": fy_ends,
            "form": dom_form, "fi": is_fi, "fund": is_fund,
            "n_pairs": len(rows), "rows": rows}


def _err(est: float | None, act: float | None):
    if est is None or act is None or act == 0:
        return None
    return {"abs": est - act, "ape": abs(est - act) / abs(act)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--factsheet-root", type=Path, required=True,
                    help="set50_factsheets dir containing api/<T>/")
    ap.add_argument("--fund-dir", type=Path, required=True,
                    help="vi-score fundamentals cache dir (*.json)")
    ap.add_argument("--symbols", default=None,
                    help="comma-separated symbols (default: all cache files)")
    ap.add_argument("--panel-out", type=Path, default=None,
                    help="JSONL panel output (default: <fund-dir>/../"
                         "set-fcf-derived.jsonl)")
    ap.add_argument("--sidecar", type=Path, default=None,
                    help="durable sidecar panel (default: <fund-dir>/"
                         "set-fcf-derived.json)")
    ap.add_argument("--enrich", action="store_true",
                    help="write set_fcf field into each fundamentals cache "
                         "record (in place)")
    ap.add_argument("--report-md", type=Path, default=None)
    args = ap.parse_args()

    fund_dir = args.fund_dir
    panel_out = args.panel_out or fund_dir.parent / "set-fcf-derived.jsonl"
    sidecar = args.sidecar or fund_dir / "set-fcf-derived.json"

    if args.symbols:
        syms = [s.strip() for s in args.symbols.split(",") if s.strip()]
    else:
        syms = sorted(p.stem for p in fund_dir.glob("*.json")
                      if p.stem != "set-fcf-derived")

    all_rows, per_sym = [], {}
    for sym in syms:
        rec = _load_json(fund_dir / f"{sym}.json")
        ticker = sym[:-3] if sym.upper().endswith(".BK") else sym
        res = derive_symbol(sym, ticker, args.factsheet_root / "api",
                            rec)
        per_sym[sym] = res
        all_rows.extend(res["rows"])

    # ---- validation summary ------------------------------------------
    def collect(field, target):
        pairs = []
        for r in all_rows:
            est = r.get(field)
            act = (r.get("disclosed") or {}).get(target)
            e = _err(est, act)
            if e:
                pairs.append((r["symbol"], r["fy_end"], est, act, e))
        return pairs

    summary = {"n_symbols": len(syms), "n_rows": len(all_rows),
               "n_symbols_with_fcf": sum(
                   1 for s in per_sym.values()
                   if any(r.get("fcf_derived") is not None
                          for r in s["rows"])),
               "n_fi": sum(1 for s in per_sym.values() if s.get("fi")),
               "n_fund": sum(1 for s in per_sym.values()
                             if s.get("fund")),
               "coverage": round(
                   sum(1 for s in per_sym.values()
                       if any(r.get("fcf_derived") is not None
                              for r in s["rows"]))
                   / max(len(syms), 1), 4)}
    for variant in ("fcf_derived", "fcf_literal"):
        for target in ("pre_fin_cf", "yahoo_fcf",
                       "yahoo_ocf_minus_capex"):
            pairs = collect(variant, target)
            apes = [p[4]["ape"] for p in pairs]
            big = [p[4]["ape"] for p in pairs
                   if p[3] is not None and abs(p[3]) >= 5e9]
            summary[f"{variant}_vs_{target}"] = {
                "n": len(pairs),
                "mape": round(sum(apes) / len(apes), 4) if apes else None,
                "median_ape": round(
                    sorted(apes)[len(apes) // 2], 4) if apes else None,
                "mape_gt5b": round(sum(big) / len(big), 4)
                if big else None,
            }
        # FI split for the primary target — the BS-diff identity is
        # weak for financials (deposits/bank borrowings are operating,
        # not financing flows)
        row_ix = {(r["symbol"], r["fy_end"]): r for r in all_rows}
        pairs = collect(variant, "pre_fin_cf")
        for grp, pred in (("fi", lambda r: r.get("fi")),
                          ("nonfi", lambda r: not r.get("fi"))):
            apes = [p[4]["ape"] for p in pairs
                    if pred(row_ix.get((p[0], p[1])) or {})]
            summary[f"{variant}_vs_pre_fin_cf_{grp}"] = {
                "n": len(apes),
                "median_ape": round(
                    sorted(apes)[len(apes) // 2], 4) if apes else None,
            }

    # ---- outputs ------------------------------------------------------
    panel_out.parent.mkdir(parents=True, exist_ok=True)
    with panel_out.open("w") as f:
        for r in all_rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    sidecar_payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "method": "set-factsheet BS/IS diff: dCash - dDebt - dEquity "
                  "+ NI (pre-financing CF proxy); debt=Yahoo "
                  "annualTotalDebt (SET normalized BS has no debt line)",
        "symbols": {s: {r2["fy_end"]: r2["fcf_derived"]
                        for r2 in v["rows"]}
                    for s, v in per_sym.items()},
    }
    sidecar.write_text(json.dumps(sidecar_payload, indent=1))

    if args.enrich:
        n_enriched = 0
        for sym, res in per_sym.items():
            fp = fund_dir / f"{sym}.json"
            rec = _load_json(fp)
            if rec is None:
                continue
            years = {r["fy_end"]: {
                "fcf_derived": r["fcf_derived"],
                "fcf_literal": r["fcf_literal"],
                "fi": r.get("fi"), "fund": r.get("fund"),
                "debt_src": (r.get("sources") or {}).get("debt"),
                "disclosed_pre_fin_cf": (r.get("disclosed") or {})
                .get("pre_fin_cf"),
                "disclosed_ocf": (r.get("disclosed") or {}).get("ocf"),
                "disclosed_icf": (r.get("disclosed") or {}).get("icf"),
            } for r in res["rows"]}
            latest_fy = max(years) if years else None
            rec["set_fcf"] = {
                "derived_at": datetime.now(timezone.utc).isoformat(),
                "method": "set-factsheet BS/IS diff (card "
                          "vi-thai-cashflow-fix); debt=Yahoo "
                          "annualTotalDebt or SET-native FI debt line; "
                          "fcf_derived=null-safe for fi/fund names — "
                          "prefer disclosed_pre_fin_cf there",
                "years": years,
                "latest_fy": latest_fy,
                "latest_fcf": years.get(latest_fy, {}).get("fcf_derived")
                if latest_fy else None,
                "latest_pre_fin_cf": (
                    years.get(latest_fy, {})
                    .get("disclosed_pre_fin_cf") if latest_fy else None),
            }
            fp.write_text(json.dumps(rec))
            n_enriched += 1
        print(f"enriched {n_enriched} cache records")

    print(json.dumps(summary, indent=1))
    if args.report_md:
        _write_report(args.report_md, per_sym, all_rows, summary)
    return 0


def _write_report(path: Path, per_sym: dict, rows: list,
                  summary: dict) -> None:
    lines = [
        "# vi-fcf-derive — SET factsheet BS/IS-diff FCF panel",
        "",
        f"Generated {datetime.now(timezone.utc).isoformat()}",
        "",
        "## Method",
        "",
        "Per consecutive pair of annual balance-sheet snapshots "
        "(d0 -> d1, ~1y apart), from the SET factsheet API harvest "
        "(normalized 6xx accounts, thousand THB):",
        "",
        "    fcf_derived = dCash - dDebt - dEquity_parent + NI_parent",
        "",
        "which equals CFO + CFI (pre-financing cash generation) under "
        "the identity dCash = CFO + CFI + CFF with "
        "CFF = dDebt + dEquity - NI - OCI.  The card's literal "
        "'+ dividends' variant is also computed (`fcf_literal`) — "
        "dividends cancel inside the book-equity delta, so the "
        "identity carries +NI instead; validation decides.",
        "",
        "Sources: cash/equity/NI/dividends from SET factsheet api "
        "(601/622/633/stock_divhist); interest-bearing debt is NOT in "
        "the normalized form-6 BS, so dDebt uses the cached Yahoo "
        "annualTotalDebt series (documented proxy).  Validation "
        "targets are the disclosed SET cash-flow accounts "
        "(635 OCF + 636 ICF = pre-financing CF; 638 net cash change).",
        "",
        "## Coverage",
        "",
        f"- symbols scored: {summary['n_symbols']}",
        f"- symbols with >=1 derived FCF year: "
        f"{summary['n_symbols_with_fcf']} "
        f"({summary['coverage']:.0%})",
        f"- derived year rows: {summary['n_rows']}",
        "",
        "## Validation vs disclosed cash-flow statements",
        "",
        "| estimate | target | n | MAPE | median APE | MAPE(|act|>=5B) |",
        "|---|---|---|---|---|---|",
    ]
    for variant in ("fcf_derived", "fcf_literal"):
        for target in ("pre_fin_cf", "yahoo_fcf", "yahoo_ocf_minus_capex"):
            k = f"{variant}_vs_{target}"
            s = summary.get(k) or {}
            lines.append(
                f"| {variant} | {target} | {s.get('n')} | "
                f"{s.get('mape')} | {s.get('median_ape')} | "
                f"{s.get('mape_gt5b')} |")
    lines += [
        "",
        "mape_gt5b = MAPE restricted to |disclosed| >= 5B THB (APE blows "
        "up on near-zero denominators).  FI split (median APE vs "
        "pre_fin_cf): "
        f"fcf_derived fi={summary.get('fcf_derived_vs_pre_fin_cf_fi',{}).get('median_ape')} "
        f"nonfi={summary.get('fcf_derived_vs_pre_fin_cf_nonfi',{}).get('median_ape')}.",
        "",
        "## Per-name latest-year validation",
        "",
        "| symbol | fy_end | fcf_derived | fcf_literal | disclosed "
        "OCF+ICF | Yahoo FCF | err% (vs OCF+ICF) |",
        "|---|---|---|---|---|---|---|",
    ]
    for sym in sorted(per_sym):
        v = per_sym[sym]
        if not v["rows"]:
            continue
        r = v["rows"][-1]
        d = r.get("disclosed") or {}
        est, act = r.get("fcf_derived"), d.get("pre_fin_cf")
        ape = _err(est, act)
        ape_s = f"{ape['ape']*100:.0f}%" if ape else "—"

        def _b(x):
            return "—" if x is None else f"{x/1e9:,.2f}B"

        lines.append(
            f"| {sym} | {r['fy_end']} | {_b(est)} | {_b(r.get('fcf_literal'))}"
            f" | {_b(act)} | {_b(d.get('yahoo_fcf'))} | {ape_s} |")
    lines += [
        "",
        "## Caveats",
        "",
        "- dDebt uses Yahoo annualTotalDebt (includes leases for "
        "concession-heavy names like AOT) — the SET normalized BS has "
        "no interest-bearing-debt line; detailed TFR debt codes exist "
        "only in the Wayback/filing-XLSX lane (~half the universe).",
        "- Dividends attributed by endOperation period; payment-timing "
        "differences are second-order.",
        "- OCI and minority-interest flows are ignored; parent NI "
        "(633) pairs with parent equity (622).",
        "- Names with <2 aligned annual BS points yield no rows "
        "(THCOM has no SET api data at all; BANPU/GULF harvest gaps).",
        "",
    ]
    path.write_text("\n".join(lines))


if __name__ == "__main__":
    sys.exit(main())
