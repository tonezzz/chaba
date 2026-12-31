#!/usr/bin/env python3
"""vi-bank-fundamentals.py — TH bank fundamentals for the 'bank' scorer.

Card: vi-bank-scorecard (KNB-3302). Advisory only — read-only data
access; no scorer/gate/selection logic lives here.

Why: vi-score.py v1 scores banks on industrial-company legs
(net-debt/EBITDA, interest coverage, capex/revenue, R&D) that are
mis-specified for banks — moat_proxies lands ~0.33 and balance_sheet on
meaningless proxies for every bank, so the scorer cannot separate
strong from weak banks (BBL.BK gated at 61 with ~2.5x leverage /
~2.8x interest coverage flagged medium-risk in
reports/vi-score-2026-12-19.md).

Sources (all read-only, no network):

  * SET factsheet API harvest — <api>/<T>/{factsheet_fin_bs,
    factsheet_fin_is,factsheet_ratio,factsheet_growth}.json, the same
    doc-store scripts/trading/vi/vi-fcf-derive.py and
    experiments/gold-thb-usd-causality/live/bank_fs_panel.py read.
    Canonical location on the tony-dell exec checkout:
        experiments/gold-thb-usd-causality/data/set50_factsheets/api/
    (gitignored ~1.1G doc-store — NOT in the shared data tier; resolved
    via VI_FACTSHEET_API_DIR env, then repo-relative path, then
    $DATA_DIR). Refreshed weekly by set-factsheet-harvest.
    Bank form (accountFormId=1) statement accounts used:
      BS: 104 net loans, 109 total assets, 110 deposits,
          111 debt securities+borrowings, 123 equity parent
      IS: 125 interest income, 126 interest expense, 127 NII,
          130 net fee income, 137 ECL reversal (+ = net reversal),
          138 PBT, 139 net profit parent
    factsheet_ratio carries ROE/ROA/net-margin/NIM per period;
    factsheet_growth carries loan/deposit/net-profit growth %.

  * Bank MD&A panel — docs/reports/bank-mda-panel-<date>.csv (committed;
    card per-bank-credit-detail-harvest): real NPL ratio + coverage
    ratio + stage ratios + segment loans, currently BBL+KBANK x ~20
    quarters. Newest file by date wins.

Coverage honesty:
  * CET1 is NOT in the factsheet API (Pillar-3 regulatory disclosure).
    capital proxy = equity_parent / total_assets (latest BS).
  * NPL/coverage exist only for banks the MD&A panel covers (BBL,
    KBANK today). Other banks fall back to the credit-cost proxy
    (-ECL reversal / average loans, latest FY) — flagged via
    quality_src so the scorer/report can tell proxy from reported.
  * factsheet api depth is ~3 annual + 2 interim periods per bank —
    enough for latest levels + 1 YoY growth reading, NOT long history.

Usage:
    from vi_bank_fundamentals import bank_metrics, TH_BANK_TICKERS
    m = bank_metrics("BBL.BK")   # -> dict | None (None = not a bank
                                 #    or no data source reachable)
"""
from __future__ import annotations

import csv
import json
import os
import re
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]

# SET sector=BANK, status=Listed — docs data set_pit_sectors.csv
# (gold-thb-usd-causality tier). SCIB.BK (Siam City Bank) is delisted
# and excluded. FIN-sector finance cos (TIDLOR/MTC/SAWAD/KTC...) use
# the finance-company statement form — out of scope for v1.
TH_BANK_TICKERS = frozenset({
    "BAY.BK", "BBL.BK", "KBANK.BK", "KKP.BK", "KTB.BK",
    "SCB.BK", "TCAP.BK", "TISCO.BK", "TTB.BK",
})

# Thai accountName substrings inside factsheet_ratio / factsheet_growth
# `data[]` rows (values arrive in PERCENT units — divided by 100 here).
RATIO_NAMES = {
    "roe": "ผู้ถือหุ้น",          # return on equity %
    "roa": "จากสินทรัพย์",        # return on assets %
    "net_margin": "กำไรสุทธิ",   # net margin %
    "nim": "ดอกเบี้ยสุทธิ",       # net interest margin %
}
GROWTH_NAMES = {
    "loan_growth": "เงินให้สินเชื่อ",
    "deposit_growth": "เงินรับฝาก",
    "np_growth": "กำไรสุทธิ",
}

# bank-form (accountFormId=1) statement account codes — same chart
# vi-fcf-derive.FORM_MAP[1] uses, extended with the IS detail lines.
ACCT = {
    # balance sheet
    "loans": "104", "assets": "109", "deposits": "110",
    "borrowings": "111", "equity": "123",
    # income statement
    "int_income": "125", "int_expense": "126", "nii": "127",
    "fee_net": "130", "ecl_reversal": "137", "pbt": "138",
    "net_profit": "139",
}

ANNUAL_MIN_SPAN, ANNUAL_MAX_SPAN = 350, 380
INTERIM_MAX_SPAN = 300           # <300d span = interim filing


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


def _span_days(f: dict) -> int:
    b, e = _dt(f.get("beginDate")), _dt(f.get("endDate"))
    return (e - b).days if b and e else -1


def _is_annual(f: dict) -> bool:
    return ANNUAL_MIN_SPAN <= _span_days(f) <= ANNUAL_MAX_SPAN


def _end_key(f: dict) -> str:
    return str(f.get("endDate") or "")


def _filings(path: Path) -> list[dict]:
    """Endpoint JSON -> list of filing dicts (list or {data:[...]})."""
    d = _load_json(path)
    if isinstance(d, list):
        return [f for f in d if isinstance(f, dict)]
    if isinstance(d, dict):
        data = d.get("data")
        if isinstance(data, list):
            return [f for f in data if isinstance(f, dict)]
        return [d]
    return []


def _latest(filings: list[dict], annual: bool | None = None) -> dict | None:
    """Latest filing by endDate; annual=True/False filters by span."""
    cands = [f for f in filings
             if annual is None or _is_annual(f) == annual]
    if not cands:
        return None
    # prefer non-restatement on endDate ties, then latest downloadUrl
    return max(cands, key=lambda f: (
        _end_key(f),
        not bool(f.get("isRestatement")),
        str(f.get("downloadUrl") or "")))


def _accounts(f: dict | None) -> dict[str, float]:
    out = {}
    for a in (f or {}).get("accounts") or []:
        if not isinstance(a, dict):
            continue
        code, amt = a.get("accountCode"), a.get("amount")
        if code is None or amt is None:
            continue
        try:
            out[str(code)] = float(amt)
        except (TypeError, ValueError):
            continue
    return out


def _ratio_vals(f: dict | None) -> dict[str, float]:
    """data[] rows -> {canonical: fraction} (percent -> /100)."""
    out = {}
    for a in (f or {}).get("data") or []:
        if not isinstance(a, dict):
            continue
        name, v = a.get("accountName") or "", a.get("value")
        for k, needle in RATIO_NAMES.items():
            if needle in name and k not in out:
                try:
                    out[k] = float(v) / 100.0
                except (TypeError, ValueError):
                    pass
    return out


def _growth_vals(f: dict | None) -> dict[str, float]:
    out = {}
    for a in (f or {}).get("data") or []:
        if not isinstance(a, dict):
            continue
        name, v = a.get("accountName") or "", a.get("value")
        for k, needle in GROWTH_NAMES.items():
            if needle in name and k not in out:
                try:
                    out[k] = float(v) / 100.0
                except (TypeError, ValueError):
                    pass
    return out


def factsheet_api_dir() -> Path | None:
    """Locate the set50_factsheets api/ harvest. Order: explicit env,
    repo-relative exec-checkout path, shared-tier path."""
    env = os.environ.get("VI_FACTSHEET_API_DIR")
    cands = []
    if env:
        cands.append(Path(env).expanduser())
    cands += [
        ROOT / "experiments" / "gold-thb-usd-causality" / "data"
               / "set50_factsheets" / "api",
        Path(os.environ.get("DATA_DIR", "~/CascadeProjects/chaba-data")
             ).expanduser()
        / "gold-thb-usd-causality" / "data" / "set50_factsheets" / "api",
    ]
    for c in cands:
        if c.is_dir():
            return c
    return None


def _mda_panel() -> dict[str, dict]:
    """ticker -> latest MD&A row {asof, npl_ratio, coverage_ratio,
    loans_total} from the newest committed bank-mda-panel CSV."""
    paths = sorted((ROOT / "docs" / "reports").glob(
        "bank-mda-panel-*.csv"))
    if not paths:
        return {}
    out: dict[str, dict] = {}
    try:
        with open(paths[-1], newline="") as fh:
            for r in csv.DictReader(fh):
                t = (r.get("ticker") or "").strip().upper()
                if not t:
                    continue
                cur = out.get(t)
                if cur is None or (r.get("asof") or "") > cur["asof"]:
                    out[t] = r
    except OSError:
        return {}
    return out


def _fnum(x) -> float | None:
    try:
        v = float(x)
        return v if v == v else None          # NaN guard
    except (TypeError, ValueError):
        return None


@lru_cache(maxsize=None)
def bank_metrics(symbol: str) -> dict | None:
    """Bank-pillar metrics for one symbol, or None when the symbol is
    not a SET bank or no data source is reachable.

    symbol: 'BBL.BK' (or bare 'BBL'). Returns a flat metrics dict —
    fractions for ratios (0.028 = 2.8%), percent-loadings for growth
    already converted — plus provenance fields the scorer/report can
    surface (quality_src, period labels, coverage flags).
    """
    sym = symbol.strip().upper()
    bare = sym[:-3] if sym.endswith(".BK") else sym
    if sym not in TH_BANK_TICKERS and bare + ".BK" not in TH_BANK_TICKERS:
        return None
    if sym not in TH_BANK_TICKERS:
        sym = bare + ".BK"
    bare = sym[:-3]

    api = factsheet_api_dir()
    if api is None or not (api / bare).is_dir():
        return None
    tdir = api / bare

    bs_f = _filings(tdir / "factsheet_fin_bs.json")
    is_f = _filings(tdir / "factsheet_fin_is.json")
    rt_f = _filings(tdir / "factsheet_ratio.json")
    gr_f = _filings(tdir / "factsheet_growth.json")
    if not (bs_f or is_f or rt_f or gr_f):
        return None

    out: dict = {"ticker": bare, "symbol": sym,
                 "sources": ["set-factsheet-api"]}

    # ---- profitability: latest ANNUAL ratio period (fallback: latest
    # any period — interim ROE/ROA run ~3/4 of annual, flagged) ----
    rt_ann = _latest(rt_f, annual=True) or _latest(rt_f)
    if rt_ann:
        rv = _ratio_vals(rt_ann)
        out.update(rv)
        out["ratio_period"] = _end_key(rt_ann)[:10]
        out["ratio_interim"] = not _is_annual(rt_ann)

    # ---- growth: latest growth filing (9M YoY vs same period last
    # year — the endpoint's own convention) ----
    gr = _latest(gr_f)
    if gr:
        gv = _growth_vals(gr)
        out.update(gv)
        out["growth_period"] = _end_key(gr)[:10]

    # ---- balance-sheet stocks: latest BS filing any span ----
    bs = _latest(bs_f)
    if bs:
        a = _accounts(bs)
        assets = _fnum(a.get(ACCT["assets"]))
        equity = _fnum(a.get(ACCT["equity"]))
        loans = _fnum(a.get(ACCT["loans"]))
        deposits = _fnum(a.get(ACCT["deposits"]))
        borrow = _fnum(a.get(ACCT["borrowings"]))
        out.update({"total_assets": assets, "equity": equity,
                    "loans": loans, "deposits": deposits,
                    "borrowings": borrow,
                    "bs_period": _end_key(bs)[:10]})
        # CET1 proxy: equity/assets (Pillar-3 CET1 not in the API)
        if equity is not None and assets:
            out["equity_assets"] = equity / assets

    # ---- asset quality: credit-cost proxy = -ECL reversal / avg
    # loans, latest FY with >=2 annual BS points for the average ----
    ann_is = sorted((f for f in is_f if _is_annual(f)),
                    key=_end_key)
    ann_bs = sorted((f for f in bs_f if _is_annual(f)),
                    key=_end_key)
    if ann_is:
        latest_is = ann_is[-1]
        ai = _accounts(latest_is)
        ecl = _fnum(ai.get(ACCT["ecl_reversal"]))
        loans_series = [(_end_key(f), _fnum(_accounts(f).get(
            ACCT["loans"]))) for f in ann_bs]
        loans_series = [(d, v) for d, v in loans_series if v]
        # pair the IS period's loans with the prior annual point
        loans_at = dict(loans_series)
        cur = loans_at.get(_end_key(latest_is))
        prior = [v for d, v in loans_series
                 if d < _end_key(latest_is)]
        avg_loans = None
        if cur is not None and prior:
            avg_loans = (cur + prior[-1]) / 2.0
        elif cur is not None:
            avg_loans = cur
        if ecl is not None and avg_loans:
            # acct 137 is the ECL *reversal* line: positive = net
            # reversal (income) -> credit cost is its negation.
            out["credit_cost"] = -ecl / avg_loans
            out["credit_cost_period"] = _end_key(latest_is)[:10]

    # ---- MD&A panel: reported NPL + coverage where harvested ----
    mda = _mda_panel().get(bare)
    if mda:
        npl = _fnum(mda.get("npl_ratio"))
        cov = _fnum(mda.get("coverage_ratio"))
        if npl is not None:
            out["npl_ratio"] = npl / 100.0
        if cov is not None:
            out["coverage_ratio"] = cov / 100.0
        out["mda_asof"] = (mda.get("asof") or "")[:10]
        out["sources"].append("bank-mda-panel")

    out["has_mda_quality"] = bool(
        out.get("npl_ratio") is not None
        and out.get("coverage_ratio") is not None)
    return out


def bank_ticker(symbol: str) -> str | None:
    """'BBL.BK'/'BBL' -> 'BBL' when the symbol is a tracked bank."""
    sym = symbol.strip().upper()
    bare = sym[:-3] if sym.endswith(".BK") else sym
    if sym in TH_BANK_TICKERS or bare + ".BK" in TH_BANK_TICKERS:
        return bare
    return None
