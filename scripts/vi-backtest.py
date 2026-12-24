#!/usr/bin/env python3
"""vi-backtest.py — VI-Quant Phase 2: point-in-time walk-forward validation
of the Layer-1 business score against forward returns.

Question (card vi-quant-phase-2-walk-forward-backtest-o-d89943): does the
VI score predict forward returns well enough to justify a paper-trading
card? GO/NO-GO verdict in docs/reports/<date>-vi-backtest.md.

Method (point-in-time):
  * Universe: same as scripts/vi-score.py — top-80 SET names by siamchart
    turnover + the ~89-name US large-cap list. Survivorship-biased by
    construction (today's liquid names only) — documented in the report.
  * Score dates: quarter-ends 2022-06-30 .. 2026-09-30.
  * Fundamentals: Yahoo fundamentals-timeseries ANNUAL types only. The
    endpoint serves only the ~4-5 most recent fiscal years per type and
    caps each response — a second "legacy" window (period2=2023-07-01)
    recovers the older FYs. Verified types include annualOperatingRevenue
    and annualOrdinarySharesNumber (PIT revenue + share count — the two
    fields quoteSummary history modules no longer serve).
  * Publication lag: an FY is usable at score date D only if
    asOfDate + 150d <= D (conservative vs TH ~4-month / US 60-90d filing
    deadlines). No look-ahead from unreported periods.
  * Prices/returns: Yahoo chart API daily bars with adjclose (total
    return, dividend+split adjusted) and events=div for PIT dividend
    yield. Chunked + cached like candle-backtest.py.
  * Score: each raw metric is percentile-ranked cross-sectionally within
    (score date x region); component scores are the mean of their metric
    ranks; total = spec weights (profitability 20, consistency 15,
    balance sheet 20, moat 15, owner 10, valuation/MOS 20) renormalised
    over components with data. A name-date needs >=4/6 components.
    This differs from vi-score.py's absolute saturating thresholds —
    ranks make the score regime-free; documented in the report.
  * Forward returns: adjclose return over +3/+6/+12 calendar months
    (first trading day on/after target). Benchmark = equal-weight mean
    of all universe names with valid prices at that date.

Known biases (also in the report): survivorship (universe = today's
liquid names), Yahoo restates history (values are as-currently-reported,
not as-first-reported), suspensions show as stale prices, no transaction
costs, local-currency returns (THB/USD FX ignored), ~5y fundamentals
depth caps cohorts, insider ownership is current-only so the owner
component uses PIT dividend metrics only.

Usage:
    vi-backtest.py                 # full run -> docs/reports/vi-backtest-<date>.{json,md}
    vi-backtest.py --limit 12      # first N universe names (smoke test)
    vi-backtest.py --refresh       # ignore caches
    vi-backtest.py --no-layer2     # skip entry-trigger backtest
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import statistics
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "vi-backtest"
TS_DIR = DATA_DIR / "timeseries"
BAR_DIR = DATA_DIR / "bars"
CHART_API = "https://query1.finance.yahoo.com/v8/finance/chart/"
TS_API = ("https://query2.finance.yahoo.com/ws/fundamentals-timeseries/"
          "v1/finance/timeseries/")
USER_AGENT = "Mozilla/5.0"
REQUEST_SLEEP = 0.3
CHUNK_DAYS = 1826
WORKERS = 6
# Cache freshness window for fetch_timeseries/fetch_bars (OPS-3203):
# caches older than this are refetched on read. 400d covers an annual
# fundamentals cycle plus margin; PIT panel builders are unaffected —
# metrics_at gates on asOfDate+publication-lag, so newer rows are simply
# ineligible at old score_dates. Pass max_age_days=None for the legacy
# forever-cache behavior.
CACHE_MAX_AGE_DAYS = 400

PUBLISH_LAG_DAYS = 150
LAG_DAYS = PUBLISH_LAG_DAYS
SCORE_START = "2022-06-30"
SCORE_END = "2026-09-30"
BAR_START = "2020-01-01"          # div history + 200d SMA warmup for layer-2
HORIZONS_MONTHS = (3, 6, 12)
MIN_COMPONENTS = 4
WEIGHTS = {"profitability": 20, "consistency": 15, "balance_sheet": 20,
           "moat": 15, "owner": 10, "valuation": 20}

# Annual timeseries types needed for PIT metrics. Names verified against
# the endpoint 2026-12-13 (annualOperatingRevenue + annualOrdinaryShares-
# Number are the load-bearing additions vs vi-score.py's TS_TYPES).
TS_TYPES = [
    "annualNetIncome", "annualNetIncomeCommonStockholders",
    "annualOperatingIncome", "annualTotalOperatingIncomeAsReported",
    "annualGrossProfit", "annualEBIT", "annualPretaxIncome",
    "annualDepreciationAndAmortization", "annualInterestExpense",
    "annualInterestExpenseNonOperating", "annualInterestIncomeNonOperating",
    "annualStockholdersEquity", "annualCommonStockEquity",
    "annualTotalAssets", "annualTotalDebt", "annualLongTermDebt",
    "annualCurrentDebt", "annualLongTermDebtAndCapitalLeaseObligation",
    "annualCurrentDebtAndCapitalLeaseObligation",
    "annualCashAndCashEquivalents",
    "annualCashCashEquivalentsAndShortTermInvestments",
    "annualFreeCashFlow", "annualOperatingCashFlow",
    "annualCapitalExpenditure", "annualResearchAndDevelopment",
    "annualSellingGeneralAndAdministrative", "annualOperatingRevenue",
    "annualOrdinarySharesNumber", "annualShareIssued", "annualNetDebt",
    "annualGoodwillAndOtherIntangibleAssets", "annualNetPPE",
    "annualTreasuryStock", "annualTotalLiabilitiesNetMinorityInterest",
]

# Canonical Phase-0 gated names for the Layer-2 secondary backtest
# (docs/reports/2026-12-12-vi-score-phase0.md — the authoritative run).
GATED_NAMES = ["BBL.BK", "TOP.BK", "RCL.BK", "SPALI.BK", "SIRI.BK",
               "AEONTS.BK"]


# ---------------------------------------------------------------- helpers --

def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _raw(node) -> float | None:
    if not isinstance(node, dict):
        return None
    v = node.get("raw")
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _iso(s: str) -> datetime:
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


def _ts(s: str) -> int:
    return int(_iso(s).timestamp())


def _d(ts: int) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


def quarter_ends(start: str, end: str) -> list[str]:
    """All quarter-end dates (Mar/Jun/Sep/Dec 31) in [start, end]."""
    out = []
    y, m = int(start[:4]), int(start[5:7])
    ey, em = int(end[:4]), int(end[5:7])
    for yy in range(y - 1, ey + 2):
        for mm, dd in ((3, 31), (6, 30), (9, 30), (12, 31)):
            s = f"{yy:04d}-{mm:02d}-{dd:02d}"
            if start <= s <= end:
                out.append(s)
    return sorted(set(out))


def add_months(dstr: str, months: int) -> str:
    y, m, d = int(dstr[:4]), int(dstr[5:7]), int(dstr[8:10])
    m2 = m - 1 + months
    y += m2 // 12
    m = m2 % 12 + 1
    dim = [31, 29 if y % 4 == 0 and (y % 100 != 0 or y % 400 == 0) else 28,
           31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return f"{y:04d}-{m:02d}-{min(d, dim):02d}"


# ------------------------------------------------------------- fetchers --

def _get_json(url: str, tries: int = 4) -> dict:
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": USER_AGENT, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 429:
                time.sleep(4 * (attempt + 1))
                continue
            if e.code in (400, 404):
                return {}
            time.sleep(1.5 * (attempt + 1))
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"GET failed {url[:100]}: {last}")


def _ts_cache(sym: str) -> Path:
    safe = "".join(c if c.isalnum() or c == "." else "_" for c in sym)
    return TS_DIR / f"{safe}.json"


def _cache_age_days(path: Path) -> float | None:
    try:
        return (time.time() - path.stat().st_mtime) / 86400.0
    except OSError:
        return None


def _cache_hit(path: Path, max_age_days: int | None,
               sym: str, kind: str):
    """Return parsed cache if fresh enough, else None. Age is file
    mtime (write time = fetch time); None max_age = legacy forever-
    cache. Stale hits are logged so silent staleness is visible
    (OPS-3203 — same failure class as OPS-3154's vi-score freeze)."""
    if max_age_days is None:
        return True
    age = _cache_age_days(path)
    if age is not None and age <= max_age_days:
        return True
    print(f"cache stale: {sym} {kind} age="
          f"{age if age is not None else 'unreadable'}d "
          f"> {max_age_days}d — refetching", file=sys.stderr)
    return False


def fetch_timeseries(sym: str, refresh: bool,
                     max_age_days: int | None = CACHE_MAX_AGE_DAYS
                     ) -> dict[str, dict[str, float]]:
    """{type: {asOfDate: value}} for annual types, merged across a recent
    window and a legacy window (the endpoint caps ~4-5 latest points per
    response, so older FYs need an earlier period2)."""
    path = _ts_cache(sym)
    if path.exists() and not refresh \
            and _cache_hit(path, max_age_days, sym, "timeseries"):
        try:
            return json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            pass
    now = int(time.time())
    windows = [
        (_ts("2021-01-01"), now),          # recent FYs
        (_ts("2000-01-01"), _ts("2023-07-01")),  # legacy FYs
    ]
    merged: dict[str, dict[str, float]] = {}
    types = ",".join(TS_TYPES)
    for p1, p2 in windows:
        url = (TS_API + urllib.parse.quote(sym, safe="")
               + f"?symbol={urllib.parse.quote(sym, safe='')}"
               + f"&type={types}&period1={p1}&period2={p2}")
        d = _get_json(url)
        for r in (d.get("timeseries") or {}).get("result") or []:
            t = ((r.get("meta") or {}).get("type") or [None])[0]
            if not t:
                continue
            slot = merged.setdefault(t, {})
            for e in r.get(t) or []:
                aod = e.get("asOfDate")
                v = _raw(e.get("reportedValue"))
                if aod and v is not None:
                    slot[aod] = v
        time.sleep(REQUEST_SLEEP)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(merged))
    return merged


def _bar_cache(sym: str) -> Path:
    safe = "".join(c if c.isalnum() or c == "." else "_" for c in sym)
    return BAR_DIR / f"{safe}.json"


def fetch_bars(sym: str, refresh: bool,
               max_age_days: int | None = CACHE_MAX_AGE_DAYS) -> dict:
    """Daily bars {t,o,h,l,c,v,adj} + dividend events, cached."""
    path = _bar_cache(sym)
    if path.exists() and not refresh \
            and _cache_hit(path, max_age_days, sym, "bars"):
        try:
            return json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            pass
    p1, p2 = _ts(BAR_START), int(time.time())
    bars: dict[int, list] = {}
    divs: dict[int, float] = {}
    p = p1
    while p < p2:
        pe = min(p + CHUNK_DAYS * 86400, p2)
        url = (CHART_API + urllib.parse.quote(sym, safe="")
               + f"?period1={p}&period2={pe}&interval=1d"
               + "&events=div,split")
        try:
            d = _get_json(url)
            res = ((d.get("chart") or {}).get("result") or [None])[0]
            if res:
                ts = res.get("timestamp") or []
                q = ((res.get("indicators") or {}).get("quote") or [{}])[0]
                adj = (((res.get("indicators") or {}).get("adjclose")
                        or [{}])[0]).get("adjclose") or []
                for i, t in enumerate(ts):
                    o = q.get("open", [None] * len(ts))[i]
                    h = q.get("high", [None] * len(ts))[i]
                    l = q.get("low", [None] * len(ts))[i]
                    c = q.get("close", [None] * len(ts))[i]
                    v = q.get("volume", [None] * len(ts))[i]
                    a = adj[i] if i < len(adj) else None
                    if None in (o, h, l, c):
                        continue
                    bars[int(t)] = [int(t), float(o), float(h), float(l),
                                    float(c), float(v or 0),
                                    float(a) if a is not None else float(c)]
                for t, ev in ((res.get("events") or {}).get("dividends")
                              or {}).items():
                    try:
                        divs[int(t)] = float(ev.get("amount") or 0)
                    except (TypeError, ValueError):
                        pass
        except Exception as e:  # noqa: BLE001
            print(f"warn: {sym} chunk [{p},{pe}]: {e}", file=sys.stderr)
        p = pe
        time.sleep(0.4)
    if not bars:
        raise RuntimeError(f"{sym}: no bars")
    out = {"symbol": sym,
           "bars": [bars[t] for t in sorted(bars)],
           "divs": [[t, a] for t, a in sorted(divs.items())]}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out))
    return out


# ------------------------------------------------------------- PIT panel --

def _eligible_dates(ts: dict, score_date: str) -> set[str]:
    """Union of asOfDates usable at score_date (published by then)."""
    lag = timedelta(days=LAG_DAYS)
    sd = _iso(score_date + "T00:00:00") - lag
    ok = set()
    for s in ts.values():
        for d in s:
            if _iso(d + "T00:00:00") <= sd:
                ok.add(d)
    return ok


def _series_at(ts: dict, score_date: str) -> dict[str, dict[str, float]]:
    """{type: {asof: val}} restricted to eligible FYs per type."""
    ok = _eligible_dates(ts, score_date)
    return {t: {d: v for d, v in s.items() if d in ok}
            for t, s in ts.items()}


def _latest(panel: dict[str, dict[str, float]], t: str) -> float | None:
    s = panel.get(t) or {}
    if not s:
        return None
    return s[max(s)]


def _hist(panel: dict[str, dict[str, float]], t: str,
          n: int = 3) -> list[float]:
    s = panel.get(t) or {}
    return [s[d] for d in sorted(s)[-n:]]


def _avg(panel: dict[str, dict[str, float]], t: str, n: int = 3
         ) -> float | None:
    vals = [v for v in _hist(panel, t, n) if v is not None]
    return sum(vals) / len(vals) if vals else None


def _frac_pos(panel: dict[str, dict[str, float]], t: str) -> float | None:
    s = panel.get(t) or {}
    if len(s) < 2:
        return None
    return sum(1 for v in s.values() if v > 0) / len(s)


def _cv(panel: dict[str, dict[str, float]], num: str, den: str,
        min_n: int = 3) -> float | None:
    """CV of num/den ratio across eligible FYs having both."""
    ns, ds = panel.get(num) or {}, panel.get(den) or {}
    ratios = [ns[d] / ds[d] for d in sorted(ns)
              if d in ds and ds[d]]
    if len(ratios) < min_n:
        return None
    m = statistics.mean(ratios)
    if m == 0:
        return None
    return statistics.pstdev(ratios) / abs(m)


def _div_metrics(bars_rec: dict, score_date: str, close: float | None
                 ) -> tuple[float | None, float | None]:
    """(div yield TTM, fraction of last-5.5y with dividends) PIT from
    dividend events."""
    divs = {int(t): a for t, a in (bars_rec.get("divs") or [])}
    sd_ts = _ts(score_date)
    lo = sd_ts - 370 * 86400
    ttm = sum(a for t, a in divs.items() if lo < t <= sd_ts)
    dy = (ttm / close) if (close and ttm > 0) else (0.0 if close else None)
    lo5 = sd_ts - 2000 * 86400
    yrs_with = len({datetime.fromtimestamp(t, tz=timezone.utc).year
                    for t, a in divs.items()
                    if lo5 < t <= sd_ts and a > 0})
    span = 2000 / 365.25
    frac = min(yrs_with / span, 1.0)
    # if the window predates listing, frac is understated — acceptable
    return dy, frac


def _ni_series(panel: dict) -> dict[str, float]:
    """Preferred NI series: common-stockholders NI, else NI."""
    return (panel.get("annualNetIncomeCommonStockholders")
            or panel.get("annualNetIncome") or {})


def _ni_swing_mid(panel: dict) -> tuple[float | None, float | None]:
    """(swing, positive-year median NI): swing = max/min over positive-NI
    FYs, needs >=3 positive years — same definition as vi-score.py v2."""
    vals = [v for v in _ni_series(panel).values() if v is not None]
    pos = [v for v in vals if v > 0]
    if len(pos) < 3:
        return None, None
    return max(pos) / min(pos), statistics.median(pos)


def metrics_at(ts_raw: dict, bars_rec: dict, score_date: str,
               scorer: str = "v1") -> dict:
    """Raw PIT metrics for one (symbol, score_date)."""
    panel = _series_at(ts_raw, score_date)
    if not panel:
        return {}

    # price at score date: first bar on/after the date
    bars = bars_rec.get("bars") or []
    sd_ts = _ts(score_date)
    close = None
    for b in bars:
        if b[0] >= sd_ts:
            close = b[4]
            break
    if close is None:
        return {}

    ni = _latest(panel, "annualNetIncomeCommonStockholders") \
        or _latest(panel, "annualNetIncome")
    ni_any = _latest(panel, "annualNetIncome")
    eq = _latest(panel, "annualStockholdersEquity") \
        or _latest(panel, "annualCommonStockEquity")
    assets = _latest(panel, "annualTotalAssets")
    debt = _latest(panel, "annualTotalDebt")
    if debt is None:
        ltd = _latest(panel, "annualLongTermDebtAndCapitalLeaseObligation") \
            or _latest(panel, "annualLongTermDebt")
        cd = _latest(panel, "annualCurrentDebtAndCapitalLeaseObligation") \
            or _latest(panel, "annualCurrentDebt")
        if ltd is not None or cd is not None:
            debt = (ltd or 0) + (cd or 0)
    cash = _latest(panel, "annualCashAndCashEquivalents") \
        or _latest(panel, "annualCashCashEquivalentsAndShortTermInvestments")
    ebit = _latest(panel, "annualEBIT")
    da = _latest(panel, "annualDepreciationAndAmortization")
    opinc = _latest(panel, "annualOperatingIncome") \
        or _latest(panel, "annualTotalOperatingIncomeAsReported")
    int_exp = _latest(panel, "annualInterestExpense") \
        or _latest(panel, "annualInterestExpenseNonOperating")
    capex = _latest(panel, "annualCapitalExpenditure")
    rd = _latest(panel, "annualResearchAndDevelopment")
    rev = _latest(panel, "annualOperatingRevenue")
    fcf = _latest(panel, "annualFreeCashFlow")
    shares = _latest(panel, "annualOrdinarySharesNumber") \
        or _latest(panel, "annualShareIssued")
    nppe = _latest(panel, "annualNetPPE")
    goodwill = _latest(panel, "annualGoodwillAndOtherIntangibleAssets")

    m: dict = {"close": close, "n_fy": len(next(iter(panel.values()), {}))}

    # profitability
    if ni is not None and eq:
        m["roe"] = ni / eq
    nopat = opinc * 0.75 if opinc is not None else None
    ic = (eq + (debt or 0) - (cash or 0)) if eq is not None else None
    if nopat is not None and ic and ic > 0:
        m["roic"] = nopat / ic
    if opinc is not None and rev and rev > 0:
        m["op_margin"] = opinc / rev
    gp = _latest(panel, "annualGrossProfit")
    if gp is not None and rev and rev > 0:
        m["gp_margin"] = gp / rev
    if opinc is not None and assets and assets > 0:
        m["op_roa"] = opinc / assets
    m["op_margin_cv"] = _cv(panel, "annualOperatingIncome",
                            "annualOperatingRevenue")
    m["gp_margin_cv"] = _cv(panel, "annualGrossProfit",
                            "annualOperatingRevenue")

    # consistency
    m["ni_frac_pos"] = _frac_pos(panel, "annualNetIncomeCommonStockholders")
    if m["ni_frac_pos"] is None:
        m["ni_frac_pos"] = _frac_pos(panel, "annualNetIncome")
    m["fcf_frac_pos"] = _frac_pos(panel, "annualFreeCashFlow")
    m["ocf_frac_pos"] = _frac_pos(panel, "annualOperatingCashFlow")
    m["ni_swing"], m["ni_mid"] = _ni_swing_mid(panel)

    # balance sheet
    ebitda = (ebit + da) if (ebit is not None and da is not None) else ebit
    nd = ((debt or 0) - (cash or 0)) if (debt is not None or cash is not None) else None
    m["net_debt_assets"] = (nd / assets) if (nd is not None and assets) else None
    if nd is not None and ebitda and ebitda > 0:
        m["nd_ebitda"] = nd / ebitda
    cov_base = opinc if opinc is not None else ebit
    if cov_base is not None and int_exp and int_exp > 0:
        m["int_coverage"] = cov_base / int_exp

    # moat proxies
    if capex is not None and rev and rev > 0:
        m["capex_rev"] = abs(capex) / rev
    if rd is not None and rev and rev > 0:
        m["rd_rev"] = rd / rev
    if goodwill is not None and assets and assets > 0:
        m["intangibles_assets"] = goodwill / assets
    if nppe is not None and assets and assets > 0:
        m["nppe_assets"] = nppe / assets

    # valuation / MOS (PIT price x PIT shares)
    mktcap = close * shares if (shares and shares > 0) else None
    m["mktcap"] = mktcap
    ni_avg3 = _avg(panel, "annualNetIncomeCommonStockholders", 3)
    if ni_avg3 is None:
        ni_avg3 = _avg(panel, "annualNetIncome", 3)
    fcf_avg3 = _avg(panel, "annualFreeCashFlow", 3)
    if mktcap:
        if ni_avg3:
            m["earnings_yield"] = ni_avg3 / mktcap
        if fcf_avg3:
            m["fcf_yield"] = fcf_avg3 / mktcap
        if scorer == "v2" and m.get("ni_swing") and m["ni_swing"] > 2.0 \
                and m.get("ni_mid"):
            # mid-cycle normalisation: cyclical names valued on the
            # positive-year median NI, not the cycle-flattered 3y avg
            m["earnings_yield"] = m["ni_mid"] / mktcap
            m["ey_basis"] = "mid"
        elif scorer == "v2":
            m["ey_basis"] = "avg"
        ni_l = ni if (ni and ni > 0) else ni_any
        if ni_l and ni_l > 0:
            m["pe"] = mktcap / ni_l
        if eq and eq > 0:
            m["pb"] = mktcap / eq

    # owner alignment — PIT dividends only (insider% is current-snapshot,
    # unusable PIT; documented)
    dy, dfrac = _div_metrics(bars_rec, score_date, close)
    m["div_yield_ttm"] = dy
    m["div_consistency"] = dfrac

    return m


# ------------------------------------------------------- score assembly --

# metric -> (component, direction)  direction: +1 higher better, -1 lower
METRIC_MAP = {
    "roe": ("profitability", +1), "roic": ("profitability", +1),
    "op_margin": ("profitability", +1), "gp_margin": ("profitability", +1),
    "op_roa": ("profitability", +1),
    "ni_frac_pos": ("consistency", +1), "fcf_frac_pos": ("consistency", +1),
    "ocf_frac_pos": ("consistency", +1),
    "nd_ebitda": ("balance_sheet", -1), "int_coverage": ("balance_sheet", +1),
    "net_debt_assets": ("balance_sheet", -1),
    "op_margin_cv": ("moat", -1), "gp_margin_cv": ("moat", -1),
    "capex_rev": ("moat", -1), "rd_rev": ("moat", +1),
    "intangibles_assets": ("moat", +1), "nppe_assets": ("moat", -1),
    "div_yield_ttm": ("owner", +1), "div_consistency": ("owner", +1),
    "earnings_yield": ("valuation", +1), "fcf_yield": ("valuation", +1),
    "pe": ("valuation", -1), "pb": ("valuation", -1),
}

# scorer v2 (card ...-b1266f): adds earnings-swing to consistency (low
# swing ranks better — the cyclical penalty); valuation already uses
# mid-cycle earnings_yield for swing>2 names via metrics_at(scorer).
METRIC_MAP_V2 = dict(METRIC_MAP)
METRIC_MAP_V2["ni_swing"] = ("consistency", -1)


def _ranks(vals: list[tuple[str, float, int]]) -> dict[str, float]:
    """Average-tie percentile ranks in (0,1]; vals = (key, value, dir)."""
    n = len(vals)
    if n == 0:
        return {}
    order = sorted(range(n), key=lambda i: vals[i][1])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while (j + 1 < n
               and vals[order[j + 1]][1] == vals[order[i]][1]):
            j += 1
        r = (i + j) / 2.0 + 1.0      # 1..n average rank for ties
        for k in range(i, j + 1):
            ranks[order[k]] = r / n
        i = j + 1
    return {vals[i][0]: ranks[i] for i in range(n)}


def build_panel(per_sym: dict[str, dict], scorer: str = "v1"
                ) -> list[dict]:
    """per_sym: {sym: {region, ts, bars}} -> scored obs rows."""
    metric_map = METRIC_MAP_V2 if scorer == "v2" else METRIC_MAP
    # gather raw metric rows per (date, region)
    rows: list[dict] = []
    for sym, rec in per_sym.items():
        ts, bars_rec, region = rec["ts"], rec["bars"], rec["region"]
        for sd in SCORE_DATES:
            m = metrics_at(ts, bars_rec, sd, scorer=scorer)
            if not m:
                continue
            m.update({"sym": sym, "region": region, "date": sd})
            rows.append(m)

    # group by (date, region) for cross-sectional ranks
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault((r["date"], r["region"]), []).append(r)

    for (sd, region), grp in groups.items():
        metric_rank: dict[str, dict[str, float]] = {}
        for metric, (comp, direction) in metric_map.items():
            vals = [(r["sym"], r[metric], direction)
                    for r in grp
                    if isinstance(r.get(metric), (int, float))
                    and math.isfinite(r[metric])]
            # rank raw values ascending; for direction=-1 invert after
            rk = _ranks([(s, v, d) for s, v, d in vals])
            for s, v, d in vals:
                r_ = rk[s]
                metric_rank.setdefault(s, {})[metric] = (
                    r_ if d > 0 else 1.0 - r_ + 1.0 / len(vals))
        # component scores + total
        for r in grp:
            comps: dict[str, float] = {}
            for comp in WEIGHTS:
                rs = [metric_rank[r["sym"]][m]
                      for m, (c, _) in metric_map.items()
                      if c == comp and m in metric_rank.get(r["sym"], {})]
                if rs:
                    comps[comp] = sum(rs) / len(rs)
            if len(comps) < MIN_COMPONENTS:
                r["score"] = None
                continue
            wsum = sum(WEIGHTS[c] for c in comps)
            r["score"] = 100.0 * sum(
                WEIGHTS[c] * comps[c] for c in comps) / wsum
            r["components"] = comps
            r["n_metrics"] = len(metric_rank.get(r["sym"], {}))
    return [r for r in rows if r.get("score") is not None]


# --------------------------------------------------------- forward rets --

def fwd_returns(bars_rec: dict) -> dict[int, dict[int, float]]:
    """bar_index -> {months: ret} on adjclose, calendar-month targets."""
    bars = bars_rec.get("bars") or []
    if len(bars) < 30:
        return {}
    times = [b[0] for b in bars]
    adj = [b[6] for b in bars]
    out = {}
    n = len(bars)
    import bisect
    for i in range(n):
        row = {}
        d0 = _d(times[i])
        for mo in HORIZONS_MONTHS:
            tgt = _ts(add_months(d0, mo))
            j = bisect.bisect_left(times, tgt)
            if j < n and adj[i] > 0:
                row[mo] = adj[j] / adj[i] - 1.0
        if row:
            out[i] = row
    return out


# ----------------------------------------------------------------- stats --

def _pearson(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    vx = sum((x - mx) ** 2 for x in xs)
    vy = sum((y - my) ** 2 for y in ys)
    if vx <= 0 or vy <= 0:
        return None
    return cov / math.sqrt(vx * vy)


def _spearman(xs: list[float], ys: list[float]) -> float | None:
    def ranks(vals):
        order = sorted(range(len(vals)), key=lambda i: vals[i])
        rk = [0.0] * len(vals)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
                j += 1
            for k in range(i, j + 1):
                rk[order[k]] = (i + j) / 2.0 + 1.0
            i = j + 1
        return rk
    return _pearson(ranks(xs), ranks(ys))


def compute_stats(obs: list[dict]) -> dict:
    """obs rows have: date, sym, region, score, fwd_{3,6,12} (or None),
    bench_{3,6,12}."""
    out = {"n_obs": len(obs), "horizons": {}}
    for mo in HORIZONS_MONTHS:
        key = f"fwd_{mo}"
        rows = [o for o in obs
                if isinstance(o.get(key), (int, float))
                and math.isfinite(o[key])
                and isinstance(o.get("score"), (int, float))]
        if len(rows) < 30:
            out["horizons"][str(mo)] = {"n": len(rows), "note": "too few"}
            continue
        # per-date cross-sectional spearman
        by_date: dict[str, list] = {}
        for o in rows:
            by_date.setdefault(o["date"], []).append(o)
        sp = []
        for d, grp in sorted(by_date.items()):
            if len(grp) >= 8:
                s = _spearman([g["score"] for g in grp],
                              [g[key] for g in grp])
                if s is not None:
                    sp.append((d, s, len(grp)))
        sp_vals = [s for _, s, _ in sp]
        mean_sp = statistics.mean(sp_vals) if sp_vals else None
        sd_sp = statistics.stdev(sp_vals) if len(sp_vals) > 1 else None
        t_sp = (mean_sp / (sd_sp / math.sqrt(len(sp_vals)))
                if mean_sp is not None and sd_sp else None)
        pooled = _spearman([o["score"] for o in rows],
                           [o[key] for o in rows])

        # quintiles per date on score
        quint: dict[int, list[float]] = {q: [] for q in range(5)}
        quint_excess: dict[int, list[float]] = {q: [] for q in range(5)}
        hit = []
        for d, grp in sorted(by_date.items()):
            grp = sorted(grp, key=lambda g: g["score"])
            nq = len(grp)
            bench = statistics.mean(g[key] for g in grp)
            for i, g in enumerate(grp):
                q = min(i * 5 // nq, 4)
                quint[q].append(g[key])
                quint_excess[q].append(g[key] - bench)
            top = grp[nq - max(1, nq // 5):]
            hit.append(sum(1 for g in top if g[key] > bench) / len(top))

        def qstats(vals):
            return {"n": len(vals),
                    "mean": statistics.mean(vals) if vals else None,
                    "median": statistics.median(vals) if vals else None}

        qs = {str(q): qstats(quint[q]) for q in range(5)}
        qex = {str(q): qstats(quint_excess[q]) for q in range(5)}
        spread = ((qs["4"]["mean"] - qs["0"]["mean"])
                  if qs["4"]["mean"] is not None
                  and qs["0"]["mean"] is not None else None)
        bench_all = [o[f"bench_{mo}"] for o in rows
                     if isinstance(o.get(f"bench_{mo}"), (int, float))]
        out["horizons"][str(mo)] = {
            "n": len(rows), "n_dates": len(sp),
            "spearman_mean_perdate": mean_sp,
            "spearman_median_perdate": (statistics.median(sp_vals)
                                        if sp_vals else None),
            "spearman_t": t_sp, "spearman_pooled": pooled,
            "quintile_mean": {k: v["mean"] for k, v in qs.items()},
            "quintile_median": {k: v["median"] for k, v in qs.items()},
            "quintile_excess_mean": {k: v["mean"] for k, v in qex.items()},
            "top_bottom_spread": spread,
            "top_quintile_hit_rate": (statistics.mean(hit) if hit else None),
            "universe_mean": (statistics.mean(bench_all)
                              if bench_all else None),
            "per_date_spearman": sp,
        }
    return out


# ------------------------------------------------------------- layer 2 --

def _indicators(bars: list) -> dict:
    """Per-bar VI+/VI- (14), 200d SMA, ADX(14) — Wilder, from OHLC."""
    n = len(bars)
    out = {"vi_p": [None] * n, "vi_m": [None] * n,
           "sma200": [None] * n, "adx": [None] * n}
    for i in range(n):
        if i >= 199:
            out["sma200"][i] = sum(b[4] for b in bars[i - 199:i + 1]) / 200
    # Vortex + ADX need full TR/DM history; compute incrementally
    trs, pms, mms = [], [], []
    for i in range(1, n):
        b, p = bars[i], bars[i - 1]
        trs.append(max(b[2] - b[3], abs(b[2] - p[4]), abs(b[3] - p[4])))
        up, dn = b[2] - p[2], p[3] - b[3]
        pms.append(up if up > dn and up > 0 else 0.0)
        mms.append(dn if dn > up and dn > 0 else 0.0)
    # Vortex VI (simple 14-sum version, matches vi-score.py approx)
    k = 14
    for i in range(k, n):
        seg = range(i - k + 1, i + 1)
        tr = sum(trs[j - 1] for j in seg)
        if tr > 0:
            vp = sum(abs(bars[j][2] - bars[j - 1][3]) for j in seg)
            vm = sum(abs(bars[j][3] - bars[j - 1][2]) for j in seg)
            out["vi_p"][i] = vp / tr
            out["vi_m"][i] = vm / tr
    # ADX Wilder
    if len(trs) >= 28:
        def wilder(xs):
            s = sum(xs[:14])
            res = [s]
            for x in xs[14:]:
                s = s - s / 14 + x
                res.append(s)
            return res
        trw, pmw, mmw = wilder(trs), wilder(pms), wilder(mms)
        dxs = []
        for a, b_, c_ in zip(trw, pmw, mmw):
            if a == 0:
                dxs.append(0.0)
                continue
            pdi, mdi = 100 * b_ / a, 100 * c_ / a
            s = pdi + mdi
            dxs.append(100 * abs(pdi - mdi) / s if s else 0.0)
        if len(dxs) >= 14:
            adx = sum(dxs[:14]) / 14
            series = [adx]
            for x in dxs[14:]:
                adx = (adx * 13 + x) / 14
                series.append(adx)
            # dxs[j] reflects bar j+14; the seed ADX needs dxs[0..13]
            # so series[k] is known at bar 27+k
            for k2, v in enumerate(series):
                bi = 27 + k2
                if bi < n:
                    out["adx"][bi] = v
    return out


def layer2_backtest(per_sym: dict[str, dict]) -> dict:
    """VI+ cross above VI- + close>200d SMA + ADX 20-25 entries vs B&H."""
    results = {}
    for sym in GATED_NAMES:
        rec = per_sym.get(sym)
        if not rec or not rec.get("bars"):
            results[sym] = {"error": "no data"}
            continue
        bars = rec["bars"]["bars"]
        ind = _indicators(bars)
        trades = []
        i = 1
        while i < len(bars) - 1:
            vp, vm = ind["vi_p"][i], ind["vi_m"][i]
            vp0, vm0 = ind["vi_p"][i - 1], ind["vi_m"][i - 1]
            if None in (vp, vm, vp0, vm0, ind["sma200"][i], ind["adx"][i]):
                i += 1
                continue
            cross_up = vp0 <= vm0 and vp > vm
            if (cross_up and bars[i][4] > ind["sma200"][i]
                    and 20 <= ind["adx"][i] <= 25):
                # exit on opposite cross or 252 bars
                j = i + 1
                exit_i = None
                while j < len(bars):
                    vpj, vmj = ind["vi_p"][j], ind["vi_m"][j]
                    if vpj is not None and vmj is not None and vmj > vpj:
                        exit_i = j
                        break
                    if j - i >= 252:
                        exit_i = j
                        break
                    j += 1
                if exit_i is None:
                    exit_i = len(bars) - 1
                e_adj, x_adj = bars[i][6], bars[exit_i][6]
                if e_adj > 0:
                    trades.append({
                        "entry": _d(bars[i][0]), "exit": _d(bars[exit_i][0]),
                        "ret": x_adj / e_adj - 1.0,
                        "entry_i": i, "exit_i": exit_i,
                    })
                i = exit_i + 1
            else:
                i += 1
        rets = [t["ret"] for t in trades]
        # strategy vs buy-and-hold: compound trade returns over the
        # traded span vs adjclose over the same first-entry..last-exit
        strat = bh = exposure = None
        if trades:
            strat = 1.0
            for t in trades:
                strat *= (1.0 + t["ret"])
            strat -= 1.0
            i0, i1 = trades[0]["entry_i"], trades[-1]["exit_i"]
            a0, a1 = bars[i0][6], bars[i1][6]
            bh = (a1 / a0 - 1.0) if a0 > 0 else None
            in_mkt = sum(t["exit_i"] - t["entry_i"] for t in trades)
            exposure = in_mkt / max(1, i1 - i0)
        results[sym] = {
            "n_trades": len(trades),
            "mean_ret": statistics.mean(rets) if rets else None,
            "median_ret": statistics.median(rets) if rets else None,
            "win_rate": (sum(1 for r in rets if r > 0) / len(rets)
                         if rets else None),
            "strategy_ret": strat, "bh_same_span_ret": bh,
            "exposure": exposure,
            "trades": [{k: t[k] for k in ("entry", "exit", "ret",
                                          "entry_i", "exit_i")}
                       for t in trades[:20]],
        }
    return results


# ------------------------------------------------------------------ main --

SCORE_DATES: list[str] = []


def main() -> int:
    global SCORE_DATES
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--thai", type=int, default=80)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--workers", type=int, default=WORKERS)
    ap.add_argument("--no-layer2", action="store_true")
    ap.add_argument("--lag", type=int, default=PUBLISH_LAG_DAYS,
                    help="publication lag days for FY eligibility")
    ap.add_argument("--out-prefix", default="vi-backtest")
    ap.add_argument("--scorer", choices=("v1", "v2"), default="v1",
                    help="v1 = validated rank score (default); v2 = "
                         "parallel-track sensitivity: +ni_swing in "
                         "consistency, mid-cycle earnings_yield for "
                         "cyclicals (card ...-b1266f)")
    ap.add_argument("--no-us", action="store_true",
                    help="TH universe only (skip the ~89-name US leg)")
    ap.add_argument("--no-th", action="store_true",
                    help="US universe only (skip the siamchart TH leg)")
    ap.add_argument("--us-file", type=Path, default=None,
                    help="JSON file with a US symbol list (replaces "
                         "US_TICKERS); accepts a bare list, "
                         "{symbols|universe:[...]}, or "
                         "{tiers:{<name>:[...]}} with --us-tier")
    ap.add_argument("--us-tier", default=None,
                    help="tier key inside --us-file's tiers dict")
    ap.add_argument("--reports-dir", type=Path, default=None,
                    help="output dir for json/md (default docs/reports)")
    args = ap.parse_args()

    global LAG_DAYS
    LAG_DAYS = args.lag

    viscore = _load("vi_score", ROOT / "scripts" / "vi-score.py")
    thai = ([] if args.no_th
            else viscore.thai_universe(args.thai, args.refresh))
    if args.us_file:
        uj = json.loads(args.us_file.read_text())
        if isinstance(uj, list):
            us = uj
        elif isinstance(uj, dict):
            us = (uj.get("symbols") or uj.get("universe")
                  or (uj.get("tiers") or {}).get(args.us_tier)
                  or next(iter((uj.get("tiers") or {}).values()), []))
        else:
            raise SystemExit(f"--us-file: unsupported shape {args.us_file}")
        print(f"--us-file {args.us_file}: {len(us)} US symbols",
              flush=True)
    else:
        us = [] if args.no_us else list(viscore.US_TICKERS)
    universe = ([(s, "TH") for s in thai]
                + [(s, "US") for s in us])
    if args.limit:
        universe = universe[: args.limit]
    SCORE_DATES = quarter_ends(SCORE_START, SCORE_END)
    print(f"universe={len(universe)} score_dates={len(SCORE_DATES)} "
          f"({SCORE_DATES[0]}..{SCORE_DATES[-1]})", flush=True)

    # ---- fetch phase (parallel) ----
    per_sym: dict[str, dict] = {}

    def work(item):
        sym, region = item
        ts = fetch_timeseries(sym, args.refresh)
        bars_rec = fetch_bars(sym, args.refresh)
        return sym, {"region": region, "ts": ts, "bars": bars_rec}

    done = 0
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(work, u): u for u in universe}
        for fut in as_completed(futs):
            sym, region = futs[fut]
            done += 1
            try:
                s, rec = fut.result()
                per_sym[s] = rec
            except Exception as e:  # noqa: BLE001
                print(f"[{done}/{len(universe)}] {sym}: FETCH FAIL {e}",
                      file=sys.stderr)
            if done % 20 == 0:
                print(f"  fetched {done}/{len(universe)}", flush=True)
    print(f"fetched ok={len(per_sym)}", flush=True)

    # Layer-2 needs the gated names even if they fell outside the
    # turnover universe — fetch any missing ones.
    if not args.no_layer2:
        for s in GATED_NAMES:
            if s in per_sym:
                continue
            try:
                per_sym[s] = {"region": "TH",
                              "ts": fetch_timeseries(s, args.refresh),
                              "bars": fetch_bars(s, args.refresh)}
                print(f"  layer2 extra fetch: {s}", flush=True)
            except Exception as e:  # noqa: BLE001
                print(f"  layer2 fetch fail {s}: {e}", file=sys.stderr)

    # ---- score panel ----
    scored = build_panel(per_sym, scorer=args.scorer)
    print(f"scored obs={len(scored)} "
          f"({len({r['sym'] for r in scored})} syms, "
          f"{len({r['date'] for r in scored})} dates)", flush=True)

    # ---- attach forward returns + benchmark ----
    bench_cache: dict[str, dict[int, float]] = {}
    for sym, rec in per_sym.items():
        bench_cache[sym] = fwd_returns(rec["bars"])

    # universe benchmark per date: mean fwd ret over ALL syms with bars
    # (entry bar = first bar >= score date)
    import bisect
    obs = []
    for r in scored:
        sym, sd = r["sym"], r["date"]
        bars = per_sym[sym]["bars"]["bars"]
        times = [b[0] for b in bars]
        i = bisect.bisect_left(times, _ts(sd))
        if i >= len(bars):
            continue
        row = dict(r)
        row["entry_date"] = _d(times[i])
        fr = bench_cache[sym].get(i) or {}
        for mo in HORIZONS_MONTHS:
            row[f"fwd_{mo}"] = fr.get(mo)
        obs.append(row)

    # benchmark per (date, region, horizon): equal-weight over all
    # universe syms OF THAT REGION with a valid entry+exit (not just
    # scored names). Region keying is required — pooling TH+US into
    # one mean flatters comparisons against the weaker region
    # (BEN-2342: US large caps boomed 2022-26, inflating the shared
    # bench ~42pp vs the TH-only mean).
    for mo in HORIZONS_MONTHS:
        by_date_vals: dict[tuple[str, str], list[float]] = {}
        for sym, rec in per_sym.items():
            bars = rec["bars"]["bars"]
            times = [b[0] for b in bars]
            fr = bench_cache[sym]
            region = rec.get("region")
            for sd in SCORE_DATES:
                i = bisect.bisect_left(times, _ts(sd))
                if i < len(bars) and mo in (fr.get(i) or {}):
                    by_date_vals.setdefault((sd, region),
                                             []).append(fr[i][mo])
        for o in obs:
            vals = by_date_vals.get((o["date"], o.get("region"))) or []
            o[f"bench_{mo}"] = (sum(vals) / len(vals)) if vals else None

    stats = compute_stats(obs)
    # region splits — scores are ranked within region, so pooled stats
    # can hide composition effects
    stats["by_region"] = {}
    for region in ("TH", "US"):
        sub = [o for o in obs if o.get("region") == region]
        if len(sub) >= 60:
            stats["by_region"][region] = compute_stats(sub)

    layer2 = None if args.no_layer2 else layer2_backtest(per_sym)

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "method": {
            "universe": f"{len(thai)} TH (siamchart turnover) + "
                        f"{len(us)} US",
            "score_dates": SCORE_DATES,
            "publish_lag_days": LAG_DAYS,
            "horizons_months": list(HORIZONS_MONTHS),
            "weights": WEIGHTS,
            "scorer": args.scorer,
            "min_components": MIN_COMPONENTS,
            "benchmark": "equal-weight mean fwd return, all universe "
                         "names with prices",
        },
        "n_universe": len(universe), "n_fetched": len(per_sym),
        "n_scored_obs": len(scored), "n_obs": len(obs),
        "stats": stats,
        "layer2": layer2,
        "obs": obs,
    }

    out_json = (args.reports_dir or (ROOT / "docs" / "reports")) \
        / f"{args.out_prefix}-{datetime.now():%Y-%m-%d}.json"
    out_md = out_json.with_suffix(".md")
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, indent=1, default=str))
    write_markdown(out_md, payload)
    print(f"\nwrote {out_json}\nwrote {out_md}")
    return 0


def _pct(x):
    return "—" if x is None else f"{x * 100:+.1f}%"


def _f(x, nd=3):
    return "—" if x is None else f"{x:.{nd}f}"


def write_markdown(path: Path, payload: dict) -> None:
    st = payload["stats"]
    lines = [
        f"# VI-Quant Phase 2 — walk-forward backtest "
        f"({payload['generated_at'][:10]})"
        + (f" — scorer {payload['method'].get('scorer', 'v1')}"
           if payload["method"].get("scorer") != "v1" else ""),
        "",
        f"Universe {payload['n_universe']} names; fetched "
        f"{payload['n_fetched']}; scored obs {payload['n_scored_obs']} "
        f"-> analysed {payload['n_obs']} (score x date x horizon).",
        "",
        "Point-in-time: annual fundamentals usable only after a 150-day "
        "publication lag; percentile ranks within score-date x region; "
        "forward returns on adjclose (total return). See "
        "scripts/vi-backtest.py docstring for full method + biases.",
        "",
        "## Per-horizon results",
        "",
        "| Horizon | n | dates | Spearman(mean/date) | t | pooled "
        "| Q1 | Q2 | Q3 | Q4 | Q5 | Q5-Q1 | hit% | univ mean |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for mo in HORIZONS_MONTHS:
        h = st["horizons"].get(str(mo)) or {}
        if "quintile_mean" not in h:
            lines.append(f"| {mo}m | {h.get('n', 0)} | — | too few | | |"
                         " | | | | | | | | |")
            continue
        qm = h["quintile_mean"]
        lines.append(
            f"| {mo}m | {h['n']} | {h['n_dates']} | "
            f"{_f(h['spearman_mean_perdate'],3)} | "
            f"{_f(h['spearman_t'],1)} | {_f(h['spearman_pooled'],3)} | "
            + " | ".join(_pct(qm.get(str(q))) for q in range(5))
            + f" | {_pct(h['top_bottom_spread'])} | "
            f"{_pct(h['top_quintile_hit_rate'])} | "
            f"{_pct(h['universe_mean'])} |")
    br = st.get("by_region") or {}
    if br:
        lines += [
            "",
            "## Region splits (pooled Spearman / Q5-Q1 spread / hit%)",
            "",
            "| Region | Horizon | n | pooled \u03c1 | Q5-Q1 | hit% |",
            "|---|---|---|---|---|---|",
        ]
        for region, rs in br.items():
            for mo in HORIZONS_MONTHS:
                h = (rs.get("horizons") or {}).get(str(mo)) or {}
                if "quintile_mean" not in h:
                    continue
                lines.append(
                    f"| {region} | {mo}m | {h['n']} | "
                    f"{_f(h['spearman_pooled'],3)} | "
                    f"{_pct(h['top_bottom_spread'])} | "
                    f"{_pct(h['top_quintile_hit_rate'])} |")
    lines += [
        "",
        "## Layer-2 entry-trigger backtest (gated names)",
        "",
    ]
    l2 = payload.get("layer2") or {}
    if l2:
        lines += [
            "| Sym | trades | mean ret | median | win% | strategy | "
            "B&H same span | exposure |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for sym, r in l2.items():
            if "error" in r:
                lines.append(f"| {sym} | — | {r['error']} | | | | | |")
            else:
                lines.append(
                    f"| {sym} | {r['n_trades']} | {_pct(r['mean_ret'])} | "
                    f"{_pct(r['median_ret'])} | {_pct(r['win_rate'])} | "
                    f"{_pct(r['strategy_ret'])} | "
                    f"{_pct(r['bh_same_span_ret'])} | "
                    f"{_pct(r['exposure'])} |")
        lines += [
            "",
            "Entry = VI+ crosses above VI- with close>200d SMA and "
            "ADX in [20,25]; exit = opposite VI cross or 252 trading "
            "days. Strategy = compounded trade returns; B&H = adjclose "
            "over first-entry..last-exit span.",
        ]
    else:
        lines.append("(skipped)")
    lines += [
        "",
        "## Biases & caveats",
        "",
        "- Survivorship: universe = today's liquid names; delisted losers "
        "absent -> returns inflated.",
        "- Yahoo timeseries values are as-currently-reported "
        "(restatements leak into 'historical' PIT).",
        "- ~5y fundamentals depth caps cohorts; early score dates have "
        "thin history metrics.",
        "- Local-currency returns; THB/USD FX ignored in pooled stats.",
        "- No transaction costs, no slippage; suspensions appear as "
        "stale-price gaps.",
        "- Insider ownership is current-only -> owner component uses PIT "
        "dividend metrics only (weaker than Phase-0 score).",
        "- Forward-return windows overlap across quarterly score dates "
        "-> per-date t-stats are optimistic; treat quintile spreads + "
        "per-date Spearman distribution as primary.",
        "",
    ]
    path.write_text("\n".join(lines))


if __name__ == "__main__":
    sys.exit(main())
