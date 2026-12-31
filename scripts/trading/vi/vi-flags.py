#!/usr/bin/env python3
"""vi-flags.py — VI-Quant Layer 1.5: forensic flag scorecard (machine half).

Card: vi-forensic-flags-auto-red-flag-scorecar-07ea70 (lesson-c6c510b1be5c,
Tony-approved 2026-12-13). ADDITIVE REPORT ONLY — does NOT feed vi-score.py
scoring or vi-paper.py selection. Flag-vs-outcome correlation is evaluated
after >=2 quarterly refreshes; a separate card decides whether flags gate
selection.

Data path (verified 2026-12-13):
  - fundamentals-timeseries endpoint (same as vi-backtest.py): ~5 latest
    ANNUAL points + ~7 latest QUARTERLY points per type. period1/period2
    only FILTER the shallow store — they do not page deeper. Two windows
    (recent + legacy cutoff) recover the full ~5 FYs annual depth.
  - quoteSummary *_history modules are gutted (skeleton rows) — not used.
  - Trend flags therefore run on the ANNUAL series (~4-5 FYs = the spec's
    "available years"/"3-5y"/"2+ periods" basis). Quarterly series (~7q)
    is fetched for freshest BS points + a TTM dividend-coverage
    cross-check, and is exposed in the JSON for the human deep-read.
  - Sign conventions (verified PTT.BK 2026-12-13): capex and
    CommonStockDividendPaid are NEGATIVE; OCF/NI/revenue positive.
    annualOperatingRevenue exists (annualTotalRevenue does NOT).

Flags (spec thresholds verbatim):
  accruals_gap      (NI-OCF)/assets trend; flag if NI rising while OCF
                    flat/declining for 2+ consecutive YoY periods
  fcf_conversion    cumulative OCF/NI over last 3-5 FYs; flag if <0.8
  wc_drift          AR+inventory growth vs revenue growth; flag if WC
                    growing >1.3x revenue for 2+ consecutive periods
  capex_trajectory  |capex|/D&A ratio + direction — INFORMATIONAL only
  div_coverage      FCF / dividends paid (3y sums); flag if <1.0
                    (the BANPU 92%-payout trap, mechanized)
  leverage_trend    net debt direction + interest coverage; flag if net
                    debt rising while coverage <3
  earnings_volatility  NI max/min over window; flag if >3x (or a loss
                    year inside an otherwise profitable window)

Output: docs/reports/vi-flags-<date>.{md,json} — per-name flag list +
severity for the full TH universe (vi-score.py siamchart top-80 turnover,
same as vi-paper.py), plus an overlay on the current vi-paper ledger
positions (flags + price-trend context per holding).

Usage:
    vi-flags.py                     # full run -> reports/vi-flags-<date>.{md,json}
    vi-flags.py --thai 40           # smaller universe
    vi-flags.py --symbols PTT.BK,BBL.BK   # explicit list (testing)
    vi-flags.py --refresh           # ignore caches
    vi-flags.py --max-age 75        # refetch fundamentals older than N days
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = ROOT / "data" / "vi-flags"
TS_DIR = DATA_DIR / "timeseries"
LEDGER_PATH = ROOT / "docs" / "reports" / "vi-paper-ledger.json"
REPORT_DIR = ROOT / "docs" / "reports"
MAX_FY = 5          # annual depth cap per series (~endpoint store size)
WORKERS = 4
Q_LEGACY_AGE_D = 300  # quarterly legacy window ~10mo back (store ~7q)

# ------------------------------------------------------------------ types --
# Annual + quarterly mirrors of every field the flags touch. One request
# per window returns ALL requested types that exist for the symbol.

_FIELDS = [
    # income statement
    "NetIncome", "NetIncomeCommonStockholders", "PretaxIncome",
    "OperatingIncome", "TotalOperatingIncomeAsReported", "GrossProfit",
    "EBIT", "OperatingRevenue", "InterestExpense",
    "InterestExpenseNonOperating", "InterestIncomeNonOperating",
    "DepreciationAndAmortization",
    # cash flow
    "OperatingCashFlow", "FreeCashFlow", "CapitalExpenditure",
    "CommonStockDividendPaid",
    # balance sheet
    "TotalAssets", "StockholdersEquity", "CommonStockEquity",
    "TotalDebt", "LongTermDebt", "CurrentDebt",
    "LongTermDebtAndCapitalLeaseObligation",
    "CurrentDebtAndCapitalLeaseObligation",
    "CashAndCashEquivalents",
    "CashCashEquivalentsAndShortTermInvestments", "NetDebt",
    "AccountsReceivable", "Inventory", "AccountsPayable",
    "NetPPE", "GoodwillAndOtherIntangibleAssets", "TreasuryStock",
    "TotalLiabilitiesNetMinorityInterest", "OrdinarySharesNumber",
]
ANNUAL_TYPES = ["annual" + f for f in _FIELDS]
QUARTERLY_TYPES = ["quarterly" + f for f in _FIELDS]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_vb = None
_vs = None


def _vbmod():
    global _vb
    if _vb is None:
        _vb = _load("vi_backtest", ROOT / "scripts" / "trading" / "vi" / "vi-backtest.py")
    return _vb


def _vscore():
    global _vs
    if _vs is None:
        _vs = _load("vi_score", ROOT / "scripts" / "trading" / "vi" / "vi-score.py")
    return _vs


def _windows(freq: str) -> list[tuple[int, int, str]]:
    """(period1, period2, tag) per frequency — recent + legacy, same
    pattern as vi-backtest.fetch_timeseries."""
    now = int(time.time())
    if freq == "annual":
        return [
            (_vbmod()._ts("2018-01-01"), now, "recent"),
            (_vbmod()._ts("2000-01-01"), _vbmod()._ts("2023-07-01"),
             "legacy"),
        ]
    return [
        (_vbmod()._ts("2023-01-01"), now, "recent"),
        (_vbmod()._ts("2015-01-01"), now - Q_LEGACY_AGE_D * 86400,
         "legacy"),
    ]


# ----------------------------------------------------------------- fetch --

def _cache_path(sym: str) -> Path:
    safe = "".join(c if c.isalnum() or c == "." else "_" for c in sym)
    return TS_DIR / f"{safe}.json"


def fetch_timeseries(sym: str, refresh: bool, max_age_days: int) -> dict:
    """{annual:{type:{date:val}}, quarterly:{...}, fetched_at} — merged
    across recent+legacy windows per frequency, deduped by asOfDate."""
    path = _cache_path(sym)
    if path.exists() and not refresh:
        try:
            rec = json.loads(path.read_text())
            age = (datetime.now(timezone.utc)
                   - datetime.fromisoformat(rec["fetched_at"])).days
            if age <= max_age_days:
                return rec
        except (OSError, json.JSONDecodeError, KeyError, ValueError):
            pass
    vb = _vbmod()
    out = {"symbol": sym, "annual": {}, "quarterly": {},
           "fetched_at": datetime.now(timezone.utc).isoformat()}
    for freq, types in (("annual", ANNUAL_TYPES),
                        ("quarterly", QUARTERLY_TYPES)):
        for p1, p2, tag in _windows(freq):
            url = (vb.TS_API + urllib.parse.quote(sym, safe="")
                   + f"?symbol={urllib.parse.quote(sym, safe='')}"
                   + f"&type={','.join(types)}"
                   + f"&period1={p1}&period2={p2}")
            try:
                d = vb._get_json(url)
            except Exception as e:  # noqa: BLE001
                print(f"warn: {sym} {freq} window {tag}: {e}",
                      file=sys.stderr)
                continue
            for r in (d.get("timeseries") or {}).get("result") or []:
                t = ((r.get("meta") or {}).get("type") or [None])[0]
                if not t:
                    continue
                slot = out[freq].setdefault(t, {})
                for e in r.get(t) or []:
                    aod = e.get("asOfDate")
                    v = vb._raw(e.get("reportedValue"))
                    if aod and v is not None:
                        slot[aod] = v
            time.sleep(vb.REQUEST_SLEEP)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out))
    return out


def fetch_all(symbols: list[str], args) -> dict:
    out = {}
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = {ex.submit(fetch_timeseries, s, args.refresh,
                          args.max_age): s for s in symbols}
        done = 0
        for fut in as_completed(futs):
            sym = futs[fut]
            done += 1
            try:
                out[sym] = fut.result()
            except Exception as e:  # noqa: BLE001
                print(f"[{done}/{len(symbols)}] {sym}: FETCH FAIL {e}",
                      file=sys.stderr)
            if done % 10 == 0:
                print(f"  fetched {done}/{len(symbols)}", flush=True)
    return out


# ------------------------------------------------------------ series utils --

def _ann(rec: dict) -> dict:
    return rec.get("annual") or {}


def _qtr(rec: dict) -> dict:
    return rec.get("quarterly") or {}


def _pick(ts: dict, *names: str) -> dict[str, float]:
    """First non-empty {date:val} among candidate type names."""
    for n in names:
        m = ts.get(n) or {}
        if m:
            return m
    return {}


def _aligned(*maps: dict) -> list[str]:
    """Sorted dates present in ALL maps, capped at MAX_FY."""
    if not maps:
        return []
    common = set(maps[0])
    for m in maps[1:]:
        common &= set(m)
    return sorted(common)[-MAX_FY:]


def _growth(curr: float, prev: float) -> float | None:
    if prev == 0:
        return None
    return curr / prev - 1.0


def _not_up(curr: float, prev: float, tol: float = 0.01) -> bool:
    """'flat or declining' = growth <= tol (1%)."""
    g = _growth(curr, prev)
    return g is None or g <= tol


def _trailing_streak(pairs: list[bool]) -> int:
    """Consecutive True at the END of the pair list."""
    n = 0
    for hit in reversed(pairs):
        if hit:
            n += 1
        else:
            break
    return n


# ------------------------------------------------------------------ flags --

def flag_accruals_gap(rec: dict, ctx: dict | None = None) -> dict:
    ts = _ann(rec)
    ni = _pick(ts, "annualNetIncome", "annualNetIncomeCommonStockholders")
    ocf = _pick(ts, "annualOperatingCashFlow")
    assets = _pick(ts, "annualTotalAssets")
    dates = _aligned(ni, ocf, assets)
    out = {"flag": False, "severity": "none", "basis": "annual",
           "detail": "insufficient aligned NI/OCF/assets years",
           "years": len(dates)}
    if len(dates) < 3:
        return out
    ni_v = [ni[d] for d in dates]
    ocf_v = [ocf[d] for d in dates]
    accr = [(d, (ni[d] - ocf[d]) / assets[d])
            for d in dates if assets[d]]
    pairs = []
    for i in range(1, len(dates)):
        ni_up = ni_v[i] > ni_v[i - 1]
        ocf_flat = _not_up(ocf_v[i], ocf_v[i - 1])
        pairs.append({"period": f"{dates[i-1]}->{dates[i]}",
                      "ni_up": ni_up, "ocf_flat_decl": ocf_flat,
                      "hit": ni_up and ocf_flat})
    streak = _trailing_streak([p["hit"] for p in pairs])
    latest_ratio = accr[-1][1] if accr else None
    first_ratio = accr[0][1] if accr else None
    out.update({
        "accrual_ratio_latest": latest_ratio,
        "accrual_ratio_first": first_ratio,
        "accrual_ratio_delta": (latest_ratio - first_ratio
                                if latest_ratio is not None
                                and first_ratio is not None else None),
        "ni_series": ni_v, "ocf_series": ocf_v,
        "period_checks": pairs, "streak": streak,
    })
    if streak >= 2:
        out["flag"] = True
        out["severity"] = "medium"
        out["detail"] = ("NI rose while OCF flat/declined for 2+ "
                         "consecutive years — earnings quality watch")
    else:
        out["detail"] = ("NI/OCF trends not diverging over last "
                         f"{streak} period(s)")
    return out


def flag_fcf_conversion(rec: dict, ctx: dict | None = None) -> dict:
    ts = _ann(rec)
    ni = _pick(ts, "annualNetIncome", "annualNetIncomeCommonStockholders")
    ocf = _pick(ts, "annualOperatingCashFlow")
    dates = _aligned(ni, ocf)
    out = {"flag": False, "severity": "none", "basis": "annual",
           "detail": "insufficient NI/OCF years", "years": len(dates)}
    if len(dates) < 3:
        return out
    w = dates[-5:]
    cum_ocf = sum(ocf[d] for d in w)
    cum_ni = sum(ni[d] for d in w)
    out["window"] = w
    out["cum_ocf"] = cum_ocf
    out["cum_ni"] = cum_ni
    if cum_ni <= 0:
        out["ratio"] = None
        out["detail"] = "cumulative NI <= 0 — conversion n/a (loss firm)"
        return out
    ratio = cum_ocf / cum_ni
    out["ratio"] = ratio
    if ratio < 0.8:
        out["flag"] = True
        out["severity"] = "high" if ratio < 0.5 else "medium"
        out["detail"] = (f"cumulative OCF/NI = {ratio:.2f} over "
                         f"{len(w)}y (<0.8) — profits not cash-backed")
    else:
        out["detail"] = f"cumulative OCF/NI = {ratio:.2f} over {len(w)}y"
    return out


def _wc_series(ts: dict) -> dict[str, float]:
    """AR + inventory point-in-time per date; a date counts if at least
    one component exists (missing treated as 0)."""
    ar = ts.get("annualAccountsReceivable") or {}
    inv = ts.get("annualInventory") or {}
    out = {}
    for d in set(ar) | set(inv):
        a, i = ar.get(d), inv.get(d)
        if a is not None or i is not None:
            out[d] = (a or 0.0) + (i or 0.0)
    return out


def flag_wc_drift(rec: dict, ctx: dict | None = None) -> dict:
    ts = _ann(rec)
    rev = _pick(ts, "annualOperatingRevenue",
                "annualTotalOperatingIncomeAsReported")
    wc = _wc_series(ts)
    dates = sorted(set(wc) & set(rev))[-MAX_FY:]
    out = {"flag": False, "severity": "none", "basis": "annual",
           "detail": "insufficient WC/revenue years",
           "years": len(dates),
           "wc_components": {"receivables": bool(
               ts.get("annualAccountsReceivable")),
               "inventory": bool(ts.get("annualInventory"))}}
    if len(dates) < 3:
        return out
    pairs = []
    for i in range(1, len(dates)):
        p, c = dates[i - 1], dates[i]
        if wc[p] <= 0 or rev[p] <= 0:
            pairs.append({"period": f"{p}->{c}", "hit": False,
                          "skipped": "nonpositive base"})
            continue
        wg = wc[c] / wc[p] - 1.0
        rg = rev[c] / rev[p] - 1.0
        hit = wg > 0 and wg > 1.3 * rg
        pairs.append({"period": f"{p}->{c}", "wc_growth": wg,
                      "rev_growth": rg, "hit": hit})
    streak = _trailing_streak([p["hit"] for p in pairs])
    out["wc_series"] = [wc[d] for d in dates]
    out["rev_series"] = [rev[d] for d in dates]
    out["period_checks"] = pairs
    out["n_hits"] = sum(1 for p in pairs if p.get("hit"))
    out["streak"] = streak
    if streak >= 2:
        out["flag"] = True
        out["severity"] = "medium"
        out["detail"] = ("receivables+inventory growing >1.3x revenue "
                         "for 2+ consecutive years")
    elif pairs:
        out["detail"] = (f"WC/revenue growth divergence in "
                         f"{out['n_hits']}/{len(pairs)} periods")
    return out


def flag_capex_trajectory(rec: dict, ctx: dict | None = None) -> dict:
    """INFORMATIONAL — never counts as a red flag."""
    ts = _ann(rec)
    cap = _pick(ts, "annualCapitalExpenditure")
    da = _pick(ts, "annualDepreciationAndAmortization")
    dates = _aligned(cap, da)
    out = {"flag": False, "severity": "info", "basis": "annual",
           "detail": "insufficient capex/D&A years", "years": len(dates)}
    if len(dates) < 2:
        return out
    ratios, caps = [], []
    for d in dates:
        c = abs(cap[d])
        caps.append(c)
        ratios.append(c / da[d] if da[d] else None)
    ratios_v = [r for r in ratios if r is not None]
    latest = ratios_v[-1] if ratios_v else None
    first_capex, last_capex = caps[0], caps[-1]
    capex_dir = ("up" if last_capex > first_capex * 1.05
                 else "down" if last_capex < first_capex * 0.95
                 else "flat")
    if latest is None:
        out["detail"] = "no D&A denominator"
        return out
    if latest > 1.2 and capex_dir == "up":
        cls = "expansion"
    elif latest < 0.8 or capex_dir == "down":
        cls = "harvest"
    else:
        cls = "maintenance"
    out.update({
        "capex_da_latest": latest,
        "capex_da_series": ratios,
        "capex_series": caps,
        "capex_direction": capex_dir,
        "classification": cls,
        "detail": (f"capex/D&A={latest:.2f}, capex {capex_dir} "
                   f"-> {cls} (informational)"),
    })
    return out


def _ttm_sum(q: dict, type_name: str, n: int = 4) -> float | None:
    """Sum of last n quarterly points for a flow type (signs kept)."""
    pts = sorted((q.get(type_name) or {}).items())
    if len(pts) < n:
        return None
    return sum(v for _, v in pts[-n:])


def _fcf_annual(ts: dict) -> dict[str, float]:
    fcf = _pick(ts, "annualFreeCashFlow")
    if fcf:
        return fcf
    ocf = _pick(ts, "annualOperatingCashFlow")
    cap = _pick(ts, "annualCapitalExpenditure")
    if ocf and cap:
        return {d: ocf[d] - abs(cap[d]) for d in _aligned(ocf, cap)}
    return {}


def flag_div_coverage(rec: dict, ctx: dict | None = None) -> dict:
    """FCF / dividends paid; flag if <1.0.

    Primary basis: 3y sums of annual FCF over |CommonStockDividendPaid|.
    Fallback/cross-check: TTM (last ~4q) FCF over TTM dividends — from
    quarterlyCommonStockDividendPaid when present, else estimated as
    (chart-API dividend events last 365d per share) x shares outstanding
    (ctx['div_ttm_paid'], needed for banks which lack the CF type).
    """
    ctx = ctx or {}
    ts = _ann(rec)
    q = _qtr(rec)
    fcf = _fcf_annual(ts)
    div = _pick(ts, "annualCommonStockDividendPaid")
    dates = _aligned(fcf, div)
    out = {"flag": False, "severity": "none", "basis": "annual",
           "detail": "insufficient FCF/dividend years", "years": len(dates)}
    coverage = basis = None
    fcf_sum = div_sum = None
    if len(dates) >= 2:
        w = dates[-3:]
        fcf_sum = sum(fcf[d] for d in w)
        div_sum = sum(abs(div[d]) for d in w)
        if div_sum <= 0:
            out["detail"] = "no dividends paid in window — n/a"
        else:
            coverage = fcf_sum / div_sum
            basis = "annual-3y"
            out["window"] = w
            out["fcf_sum"] = fcf_sum
            out["dividends_sum"] = div_sum
    # TTM legs
    q_fcf = _ttm_sum(q, "quarterlyFreeCashFlow")
    q_ocf = _ttm_sum(q, "quarterlyOperatingCashFlow")
    q_cap = _ttm_sum(q, "quarterlyCapitalExpenditure")
    q_fcf_eff = q_fcf
    if q_fcf_eff is None and q_ocf is not None and q_cap is not None:
        q_fcf_eff = q_ocf - abs(q_cap)
    q_div_pts = sorted(
        (q.get("quarterlyCommonStockDividendPaid") or {}).items())
    q_div_ttm = div_basis = None
    if q_div_pts:
        latest = q_div_pts[-1][0]
        cutoff = (datetime.fromisoformat(latest)
                  .replace(tzinfo=timezone.utc)
                  - timedelta(days=400)).strftime("%Y-%m-%d")
        q_div_ttm = sum(abs(v) for d, v in q_div_pts if d >= cutoff)
        div_basis = "quarterly-types"
    elif ctx.get("div_ttm_paid"):
        q_div_ttm = ctx["div_ttm_paid"]
        div_basis = "chart-events-est"
    ttm_cov = (q_fcf_eff / q_div_ttm
               if q_fcf_eff is not None and q_div_ttm else None)
    out["ttm_coverage"] = ttm_cov
    out["ttm_window"] = "last4q" if ttm_cov is not None else None
    out["ttm_div_basis"] = div_basis
    if coverage is None and ttm_cov is not None:
        coverage, basis = ttm_cov, "ttm"
    if coverage is not None:
        out["coverage"] = coverage
        out["coverage_basis"] = basis
        if coverage < 1.0:
            out["flag"] = True
            out["severity"] = ("high" if (fcf_sum is not None
                                          and fcf_sum < 0)
                               or (fcf_sum is None
                                   and q_fcf_eff is not None
                                   and q_fcf_eff < 0) else "medium")
            out["detail"] = (f"FCF/dividends = {coverage:.2f} "
                             f"({basis}) (<1.0) — payout exceeds cash "
                             f"generation (BANPU trap)")
        else:
            out["detail"] = (f"FCF/dividends = {coverage:.2f} "
                             f"({basis})")
    elif len(dates) < 2:
        out["detail"] = ("insufficient FCF/dividend data — neither "
                         "annual nor TTM coverage computable")
    return out


def _net_debt_annual(ts: dict) -> dict[str, float]:
    nd = _pick(ts, "annualNetDebt")
    if nd:
        return nd
    ltd = _pick(ts, "annualLongTermDebtAndCapitalLeaseObligation",
                "annualLongTermDebt")
    cur = _pick(ts, "annualCurrentDebtAndCapitalLeaseObligation",
                "annualCurrentDebt")
    td = _pick(ts, "annualTotalDebt")
    debt = td or {d: (ltd.get(d) or 0.0) + (cur.get(d) or 0.0)
                  for d in set(ltd) | set(cur)
                  if ltd.get(d) is not None or cur.get(d) is not None}
    cash = _pick(ts, "annualCashAndCashEquivalents",
                 "annualCashCashEquivalentsAndShortTermInvestments")
    out = {}
    for d in set(debt) | set(cash):
        if debt.get(d) is not None or cash.get(d) is not None:
            out[d] = (debt.get(d) or 0.0) - (cash.get(d) or 0.0)
    return out


def flag_leverage_trend(rec: dict, ctx: dict | None = None) -> dict:
    ts = _ann(rec)
    q = _qtr(rec)
    nd = _net_debt_annual(ts)
    cov_num = _pick(ts, "annualEBIT", "annualOperatingIncome")
    int_exp = _pick(ts, "annualInterestExpense",
                    "annualInterestExpenseNonOperating")
    dates = _aligned(nd, cov_num, int_exp)
    out = {"flag": False, "severity": "none", "basis": "annual",
           "detail": "insufficient leverage series", "years": len(dates)}
    if len(dates) < 3:
        return out
    nd_v = [nd[d] for d in dates]
    cov = []
    for d in dates:
        ie = abs(int_exp[d])
        cov.append(cov_num[d] / ie if ie > 0 else None)
    cov_v = [c for c in cov if c is not None]
    pairs = [{"period": f"{dates[i-1]}->{dates[i]}",
              "nd_rising": nd_v[i] > nd_v[i - 1],
              "hit": nd_v[i] > nd_v[i - 1]}
             for i in range(1, len(dates))]
    streak = _trailing_streak([p["hit"] for p in pairs])
    latest_cov = cov_v[-1] if cov_v else None
    prev_cov = cov_v[-2] if len(cov_v) >= 2 else None
    cov_dir = ("up" if latest_cov is not None and prev_cov is not None
               and latest_cov > prev_cov else
               "down" if latest_cov is not None and prev_cov is not None
               and latest_cov < prev_cov else "flat")
    out.update({
        "net_debt_series": nd_v,
        "coverage_series": cov,
        "net_debt_latest": nd_v[-1],
        "net_debt_first": nd_v[0],
        "net_debt_direction": ("up" if nd_v[-1] > nd_v[0] else "down"),
        "rising_streak": streak,
        "interest_coverage_latest": latest_cov,
        "coverage_direction": cov_dir,
        "period_checks": pairs,
    })
    q_nd = sorted((q.get("quarterlyNetDebt") or {}).items())
    if q_nd:
        out["net_debt_latest_quarter"] = q_nd[-1][1]
        out["net_debt_latest_quarter_date"] = q_nd[-1][0]
    if streak >= 2 and latest_cov is not None and latest_cov < 3:
        out["flag"] = True
        out["severity"] = "high" if latest_cov < 1.5 else "medium"
        out["detail"] = (f"net debt rising {streak}y while interest "
                         f"coverage {latest_cov:.1f}x (<3)")
    else:
        cov_s = ("n/a" if latest_cov is None else f"{latest_cov:.1f}x")
        out["detail"] = (f"net debt {out['net_debt_direction']}, "
                         f"coverage {cov_s}")
    return out


def flag_earnings_volatility(rec: dict, ctx: dict | None = None) -> dict:
    ts = _ann(rec)
    ni = _pick(ts, "annualNetIncome",
               "annualNetIncomeCommonStockholders")
    vals = [ni[d] for d in sorted(ni)[-MAX_FY:]]
    out = {"flag": False, "severity": "none", "basis": "annual",
           "detail": "insufficient NI years", "years": len(vals)}
    if len(vals) < 3:
        return out
    lo, hi = min(vals), max(vals)
    out["ni_min"], out["ni_max"] = lo, hi
    out["ni_series"] = vals
    pos = [v for v in vals if v > 0]
    nonpos = [v for v in vals if v <= 0]
    if nonpos and pos:
        out["ratio"] = None
        out["flag"] = True
        # >=3 non-positive years of 5 = deeply cyclical/distressed;
        # 1-2 loss years = cyclical warning
        out["severity"] = "high" if len(nonpos) >= 3 else "medium"
        out["detail"] = (f"NI swings through loss years within window "
                         f"({len(nonpos)}/{len(vals)}y non-positive) — "
                         f"cyclical earnings, scorer-v2 input")
        return out
    if lo <= 0:
        out["detail"] = "NI non-positive throughout — ratio n/a"
        return out
    ratio = hi / lo
    out["ratio"] = ratio
    if ratio > 3:
        out["flag"] = True
        out["severity"] = "high" if ratio > 6 else "medium"
        out["detail"] = (f"NI max/min = {ratio:.1f}x over {len(vals)}y "
                         f"(>3x) — cyclical earnings, scorer-v2 input")
    else:
        out["detail"] = f"NI max/min = {ratio:.1f}x over {len(vals)}y"
    return out


FLAG_FNS = {
    "accruals_gap": flag_accruals_gap,
    "fcf_conversion": flag_fcf_conversion,
    "wc_drift": flag_wc_drift,
    "capex_trajectory": flag_capex_trajectory,
    "div_coverage": flag_div_coverage,
    "leverage_trend": flag_leverage_trend,
    "earnings_volatility": flag_earnings_volatility,
}
SEV_ORDER = {"none": 0, "info": 0, "low": 1, "medium": 2, "high": 3}


def score_name(rec: dict, ctx: dict | None = None) -> dict:
    flags = {name: fn(rec, ctx) for name, fn in FLAG_FNS.items()}
    real = [f for f in flags.values()
            if f["flag"] and f["severity"] != "info"]
    worst = max((f["severity"] for f in real),
                key=lambda s: SEV_ORDER.get(s, 0), default="none")
    # has_data: at least one flag saw >=2 aligned periods — separates
    # "clean" from "no fundamentals on this endpoint" (e.g. THCOM.BK)
    has_data = any((f.get("years") or 0) >= 2 for f in flags.values())
    return {
        "symbol": rec.get("symbol"),
        "fetched_at": rec.get("fetched_at"),
        "has_data": has_data,
        "flag_count": len(real),
        "worst_severity": worst,
        "flags": flags,
        "info_signals": [n for n, f in flags.items()
                         if f["severity"] == "info"],
    }


# ------------------------------------------------------------- overlay -----

def _needs_div_estimate(rec: dict) -> bool:
    """True when neither annual nor quarterly CommonStockDividendPaid
    exists — banks typically lack the CF type entirely."""
    a = (_ann(rec).get("annualCommonStockDividendPaid") or {})
    q = (_qtr(rec).get("quarterlyCommonStockDividendPaid") or {})
    return not a and not q


def _shares_latest(rec: dict) -> float | None:
    for freq in ("quarterly", "annual"):
        for t in (f"{freq}OrdinarySharesNumber", f"{freq}ShareIssued"):
            m = (rec.get(freq) or {}).get(t) or {}
            if m:
                return sorted(m.items())[-1][1]
    return None


def dividends_ttm_paid(rec: dict, divs: list) -> float | None:
    """TTM dividends paid estimate = (per-share divs ex-date in last
    365d) x latest shares outstanding. Used only when the timeseries
    CF dividend types are absent (e.g. banks)."""
    if not divs:
        return None
    cutoff = time.time() - 365 * 86400
    ps = sum(a for t, a in divs if t >= cutoff)
    if ps <= 0:
        return None
    sh = _shares_latest(rec)
    return ps * sh if sh else None


def _bars_ctx(symbols: list[str]) -> dict:
    """sym -> {"price": {...}, "divs": [[t,amt],...]} — one bars fetch
    per symbol, reused for the ledger price overlay AND the dividend-
    event fallback for div_coverage. Reuses vi-backtest.fetch_bars."""
    out = {}
    if not symbols:
        return out
    vib = _vbmod()

    def one(sym):
        rec = vib.fetch_bars(sym, False)
        bars = rec.get("bars") or []
        entry = {"divs": rec.get("divs") or []}
        if bars:
            closes = [b[4] for b in bars]
            times = [b[0] for b in bars]
            last = closes[-1]
            sma200 = (sum(closes[-200:]) / min(200, len(closes))
                      if len(closes) >= 50 else None)
            i1y = max(0, len(closes) - 252)
            entry["price"] = {
                "last_close": last,
                "last_date": datetime.fromtimestamp(
                    times[-1], tz=timezone.utc).strftime("%Y-%m-%d"),
                "sma200": sma200,
                "above_sma200": (last > sma200) if sma200 else None,
                "ret_1y": (last / closes[i1y] - 1.0)
                if closes[i1y] else None,
            }
        return sym, entry

    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = {ex.submit(one, s): s for s in symbols}
        done = 0
        for fut in as_completed(futs):
            sym = futs[fut]
            done += 1
            try:
                s, entry = fut.result()
                out[s] = entry
            except Exception as e:  # noqa: BLE001
                print(f"warn: bars {sym}: {e}", file=sys.stderr)
            if done % 10 == 0:
                print(f"  bars {done}/{len(symbols)}", flush=True)
    return out


def ledger_overlay(ledger_path: Path, scored: dict,
                   price_ctx: dict) -> dict:
    try:
        ledger = json.loads(ledger_path.read_text())
    except (OSError, json.JSONDecodeError) as e:
        return {"error": f"ledger unreadable: {e}", "holdings": {}}
    positions = ledger.get("positions") or {}
    nav = ledger.get("nav_post")
    holdings = {}
    for sym, pos in positions.items():
        lots = pos.get("lots") or []
        cost = sum(l.get("thb", 0.0) for l in lots)
        name = scored.get(sym) or {}
        flags = name.get("flags") or {}
        holdings[sym] = {
            "cost_thb": round(cost, 2),
            "weight_in_book": (round(cost / nav, 4) if nav else None),
            "flag_count": name.get("flag_count"),
            "worst_severity": name.get("worst_severity"),
            "active_flags": {k: {"severity": f.get("severity"),
                                 "detail": f.get("detail")}
                             for k, f in flags.items() if f.get("flag")},
            "info_signals": name.get("info_signals"),
            "price": (price_ctx.get(sym) or {}).get("price"),
        }
    return {"ledger_date": ledger.get("nav_date"),
            "nav_post": nav, "n_holdings": len(holdings),
            "holdings": holdings}


# ---------------------------------------------------------------- report --

HUMAN_CHECKLIST = [
    "Notes-section reading: off-balance-sheet items — guarantees, "
    "leases, commitments buried in the notes (not on the main page).",
    "Auditor judgment: auditor changes, late filings, going-concern "
    "warnings, audit opinions.",
    "Industry context: is this flag normal for the sector? A shipping "
    "firm's wild swings are structural; the same swings at a "
    "manufacturer are a warning.",
    "Related-party deals: sales to companies insiders own — common in "
    "Thai groups; fine when understood, dangerous when hidden.",
    "Thai-specific: major shareholders pledging shares (หุ้นจำนำ) — a "
    "real SET warning sign not yet in our data.",
    "Dividend policy shifts: payout raised in a bad year = confidence "
    "or desperation; cut in a good year = hidden stress.",
    "Confirm/deny matrix at refresh: price trend x earnings x cash — "
    "see lesson-c6c510b1be5c for the full table.",
]

CAVEATS = [
    "Timeseries store is shallow: ~4-5 annual FYs + ~7 quarters per "
    "type. Trend flags run on annual series; quarterly used for "
    "freshness + TTM dividend cross-check only.",
    "period1/period2 FILTER the store — they do not page deeper. Two "
    "windows recover the full ~5y annual depth; nothing older exists "
    "on this endpoint.",
    "Flags are heuristics, not verdicts: a flag means 'read the "
    "statements', not 'sell'. Severity is machine-assigned.",
    "Additive only: NOT wired into vi-score.py scoring or vi-paper.py "
    "selection. Flag-vs-outcome correlation evaluated after >=2 "
    "quarterly refreshes; gating decision is a separate card.",
    "Universe = vi-score.py siamchart top-80 turnover (same liquid-SET "
    "set as vi-paper.py) — survivorship-biased as documented there.",
    "Occasional bad ticks exist in the feed (e.g. PTT.BK AR print "
    "2025-12-31) — flags require 2+ consecutive periods, which filters "
    "single-point glitches but not persistent ones.",
    "Banks/insurers lack EBIT/OperatingIncome/CommonStockDividendPaid "
    "series on this endpoint: leverage_trend n/a (interest coverage is "
    "meaningless for a bank anyway); div_coverage falls back to a "
    "TTM estimate = chart dividend-events x shares when the CF type "
    "is absent. Financials' OCF/FCF are structurally distorted "
    "(deposit/premium float) — accruals_gap, fcf_conversion and "
    "div_coverage will fire systematically on insurers/banks; treat "
    "with sector context (human layer).",
]


def _f(x, nd=2):
    return "—" if x is None else f"{x:,.{nd}f}"


def _pct(x):
    return "—" if x is None else f"{x * 100:+.1f}%"


def _sev_badge(s: str) -> str:
    return {"high": "**HIGH**", "medium": "med", "low": "low",
            "info": "info", "none": "—"}.get(s or "none", s or "—")


def write_report(md_path: Path, json_path: Path, payload: dict) -> None:
    names = payload["names"]
    flagged = [n for n in names.values() if n["flag_count"] > 0]
    flagged.sort(key=lambda n: (-SEV_ORDER.get(n["worst_severity"], 0),
                                -n["flag_count"], n["symbol"]))
    counts = payload["flag_counts"]
    n_no_data = sum(1 for n in names.values() if not n.get("has_data"))
    lines = [
        f"# VI forensic flags — {payload['date']}",
        "",
        "Layer 1.5 machine half of the Financial-Statement Deep-Read "
        "(lesson-c6c510b1be5c). **Additive report only** — not wired "
        "into vi-score.py scoring or vi-paper.py selection.",
        "",
        f"- Universe: {payload['n_universe']} TH names "
        f"(siamchart top-{payload.get('thai_n', 80)} turnover)",
        f"- Names scored: {len(names)}; names with >=1 red flag: "
        f"{len(flagged)}; insufficient data: {n_no_data}",
        "- Flag counts: " + ", ".join(
            f"{k}={v}" for k, v in counts.items() if v),
        "",
        "## Flag definitions (machine half)",
        "",
        "| Flag | Metric | Trigger |",
        "|---|---|---|",
        "| accruals_gap | (NI-OCF)/assets trend | NI rising while OCF "
        "flat/declining 2+ consecutive years |",
        "| fcf_conversion | cumulative OCF/NI, last 3-5y | <0.8 |",
        "| wc_drift | AR+inventory growth vs revenue growth | WC "
        "growing >1.3x revenue 2+ consecutive years |",
        "| capex_trajectory | \\|capex\\|/D&A + direction | "
        "informational only (expansion/harvest) |",
        "| div_coverage | FCF / dividends paid, 3y sums | <1.0 "
        "(BANPU trap) |",
        "| leverage_trend | net debt direction + interest coverage | "
        "net debt rising while coverage <3x |",
        "| earnings_volatility | NI max/min over window | >3x, or "
        "loss year in profitable window |",
        "",
        "## Human deep-read checklist (manual layer — run quarterly "
        "on ~10 shortlisted names)",
        "",
    ]
    lines += [f"{i}. {c}" for i, c in enumerate(HUMAN_CHECKLIST, 1)]
    lines += [
        "",
        "## Flagged names",
        "",
        "| Sym | Worst | # | accruals | fcf_conv | wc_drift | div_cov | "
        "leverage | earn_vol | capex(traj) |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for n in flagged:
        fl = n["flags"]

        def cell(name):
            f = fl[name]
            if f["flag"]:
                return _sev_badge(f["severity"])
            if name == "capex_trajectory":
                return f.get("classification", "—")
            return "—"
        lines.append(
            f"| {n['symbol']} | {_sev_badge(n['worst_severity'])} | "
            f"{n['flag_count']} | {cell('accruals_gap')} | "
            f"{cell('fcf_conversion')} | {cell('wc_drift')} | "
            f"{cell('div_coverage')} | {cell('leverage_trend')} | "
            f"{cell('earnings_volatility')} | {cell('capex_trajectory')} |")
    lines += ["", "## Flag detail (flagged names)", ""]
    for n in flagged:
        lines.append(f"### {n['symbol']} — "
                     f"{_sev_badge(n['worst_severity'])} "
                     f"({n['flag_count']} flag(s))")
        lines.append("")
        for k, f in n["flags"].items():
            mark = ("**FLAG**" if f["flag"]
                    else "info" if f["severity"] == "info" else "ok")
            lines.append(f"- `{k}` [{mark}]: {f.get('detail', '')}")
        lines.append("")
    ov = payload.get("ledger_overlay") or {}
    lines += ["## vi-paper ledger overlay", ""]
    if ov.get("error"):
        lines.append(f"Ledger unreadable: {ov['error']}")
    else:
        lines.append(
            f"Ledger {ov.get('ledger_date', '—')}, NAV "
            f"{_f(ov.get('nav_post'))} THB, {ov.get('n_holdings', 0)} "
            "holdings:")
        lines += [
            "",
            "| Sym | Weight | Flags | Worst | Price vs 200d | 1y ret |",
            "|---|---|---|---|---|---|",
        ]
        for sym, h in sorted((ov.get("holdings") or {}).items()):
            p = h.get("price") or {}
            vs = ("above" if p.get("above_sma200") else
                  "below" if p.get("above_sma200") is False else "—")
            af = ", ".join(sorted((h.get("active_flags") or {}).keys()))
            lines.append(
                f"| {sym} | {_pct(h.get('weight_in_book'))} | "
                f"{af or 'clean'} | "
                f"{_sev_badge(h.get('worst_severity'))} | {vs} | "
                f"{_pct(p.get('ret_1y'))} |")
        lines.append("")
        for sym, h in sorted((ov.get("holdings") or {}).items()):
            af = h.get("active_flags") or {}
            if af:
                lines.append(f"- **{sym}**: " + "; ".join(
                    f"{k} ({v['severity']}) — {v['detail']}"
                    for k, v in af.items()))
    no_data = sorted(n["symbol"] for n in names.values()
                     if not n.get("has_data"))
    clean = sorted(n["symbol"] for n in names.values()
                   if n["flag_count"] == 0 and n.get("has_data"))
    lines += [
        "",
        "## Clean names (data present, no red flags)",
        "",
        ", ".join(clean) or "—",
        "",
    ]
    if no_data:
        lines += [
            "## Insufficient data (no usable fundamentals series)",
            "",
            ", ".join(no_data),
            "",
        ]
    lines += ["## Caveats", ""]
    lines += [f"- {c}" for c in CAVEATS]
    lines += [
        "",
        f"Generator: `scripts/trading/vi/vi-flags.py` (stdlib; reuses "
        "vi-backtest.py timeseries fetcher + vi-score.py universe + "
        "vi-backtest.py bar fetcher for the ledger overlay). "
        f"Machine-readable detail: `vi-flags-{payload['date']}.json`.",
        "",
    ]
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text("\n".join(lines))
    json_path.write_text(json.dumps(payload, indent=1, default=str))


# ------------------------------------------------------------------ main --

def main() -> int:
    global WORKERS
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--thai", type=int, default=80,
                    help="siamchart universe size (same as vi-paper)")
    ap.add_argument("--symbols", default="",
                    help="comma-separated explicit symbols (skip universe)")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--refresh", action="store_true",
                    help="ignore timeseries caches")
    ap.add_argument("--max-age", type=int, default=75,
                    help="refetch timeseries cache older than N days")
    ap.add_argument("--workers", type=int, default=WORKERS)
    ap.add_argument("--no-bars", action="store_true",
                    help="skip chart fetches (ledger price overlay + "
                         "dividend-event estimates)")
    ap.add_argument("--out-prefix", default="vi-flags")
    args = ap.parse_args()

    WORKERS = args.workers

    if args.symbols:
        symbols = [s.strip() for s in args.symbols.split(",") if s.strip()]
    else:
        symbols = _vscore().thai_universe(args.thai, args.refresh)
        if args.limit:
            symbols = symbols[: args.limit]
    print(f"TH universe: {len(symbols)} names", flush=True)

    recs = fetch_all(symbols, args)
    print(f"fetched: {len(recs)}/{len(symbols)}", flush=True)

    held = []
    if LEDGER_PATH.exists():
        try:
            held = sorted((json.loads(LEDGER_PATH.read_text())
                           .get("positions") or {}).keys())
        except (OSError, json.JSONDecodeError):
            held = []

    # bars serve two purposes: ledger price overlay + dividend-event
    # fallback for names lacking CF dividend types (e.g. banks)
    needs_div = sorted(s for s, r in recs.items()
                       if _needs_div_estimate(r))
    if needs_div:
        print(f"dividend-event fallback needed: {len(needs_div)} names",
              flush=True)
    bars_syms = [] if args.no_bars else sorted(set(held) | set(needs_div))
    bars_map = _bars_ctx(bars_syms)

    ctxs = {}
    for sym, rec in recs.items():
        ctx = {}
        if sym in needs_div and bars_map.get(sym):
            est = dividends_ttm_paid(rec, bars_map[sym].get("divs"))
            if est:
                ctx["div_ttm_paid"] = est
        ctxs[sym] = ctx

    names = {sym: score_name(recs[sym], ctxs.get(sym))
             for sym in symbols if sym in recs}

    price_ctx = {sym: bars_map[sym] for sym in held if sym in bars_map}
    overlay = ledger_overlay(LEDGER_PATH, names, price_ctx)

    today = datetime.now().strftime("%Y-%m-%d")
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "date": today,
        "card": "vi-forensic-flags-auto-red-flag-scorecar-07ea70",
        "lesson": "lesson-c6c510b1be5c",
        "layer": "1.5 forensic flags (machine half — additive only)",
        "n_universe": len(symbols),
        "thai_n": args.thai,
        "n_scored": len(names),
        "n_flagged": sum(1 for n in names.values()
                         if n["flag_count"] > 0),
        "flag_counts": {k: sum(1 for n in names.values()
                               if n["flags"][k]["flag"])
                        for k in FLAG_FNS},
        "flag_defs": {
            "accruals_gap": "NI rising while OCF flat/declining 2+ "
                            "consecutive FYs; (NI-OCF)/assets trend",
            "fcf_conversion": "cumulative OCF/NI last 3-5y <0.8",
            "wc_drift": "AR+inventory growth >1.3x revenue growth 2+ "
                        "consecutive FYs",
            "capex_trajectory": "|capex|/D&A + direction (info only)",
            "div_coverage": "3y FCF / dividends paid <1.0",
            "leverage_trend": "net debt rising while interest coverage "
                              "<3x",
            "earnings_volatility": "NI max/min >3x or loss year in "
                                   "profitable window",
        },
        "data_notes": [
            "Yahoo fundamentals-timeseries: ~5 latest annual + ~7 "
            "latest quarterly points per type; windows filter, not page.",
            "quoteSummary history modules gutted — unused.",
            "Flags computed on annual series; quarterly for freshness "
            "+ TTM dividend cross-check.",
            "capex & dividends-paid are negative in the feed; "
            "magnitudes used.",
            "div_coverage: annual 3y FCF/dividends primary; TTM "
            "fallback uses quarterly dividend types or a chart-events "
            "x shares estimate for names lacking the CF type (banks).",
        ],
        "names": names,
        "ledger_overlay": overlay,
    }
    stem = f"{args.out_prefix}-{today}"
    write_report(REPORT_DIR / f"{stem}.md",
                 REPORT_DIR / f"{stem}.json", payload)

    print(f"\nscored={len(names)} flagged={payload['n_flagged']} "
          f"counts={payload['flag_counts']}")
    if overlay.get("holdings"):
        print("ledger holdings:")
        for sym, h in sorted(overlay["holdings"].items()):
            print(f"  {sym}: flags={h['flag_count']} "
                  f"worst={h['worst_severity']} "
                  f"active={list((h.get('active_flags') or {}).keys())}")
    print(f"wrote {REPORT_DIR / (stem + '.md')}")
    print(f"wrote {REPORT_DIR / (stem + '.json')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
