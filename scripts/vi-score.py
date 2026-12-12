#!/usr/bin/env python3
"""vi-score.py — VI-Quant hybrid Phase 0: business scorecard report.

Scores a ~150-name universe (liquid SET .BK + S&P500/N100) on a
0-100 "VI business score" and emits a ranked candidate list + dossier
as Markdown + JSON. Layer 1 of the VI-quant hybrid framework
(card vi-quant-hybrid-stock-framework-phase-0): machine scores
breadth, human does scuttlebutt depth — output is a REVIEW LIST, not
trade signals. No DB writes, no recurring job.

Data path (probed live 2026-12-12):
  * prices/dividends : Yahoo chart API (same host as
    candle-backtest.py) — events=div gives dividend history
  * fundamentals     : Yahoo quoteSummary (crumb+cookie auth) for
    incomeStatementHistory / financialData / defaultKeyStatistics /
    summaryDetail / assetProfile / earningsHistory, plus the
    fundamentals-timeseries endpoint for quarterly+annual BS/CF/IS
    history (point-in-time — this also unblocks the Layer-4 honest
    backtest the card asks for)
  * Alpha Vantage is NOT used: no .BK coverage and the free tier is a
    25 req/day shared quota; fundamentals are premium-gated.

Score weights (spec Layer 1):
  profitability 20 | earnings consistency 15 | balance sheet 20 |
  moat proxies 15 | owner alignment 10 | valuation/MOS 20
Gate: score >= 60 AND price <= ~77% of estimated intrinsic value.

Intrinsic value (V0 heuristic — documented, NOT validated):
  IV = normalized owner earnings per share / 0.08
  i.e. fair price = 8% owner-earnings yield. Owner earnings ≈
  FCF/share with a capex-normalization haircut when FCF is missing.
  The 77% gate then requires a ~10.4% owner-earnings yield.

Usage:
    vi-score.py                       # full universe -> reports/
    vi-score.py --limit 20 --sample   # quick smoke
    vi-score.py --tickers PTT.BK,AAPL --refresh
    vi-score.py --json out.json --md out.md
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, pstdev

CHART_API = "https://query1.finance.yahoo.com/v8/finance/chart/"
QS_API = "https://query2.finance.yahoo.com/v10/finance/quoteSummary/"
TS_API = ("https://query2.finance.yahoo.com/ws/fundamentals-timeseries/"
          "v1/finance/timeseries/")
CRUMB_API = "https://query2.finance.yahoo.com/v1/test/getcrumb"
FC_URL = "https://fc.yahoo.com"
# Plain "Mozilla/5.0" — a full Chrome UA string gets HTTP 429 from
# query2.finance.yahoo.com (verified live 2026-12-12, reproducible).
USER_AGENT = "Mozilla/5.0"
ROOT = Path(__file__).resolve().parents[1]
CACHE_DIR = ROOT / "data" / "vi-score"
REPORT_DIR = ROOT / "reports"
REQ_SLEEP = 0.35

QS_MODULES = ("incomeStatementHistory,financialData,defaultKeyStatistics,"
              "summaryDetail,assetProfile,earningsHistory")

# fundamentals-timeseries type names verified live 2026-12-12.
TS_QUARTERLY = [
    "quarterlyTotalAssets", "quarterlyTotalDebt",
    "quarterlyStockholdersEquity", "quarterlyCashAndCashEquivalents",
    "quarterlyInterestExpense", "quarterlyNetIncome",
    "quarterlyNetIncomeFromContinuingOperations", "quarterlyOperatingIncome",
    "quarterlyGrossProfit", "quarterlyCostOfRevenue",
    "quarterlyFreeCashFlow", "quarterlyOperatingCashFlow",
    "quarterlyCapitalExpenditure",
    "quarterlyDepreciationAmortizationDepletion",
    "quarterlyInventory", "quarterlyAccountsReceivable",
    "quarterlyAccountsPayable", "quarterlyNetPPE", "quarterlyGoodwill",
    "quarterlyMinorityInterest", "quarterlyOperatingExpense",
    "quarterlyTotalExpenses",
]
TS_ANNUAL = [
    "annualTotalAssets", "annualTotalDebt", "annualStockholdersEquity",
    "annualCashAndCashEquivalents", "annualInterestExpense",
    "annualNetIncome", "annualOperatingIncome", "annualGrossProfit",
    "annualCostOfRevenue", "annualFreeCashFlow", "annualOperatingCashFlow",
    "annualDepreciationAmortizationDepletion", "annualOperatingExpense",
    "annualTotalExpenses", "annualCashCashEquivalentsAndShortTermInvestments",
    "annualInventory", "annualAccountsReceivable", "annualAccountsPayable",
    "annualNetPPE", "annualGoodwill", "annualMinorityInterest",
]

# ~60 liquid SET names (.BK) + ~90 S&P500/N100 names.
UNIVERSE = [
    # SET — large/liquid
    "PTT.BK", "AOT.BK", "KBANK.BK", "DELTA.BK", "CPALL.BK", "ADVANC.BK",
    "CPN.BK", "HMPRO.BK", "BBL.BK", "KTB.BK", "PTTGC.BK", "TOA.BK",
    "SCC.BK", "BANPU.BK", "PTTEP.BK", "IRPC.BK", "GPSC.BK", "EGCO.BK",
    "BGRIM.BK", "TRUE.BK", "INTUCH.BK", "AIS.BK", "DTAC.BK",
    "SCB.BK", "TISCO.BK", "TCAP.BK", "KKP.BK", "BAFS.BK", "BTU.BK",
    "AMATA.BK", "WHA.BK", "CRC.BK", "CENTEL.BK", "ITC.BK", "AWC.BK",
    "AP.BK", "MAKRO.BK", "BE.BK", "CENTEL.BK", "QH.BK", "BH.BK",
    "TLI.BK", "SYNTEC.BK", "SPALI.BK", "BDMS.BK", "BJC.BK", "NOBLE.BK",
    "MINT.BK", "PLANB.BK", "IVL.BK", "STA.BK", "RCL.BK", "DELTA.BK",
    "CPN.BK", "GULF.BK", "TOP.BK", "FPT.BK", "COM7.BK", "GLOBAL.BK",
    "ERW.BK", "BAM.BK", "CK.BK", "CE.BK", "HANA.BK", "III.BK", "M.BK",
    # US — S&P500/N100 large caps
    "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "AVGO", "TSLA",
    "BRK-B", "LLY", "JPM", "V", "XOM", "UNH", "MA", "PG", "HD", "JNJ",
    "COST", "ABBV", "CRM", "NFLX", "AMD", "CVX", "KO", "PEP", "MRK",
    "WMT", "TMO", "BAC", "CSCO", "ACN", "LIN", "QCOM", "INTU", "DHR",
    "NEE", "TXN", "PM", "UNP", "LOW", "AMGN", "IBM", "RTX", "HON", "GS",
    "CAT", "DE", "BLK", "SPGI", "AXP", "NOW", "ISRG", "VRTX", "ADBE",
    "INTC", "PLTR", "MU", "LRCX", "KLAC", "AMAT", "PANW", "CRWD",
    "SHOP", "UBER", "ABNB", "COIN", "XYZ", "PYPL", "ADP", "BKNG", "ORLY",
    "MCD", "SBUX", "NKE", "DIS", "CMCSA", "T", "VZ", "PFE", "GILD",
    "MDT", "ABT", "SYK", "TMO", "REGN", "VRTX",
]

SAMPLE_UNIVERSE = [
    "PTT.BK", "AOT.BK", "DELTA.BK", "CPALL.BK", "KBANK.BK", "HMPRO.BK",
    "AAPL", "MSFT", "JNJ", "KO", "XOM", "JPM", "WMT", "PG", "UNH",
]

# ---------------------------------------------------------------- http --

class _Http:
    """Yahoo session via curl subprocess.

    urllib gets 429'd by query2.finance.yahoo.com even with a valid
    A3 cookie + crumb (HTTP/1.1 fingerprint); curl (HTTP/2) passes.
    Cookie jar is a Netscape file under the cache dir.
    """

    def __init__(self, jar_path: Path) -> None:
        self.jar_path = jar_path
        self.crumb_path = jar_path.with_name("yahoo-crumb.txt")
        self.crumb: str | None = None

    def _curl(self, url: str, retries: int = 4) -> bytes:
        last = None
        for attempt in range(retries):
            try:
                p = subprocess.run(
                    # NOTE: no --fail — it suppresses cookie-jar writes on
                    # the fc.yahoo.com 404 that hands out the A3 cookie.
                    # Error bodies are rejected by callers instead.
                    ["curl", "-sS", "--max-time", "40",
                     "-A", USER_AGENT,
                     "-b", str(self.jar_path), "-c", str(self.jar_path),
                     url],
                    capture_output=True, timeout=50)
                if p.returncode == 0 and p.stdout:
                    return p.stdout
                last = RuntimeError(
                    f"curl rc={p.returncode} {p.stderr[:200]!r}")
            except Exception as e:  # noqa: BLE001
                last = e
            time.sleep(2.0 * (attempt + 1) ** 2)
        raise RuntimeError(f"curl {url}: {last}")

    def warm(self, force: bool = False) -> None:
        # reuse a persisted crumb (<12h) — getcrumb is the most
        # rate-limited endpoint and crumbs survive across runs.
        if not force and self.crumb_path.exists():
            try:
                saved = self.crumb_path.read_text().strip()
                ts = float(self.crumb_path.with_suffix(".ts")
                           .read_text().strip())
                if saved and " " not in saved and time.time() - ts < 43200:
                    self.crumb = saved
                    return
            except (OSError, ValueError):
                pass
        # fc.yahoo.com 404s but still Set-Cookies A3 — needed for crumb.
        try:
            self._curl(FC_URL, retries=1)
        except Exception:  # noqa: BLE001
            pass
        last = None
        for attempt in range(8):
            try:
                crumb = self._curl(CRUMB_API, retries=1).decode().strip()
                # reject error bodies that slip through as text
                if crumb and " " not in crumb and len(crumb) < 64:
                    self.crumb = crumb
                    self.crumb_path.write_text(crumb)
                    self.crumb_path.with_suffix(".ts").write_text(
                        str(time.time()))
                    return
                last = RuntimeError(f"bad crumb: {crumb!r}")
            except Exception as e:  # noqa: BLE001
                last = e
            time.sleep(8 * (attempt + 1))
        raise RuntimeError(f"getcrumb failed: {last}")

    def get_json(self, url: str, retries: int = 4):
        last = None
        for attempt in range(retries):
            try:
                body = self._curl(url, retries=1)
                d = json.loads(body)
                # Yahoo returns HTTP 200 with an error envelope on 429/401
                err = ((d.get("finance") or {}).get("error")
                       or (d.get("timeseries") or {}).get("error")
                       or (d.get("chart") or {}).get("error"))
                if err:
                    raise RuntimeError(f"yahoo error: {err}")
                return d
            except Exception as e:  # noqa: BLE001 — retry then surface
                last = e
                time.sleep(2.0 * (attempt + 1) ** 2)
        raise RuntimeError(f"GET {url}: {last}")

    def quote_summary(self, sym: str) -> dict | None:
        url = (QS_API + urllib.parse.quote(sym, safe="") + "?modules="
               + QS_MODULES + "&crumb=" + urllib.parse.quote(
                   self.crumb or ""))
        for attempt in range(2):
            try:
                res = self.get_json(url)["quoteSummary"]["result"]
                return res[0] if res else None
            except Exception as e:  # noqa: BLE001
                msg = str(e).lower()
                if attempt == 0 and ("crumb" in msg
                                     or "unauthorized" in msg):
                    try:
                        self.warm(force=True)
                        url = (QS_API + urllib.parse.quote(sym, safe="")
                               + "?modules=" + QS_MODULES + "&crumb="
                               + urllib.parse.quote(self.crumb or ""))
                        continue
                    except Exception:  # noqa: BLE001
                        pass
                print(f"warn: {sym} quoteSummary: {e}", file=sys.stderr)
                return None
        return None

    def timeseries(self, sym: str) -> dict[str, dict[str, float]]:
        """type -> {asOfDate: value}. Two batched requests."""
        out: dict[str, dict[str, float]] = {}
        for group in (TS_QUARTERLY, TS_ANNUAL):
            types = ",".join(group)
            url = (TS_API + urllib.parse.quote(sym, safe="")
                   + "?type=" + types
                   + "&merge=false&period1=1450000000&period2=1800000000")
            try:
                res = self.get_json(url)["timeseries"]["result"]
            except Exception as e:  # noqa: BLE001
                print(f"warn: {sym} timeseries: {e}", file=sys.stderr)
                continue
            for r in res:
                t = r["meta"]["type"][0]
                key = t
                series = {}
                for pt in r.get(key) or []:
                    v = (pt.get("reportedValue") or {}).get("raw")
                    d = pt.get("asOfDate")
                    if v is not None and d:
                        series[d] = float(v)
                out[t] = series
            time.sleep(REQ_SLEEP)
        return out

    def dividends(self, sym: str, years: int = 6) -> list[tuple[str, float]]:
        """(ex-date, amount) dividend events from the chart API."""
        url = (CHART_API + urllib.parse.quote(sym, safe="")
               + f"?range={years}y&interval=1mo&events=div")
        try:
            res = self.get_json(url)["chart"]["result"][0]
        except Exception as e:  # noqa: BLE001
            print(f"warn: {sym} dividends: {e}", file=sys.stderr)
            return []
        evs = ((res.get("events") or {}).get("dividends") or {})
        rows = []
        for ev in evs.values():
            d = datetime.fromtimestamp(ev["date"], tz=timezone.utc)
            rows.append((d.strftime("%Y-%m-%d"), float(ev["amount"])))
        rows.sort()
        return rows


def _raw(d: dict, key: str):
    v = (d or {}).get(key)
    if isinstance(v, dict):
        return v.get("raw")
    return v


def _annual_map(ts: dict, prefix: str = "annual") -> dict[str, dict[str, float]]:
    """{fiscalYear: {field: value}} for annual timeseries types."""
    years: dict[str, dict[str, float]] = {}
    for t, series in ts.items():
        if not t.startswith(prefix):
            continue
        field = t[len(prefix):]
        for date, val in series.items():
            y = date[:4]
            years.setdefault(y, {})[field] = val
    return years


def _qmap(ts: dict, prefix: str = "quarterly") -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for t, series in ts.items():
        if t.startswith(prefix):
            out[t[len(prefix):]] = series
    return out


# ------------------------------------------------------------- scoring --

def _annual_fallback(qs: dict) -> dict[str, dict[str, float]]:
    """incomeStatementHistory -> {year: {Revenue, OperatingIncome, ...}}."""
    out: dict[str, dict[str, float]] = {}
    stmts = ((qs.get("incomeStatementHistory") or {})
             .get("incomeStatementHistory") or [])
    for s in stmts:
        y = ((s.get("endDate") or {}).get("fmt") or "")[:4]
        if not y:
            continue
        out[y] = {
            "TotalRevenue": _raw(s, "totalRevenue"),
            "GrossProfit": _raw(s, "grossProfit"),
            "OperatingIncome": _raw(s, "operatingIncome"),
            "NetIncome": _raw(s, "netIncome"),
            "CostOfRevenue": _raw(s, "costOfRevenue"),
            "IncomeTaxExpense": _raw(s, "incomeTaxExpense"),
            "IncomeBeforeTax": _raw(s, "incomeBeforeTax"),
        }
    return {y: {k: v for k, v in m.items() if v is not None}
            for y, m in out.items()}


def _fin_stmt_fallback(qs: dict) -> dict[str, float]:
    fd = qs.get("financialData") or {}
    return {
        "currentPrice": _raw(fd, "currentPrice"),
        "totalDebt": _raw(fd, "totalDebt"),
        "totalCash": _raw(fd, "totalCash"),
        "ebitda": _raw(fd, "ebitda"),
        "freeCashflow": _raw(fd, "freeCashflow"),
        "operatingCashflow": _raw(fd, "operatingCashflow"),
        "returnOnEquity": _raw(fd, "returnOnEquity"),
        "returnOnAssets": _raw(fd, "returnOnAssets"),
        "profitMargins": _raw(fd, "profitMargins"),
        "grossMargins": _raw(fd, "grossMargins"),
        "operatingMargins": _raw(fd, "operatingMargins"),
        "debtToEquity": _raw(fd, "debtToEquity"),
        "currentRatio": _raw(fd, "currentRatio"),
        "quickRatio": _raw(fd, "quickRatio"),
    }


def _dks(qs: dict) -> dict[str, float | int | str | None]:
    d = qs.get("defaultKeyStatistics") or {}
    return {
        "trailingPE": _raw(d, "trailingPE"),
        "forwardPE": _raw(d, "forwardPE"),
        "priceToBook": _raw(d, "priceToBook"),
        "heldPercentInsiders": _raw(d, "heldPercentInsiders"),
        "heldPercentInstitutions": _raw(d, "heldPercentInstitutions"),
        "sharesOutstanding": _raw(d, "sharesOutstanding")
        or _raw(d, "impliedSharesOutstanding"),
        "enterpriseToEbitda": _raw(d, "enterpriseToEbitda"),
        "beta": _raw(d, "beta"),
        "lastDividendValue": _raw(d, "lastDividendValue"),
    }


def _summary(qs: dict) -> dict:
    d = qs.get("summaryDetail") or {}
    return {
        "trailingPE": _raw(d, "trailingPE"),
        "forwardPE": _raw(d, "forwardPE"),
        "priceToBook": _raw(d, "priceToBook"),
        "dividendYield": _raw(d, "dividendYield"),
        "payoutRatio": _raw(d, "payoutRatio"),
        "beta": _raw(d, "beta"),
        "marketCap": _raw(d, "marketCap"),
    }


def _safe_div(a, b):
    return a / b if a is not None and b not in (None, 0) else None


def _clip(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def score_symbol(sym: str, qs: dict | None, ts: dict, divs: list,
                 sector_medians: dict | None = None) -> dict:
    """Return the full scorecard dict for one symbol."""
    gaps: list[str] = []
    if qs is None:
        return {"symbol": sym, "error": "no quoteSummary", "score": None}

    annual = _annual_map(ts, "annual")
    q = _qmap(ts, "quarterly")
    inc_fb = _annual_fallback(qs)
    fd = _fin_stmt_fallback(qs)
    dks = _dks(qs)
    summ = _summary(qs)
    prof = qs.get("assetProfile") or {}
    sector = prof.get("sectorDisp") or prof.get("sectorKey")
    industry = prof.get("industryDisp") or prof.get("industryKey")

    # ---- merged annual fundamentals (prefer timeseries, fallback IS hist)
    years = sorted(set(annual) | set(inc_fb))
    recent_years = years[-5:]
    ni, eq, debt, cash, opinc, ebitda_approx, fcf, rev, da = {}, {}, {}, \
        {}, {}, {}, {}, {}, {}
    for y in years:
        a = annual.get(y, {})
        f = inc_fb.get(y, {})
        ni[y] = a.get("NetIncome", f.get("NetIncome"))
        eq[y] = a.get("StockholdersEquity")
        debt[y] = a.get("TotalDebt")
        cash[y] = a.get("CashAndCashEquivalents")
        opinc[y] = (a.get("OperatingIncome")
                    or f.get("OperatingIncome"))
        rev[y] = f.get("TotalRevenue") or a.get("TotalRevenue")
        da[y] = a.get("DepreciationAmortizationDepletion")
        fcf[y] = a.get("FreeCashFlow")
        iexp = a.get("InterestExpense")
        if (opinc[y] is not None and da[y] is not None):
            ebitda_approx[y] = opinc[y] + abs(da[y])
        else:
            ebitda_approx[y] = None

    price = fd.get("currentPrice")
    # shares for per-share math
    shares = dks.get("sharesOutstanding")
    if not shares and price is None:
        # last resort: marketCap / trailingPE*NI is circular; skip
        pass
    if price is None:
        mcap = summ.get("marketCap")
        if mcap and shares:
            price = mcap / shares

    # ============ 1. profitability quality (w20) =====================
    roe_latest = _safe_div(ni.get(recent_years[-1]) if recent_years else None,
                           eq.get(recent_years[-1]) if recent_years else None)
    # ROIC: NOPAT / (debt + equity - cash); NOPAT ~ opInc*(1-0.25)
    last = recent_years[-1] if recent_years else None
    nopat = (opinc.get(last) or 0) * 0.75 if last else None
    ic = None
    if last and debt.get(last) is not None and eq.get(last) is not None:
        ic = (debt[last] + eq[last]
              - (cash.get(last) or 0))
    roic = _safe_div(nopat, ic) if nopat is not None else None
    # net margin stability over up to 4y
    margins = []
    for y in recent_years[-4:]:
        m = _safe_div(ni.get(y), rev.get(y))
        if m is not None:
            margins.append(m)
    margin_stab = (1.0 - min(1.0, pstdev(margins) / max(abs(mean(margins)),
                                                    1e-6) / 4.0)
                   if len(margins) >= 3 else 0.5)
    prof_pts = 0.0
    if roe_latest is not None:
        prof_pts += 8.0 * _clip(roe_latest / 0.15)          # ROE>15%
    else:
        gaps.append("no ROE (missing NI/equity)")
    if roic is not None:
        prof_pts += 6.0 * _clip(roic / 0.10)                # ROIC>10%
    else:
        gaps.append("no ROIC")
    prof_pts += 6.0 * margin_stab                          # margin stability
    prof_score = round(min(20.0, prof_pts), 1)

    # ============ 2. earnings consistency (w15) ======================
    pos_years = sum(1 for y in recent_years
                    if ni.get(y) is not None and ni[y] > 0)
    total_years = sum(1 for y in recent_years if ni.get(y) is not None)
    consist_score = (round(15.0 * pos_years / max(total_years, 1), 1)
                     if total_years else None)
    if consist_score is None:
        gaps.append("no earnings history")

    # ============ 3. balance sheet (w20) =============================
    bs_pts = 0.0
    # net debt / EBITDA
    net_debt_ebitda = None
    if last:
        nd = ((debt.get(last) or 0) - (cash.get(last) or 0))
        ebitda = ebitda_approx.get(last) or fd.get("ebitda")
        if ebitda and ebitda > 0:
            net_debt_ebitda = nd / ebitda
            bs_pts += 7.0 * _clip(1.0 - max(0.0, net_debt_ebitda - 1.0)
                                  / 2.0)   # <1x full, >3x zero
        else:
            gaps.append("no EBITDA")
    # interest coverage = EBIT / interest expense
    coverage = None
    if last and opinc.get(last) is not None:
        ie = (annual.get(last, {}) or {}).get("InterestExpense")
        if ie is None:
            # interestExpense may not be an annual ts type; try quarterly sum
            qs_ = [v for d_, v in (q.get("InterestExpense") or {}).items()
                   if d_.startswith(last)]
            ie = sum(qs_) if qs_ else None
        if ie and ie > 0:
            coverage = opinc[last] / ie
            bs_pts += 6.0 * _clip(coverage / 5.0)   # >5x full
        elif ie == 0:
            bs_pts += 6.0                          # no interest = covered
        else:
            gaps.append("no interest expense data")
    # FCF positive years
    fcf_years = [y for y in recent_years
                 if fcf.get(y) is not None]
    fcf_pos = sum(1 for y in fcf_years if fcf[y] > 0)
    if fcf_years:
        bs_pts += 7.0 * fcf_pos / len(fcf_years)
    else:
        gaps.append("no FCF history")
    bs_score = round(min(20.0, bs_pts), 1)

    # ============ 4. moat proxies (w15) — cross-sectional =============
    moat_pts = 0.0
    gm = _safe_div((annual.get(last, {}) or {}).get("GrossProfit")
                   or inc_fb.get(last, {}).get("GrossProfit"),
                   rev.get(last)) if last else None
    if gm is not None:
        moat_pts += 5.0 * _clip(gm / 0.40)       # gross margin level
    else:
        gaps.append("no gross margin")
    # margin stability vs sector peers (z-ish rank within fetched set)
    stab_rank = None
    if sector_medians and sector:
        peers = sector_medians.get(sector) or []
        if peers:
            stab_rank = sum(1 for p in peers if p <= margin_stab) \
                / len(peers)
            moat_pts += 5.0 * stab_rank
    else:
        moat_pts += 2.5                            # neutral when no peers
    # asset-light: netPPE / total assets low is good
    if last:
        ta = (annual.get(last, {}) or {}).get("TotalAssets")
        ppe = (q.get("NetPPE") or {})
        # latest quarterly netPPE
        ppe_latest = None
        if ppe:
            dk = sorted(ppe)[-1]
            ppe_latest = ppe[dk]
        if ta and ppe_latest is not None and ta > 0:
            asset_heavy = ppe_latest / ta
            moat_pts += 5.0 * _clip(1.0 - asset_heavy / 0.5)
    else:
        gaps.append("no asset base")
    moat_score = round(min(15.0, moat_pts), 1)

    # ============ 5. owner alignment (w10) ===========================
    own_pts = 0.0
    insider = dks.get("heldPercentInsiders")
    if insider is not None:
        own_pts += 4.0 * _clip(insider / 0.20)     # >20% insider full
    div_years = {d[:4] for d, amt in divs if amt and amt > 0}
    div_consistent = len(div_years) >= 5 or (
        summ.get("dividendYield") and
        (summ.get("dividendYield") or 0) > 0.01)
    if div_consistent:
        own_pts += 3.0
    payout = summ.get("payoutRatio")
    if payout is not None and 0 <= payout <= 0.9:
        own_pts += 3.0                            # sane payout
    et = (qs.get("earningsTrend") or {})
    growth_pos = False
    for t in (et.get("trend") or []):
        g = _raw(t.get("growth"), "raw") if isinstance(t, dict) else None
        if g is not None and g > 0:
            growth_pos = True
    if growth_pos:
        own_pts += 0.0                            # tracked, not scored V0
    own_score = round(min(10.0, own_pts), 1)

    # ============ 6. valuation / MOS (w20) ============================
    # FCF is meaningless for banks/insurers (working capital IS the
    # business) — use net income as the owner-earnings proxy there.
    is_financial = bool(sector) and "financial" in sector.lower()
    if is_financial:
        oe_base = ni.get(last) if last else None
        if oe_base is None:
            gaps.append("no NI for financials IV")
    else:
        oe_base = fcf.get(last) if last else None
        if oe_base is None:
            oe_base = fd.get("freeCashflow")
    oe_ps = _safe_div(oe_base, shares) if oe_base and shares else None
    iv = (oe_ps / 0.08) if oe_ps and oe_ps > 0 else None
    mos_flag = bool(iv and price and price <= 0.77 * iv)
    val_pts = 0.0
    if oe_ps is not None and price:
        fcf_yield = oe_ps / price
        val_pts += 12.0 * _clip(fcf_yield / 0.08)  # 8% FCF yield full
    else:
        gaps.append("no FCF/share")
    # P/E sanity: cheap vs 25x is better
    pe = dks.get("trailingPE") or summ.get("trailingPE")
    if pe and pe > 0:
        val_pts += 8.0 * _clip(1.0 - (pe - 5) / 30.0)
    else:
        gaps.append("no P/E")
    val_score = round(min(20.0, val_pts), 1)

    subs = {
        "profitability": prof_score,
        "earnings_consistency": consist_score,
        "balance_sheet": bs_score,
        "moat_proxies": moat_score,
        "owner_alignment": own_score,
        "valuation_mos": val_score,
    }
    # sub-scores are already on their spec max scale
    # (20/15/20/15/10/20); total / 100 = final 0-100.
    scale = {"profitability": 20, "earnings_consistency": 15,
             "balance_sheet": 20, "moat_proxies": 15,
             "owner_alignment": 10, "valuation_mos": 20}
    total = sum((subs[k] or 0) for k in subs)
    max_total = sum(scale.values())
    score = round(100.0 * total / max_total, 1)

    gate = score >= 60 and mos_flag
    return {
        "symbol": sym, "sector": sector, "industry": industry,
        "score": score, "gate": gate, "mos_flag": mos_flag,
        "price": price, "intrinsic_value": iv,
        "fcf_yield": _safe_div(oe_ps, price) if oe_ps and price else None,
        "trailing_pe": pe, "roe": roe_latest, "roic": roic,
        "net_debt_ebitda": net_debt_ebitda, "interest_coverage": coverage,
        "insider_pct": insider, "dividend_yield": summ.get("dividendYield"),
        "payout_ratio": payout, "div_years": sorted(div_years),
        "subscores": subs, "data_gaps": gaps,
    }


def fetch_all(http: _Http, symbols: list[str], use_cache: bool) -> dict:
    cache = CACHE_DIR
    out = {}
    for i, sym in enumerate(symbols):
        cpath = cache / (urllib.parse.quote(sym, safe="") + ".json")
        if use_cache and cpath.exists():
            try:
                out[sym] = json.loads(cpath.read_text())
                continue
            except json.JSONDecodeError:
                pass
        qs = http.quote_summary(sym)
        ts = http.timeseries(sym)
        divs = http.dividends(sym)
        time.sleep(REQ_SLEEP)
        out[sym] = {"qs": qs, "ts": ts, "divs": divs}
        cache.mkdir(parents=True, exist_ok=True)
        cpath.write_text(json.dumps(out[sym]))
        print(f"[{i + 1}/{len(symbols)}] {sym} fetched", file=sys.stderr)
    return out


def dedupe(seq):
    seen, out = set(), []
    for s in seq:
        if s not in seen:
            seen.add(s)
            out.append(s)
    return out


def render_md(results: list[dict], generated: str) -> str:
    lines = [
        "# VI-Quant Phase 0 — business scorecard",
        "",
        f"Generated: {generated}",
        "",
        "Layer-1 machine score (0-100) over the liquid SET + S&P500/N100 "
        "universe. Output is a **candidate review list** — moat/"
        "scuttlebutt depth is the human layer, not auto-scored.",
        "",
        "Gate: `score >= 60 AND price <= 0.77 * intrinsic value` "
        "(IV = FCF/share / 8% owner-earnings yield — V0 heuristic).",
        "",
        "## Candidates (gate pass)",
        "",
        "| sym | score | price | IV | OE yld | P/E | ROE | ND/EBITDA | "
        "insider | div yld |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    cands = [r for r in results if r.get("gate")]
    if not cands:
        lines.append("| _none_ | | | | | | | | | |")
    for r in cands:
        def f(x, fmt="{:.2f}", na="—"):
            return fmt.format(x) if isinstance(x, (int, float)) else na
        def pct(x):
            return f"{100 * x:.2f}%" if isinstance(x, (int, float)) else "—"
        lines.append(
            f"| {r['symbol']} | {r['score']} | {f(r['price'])} | "
            f"{f(r['intrinsic_value'])} | {pct(r['fcf_yield'])} | "
            f"{f(r['trailing_pe'], '{:.1f}')} | {pct(r['roe'])} | "
            f"{f(r['net_debt_ebitda'], '{:.1f}x')} | "
            f"{pct(r['insider_pct'])} | {pct(r['dividend_yield'])} |")
    lines += ["", "## Top 25 by score (gate or not)", "",
              "| sym | score | gate | sector | sub-scores (prof/earn/bs/"
              "moat/own/val) | gaps |",
              "|---|---|---|---|---|---|"]
    top = sorted((r for r in results if r.get("score") is not None),
                 key=lambda r: -r["score"])[:25]
    for r in top:
        s = r["subscores"]
        subs = "/".join(str(s.get(k)) for k in
                        ("profitability", "earnings_consistency",
                         "balance_sheet", "moat_proxies",
                         "owner_alignment", "valuation_mos"))
        lines.append(
            f"| {r['symbol']} | {r['score']} | "
            f"{'YES' if r['gate'] else 'no'} | {r.get('sector') or '—'} | "
            f"{subs} | {'; '.join(r['data_gaps'][:3]) or '—'} |")
    lines += ["", "## Data-source gaps / caveats", "",
              "- Yahoo `balanceSheetHistory`/`cashflowStatementHistory` "
              "quoteSummary modules return skeleton-only rows (fields "
              "empty) as of 2026-12-12; all history comes from the "
              "`fundamentals-timeseries` endpoint + `incomeStatementHistory`.",
              "- Fundamentals are a **current snapshot** — fine for "
              "screening, NOT for honest backtesting (Layer 4 needs "
              "archived snapshots or a point-in-time source).",
              "- `annualTotalRevenue` is not exposed by timeseries; "
              "revenue comes from `incomeStatementHistory` (4 fiscal "
              "years only).",
              "- EBITDA is approximated as operatingIncome + |D&A|; "
              "`financialData.ebitda` (TTM snapshot) used as fallback.",
              "- Insider %, dividend yield, P/E are Yahoo "
              "`defaultKeyStatistics`/`summaryDetail` snapshots; "
              "auditor churn and real scuttlebutt are out of scope.",
              "- Intrinsic value is a V0 heuristic (owner earnings/"
              "share ÷ 8%; FCF for non-financials, net income for "
              "Financial Services sector); treat MOS flags as triage, "
              "not valuation truth.",
              "- Survivorship bias: universe = currently-listed liquid "
              "names.",
              ""]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tickers", help="comma list (overrides universe)")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--sample", action="store_true",
                    help="use the 16-name sample universe")
    ap.add_argument("--refresh", action="store_true",
                    help="ignore fundamentals cache")
    ap.add_argument("--json", dest="json_out")
    ap.add_argument("--md", dest="md_out")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    if args.tickers:
        universe = dedupe([t.strip().upper() for t in
                           args.tickers.split(",") if t.strip()])
    elif args.sample:
        universe = SAMPLE_UNIVERSE
    else:
        universe = dedupe(UNIVERSE)
    if args.limit:
        universe = universe[:args.limit]

    http = _Http(CACHE_DIR / "yahoo-cookies.txt")
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    http.warm()
    fetched = fetch_all(http, universe, use_cache=not args.refresh)

    results = []
    for sym in universe:
        f = fetched.get(sym) or {}
        r = score_symbol(sym, f.get("qs"), f.get("ts") or {},
                         f.get("divs") or [])
        results.append(r)
        if not args.quiet:
            print(f"scored {sym}: {r.get('score')}", file=sys.stderr)

    results.sort(key=lambda r: -(r.get("score") or -1))
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    md = render_md(results, generated)
    payload = {"generated_at": generated, "universe_size": len(universe),
               "results": results}

    md_path = Path(args.md_out) if args.md_out else (
        REPORT_DIR / f"vi-score-{datetime.now():%Y%m%d}.md")
    js_path = Path(args.json_out) if args.json_out else (
        REPORT_DIR / f"vi-score-{datetime.now():%Y%m%d}.json")
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(md)
    js_path.write_text(json.dumps(payload, indent=2, default=str))
    print(f"wrote {md_path}\nwrote {js_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
