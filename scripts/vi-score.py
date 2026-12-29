#!/usr/bin/env python3
"""vi-score.py — VI-Quant hybrid framework, Phase 0/1 scorecard.

Layer-1 business score (0-100) for a ~150-name universe (liquid SET names
+ US large caps), producing a ranked candidate list + per-name dossier for
human scuttlebutt review. No DB writes, no recurring job.

Data path (verified 2026-12-12, see docs/ssot/jobs/analysis/
2026-12-12-vi-score-phase0.yml):
  - prices/trend   : Yahoo chart API via candle-backtest.fetch_bars
                     (chunked; covers .BK + US, free)
  - fundamentals   : Yahoo quoteSummary (crumb auth) for valuation/owner
                     fields + /ws/fundamentals-timeseries for annual
                     FCF/OCF/debt/equity series — works for .BK too
                     (cashflowStatementHistory module itself is gutted;
                     do NOT rely on it)
  - Thai universe  : siamchart.com current-year EOD zip, ranked by
                     median daily turnover value (value = close*vol)

Scoring follows the card spec weights: profitability 20, earnings
consistency 15, balance sheet 20, moat proxies 15, owner alignment 10,
valuation/MOS 20. Gate: score>=60 AND price <= 0.77 * intrinsic value.

Intrinsic value heuristic (documented, Phase-0 grade):
  IV = avg3y owner-earnings-per-share / required yield
       req yield = 9% TH (.BK), 7% US — crude country risk premium;
       earnings-based IV (NI/share/yield) reported alongside; the lower
       of the two is used when both exist (conservative).

Usage:
    vi-score.py                      # full run -> reports/vi-score-<date>.{md,json}
    vi-score.py --thai 40 --us 40    # smaller universe
    vi-score.py --no-bars            # skip price/trend fetch (fundamentals only)
    vi-score.py --refresh            # ignore caches
"""
from __future__ import annotations

import argparse
import csv
import io
import importlib.util
import json
import math
import random
import re
import statistics
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from http.cookiejar import CookieJar
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "vi-score"
FUND_DIR = DATA_DIR / "fundamentals"
SIAMCHART_ZIP = "https://siamchart.com/downloads/set-archive_EOD.zip"
QUOTE_SUMMARY = "https://query2.finance.yahoo.com/v10/finance/quoteSummary/"
TIMESERIES = ("https://query2.finance.yahoo.com/ws/fundamentals-timeseries/"
              "v1/finance/timeseries/")
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) chaba-vi-score/0.1"
BAR_START = "2020-01-01"          # ~6y daily bars: 200d SMA + 200w SMA + VI/ADX
REQUEST_SLEEP = 0.35
GATE_SCORE = 60.0
MOS_RATIO = 0.77
REQ_YIELD = {"TH": 0.09, "US": 0.07}

# SET index/ETF pseudo-tickers that pass the all-alpha filter but are not
# operating companies (verified in the 2026 siamchart EOD zip).
TH_EXCLUDE = {"SET", "SETHD", "SETESG", "SETWB", "SSET", "MAI", "TDEX"}

# ~70-name US large-cap sample (S&P100-ish; Phase-0 universe, not a
# constituents file — document as approximation).
US_TICKERS = [
    "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "GOOG", "META", "AVGO", "TSLA",
    "LLY", "JPM", "V", "MA", "XOM", "JNJ", "WMT", "PG", "COST", "HD", "NKE",
    "UNH", "ABBV", "CRM", "ORCL", "AMD", "CSCO", "ADBE", "PEP", "KO", "MCD",
    "BAC", "WFC", "GS", "MS", "C", "BLK", "SCHW", "AXP", "TMO", "DHR",
    "ABT", "PFE", "MRK", "BMY", "AMGN", "GILD", "ISRG", "VRTX", "REGN",
    "MAA", "PLD", "AMT", "EQIX", "SPG", "O", "WELL", "DLR", "NEE", "DUK",
    "SO", "D", "AEP", "EXC", "SRE", "XEL", "LIN", "SHW", "ECL", "NEM",
    "FCX", "CVX", "COP", "SLB", "HAL", "OXY", "VLO", "MPC", "PSX", "KMI",
    "WMB", "ET", "EPD", "MAIN", "AWK", "WM", "RSG", "CTAS", "PKG", "IP",
]

TS_TYPES = [
    "annualFreeCashFlow", "annualOperatingCashFlow", "annualCapitalExpenditure",
    "annualNetIncome", "annualOperatingIncome", "annualPretaxIncome",
    "annualGrossProfit", "annualEBIT", "annualDepreciationAndAmortization",
    "annualInterestExpense", "annualStockholdersEquity", "annualTotalAssets",
    "annualTotalDebt", "annualLongTermDebt", "annualCurrentDebt",
    "annualCashAndCashEquivalents", "annualResearchAndDevelopment",
    "annualSellingGeneralAndAdministrative",
    "annualGoodwillAndOtherIntangibleAssets", "annualNetPPE",
    # v2 only: PIT-verified revenue type (backtest TS_TYPES) — v1 keeps
    # revenue=None because incomeStatementHistory is gutted upstream, so
    # capex_rev/rd_rev/margin-CV stay at their v1 defaults.
    "annualOperatingRevenue",
]

# scorer v2 tuning (card vi-score-v2-cyclical-penalty-moat-pillar-b1266f):
# earnings-swing ratio (max/min of positive-NI years) above this marks a
# name as cyclical -> consistency penalty + mid-cycle valuation normalisation
CYCLE_SWING_CAP = 3.0     # >3x swing: consistency component hard-capped
CYCLE_NORM_SWING = 2.0    # >2x swing: valuation uses mid-cycle earnings

# assetProfile added 2026-12-13 (vi-paper shadow sector-cap variant) —
# additive module only; no score() input reads it, v1 scores unchanged.
QS_MODULES = ("summaryDetail,defaultKeyStatistics,financialData,"
              "assetProfile")

# ---------------------------------------------------------------- helpers --

def _raw(node) -> float | None:
    """Yahoo {raw,fmt} -> float."""
    if not isinstance(node, dict):
        return None
    v = node.get("raw")
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _pct(node) -> float | None:
    """Yahoo '12.34%' fmt/raw -> fraction."""
    if not isinstance(node, dict):
        return None
    v = node.get("raw")
    try:
        f = float(v)
    except (TypeError, ValueError):
        f = None
    if f is None:
        s = node.get("fmt")
        if isinstance(s, str) and s.endswith("%"):
            try:
                return float(s[:-1]) / 100.0
            except ValueError:
                return None
        return None
    # raw for percents is already a fraction (0.1234) on most modules
    return f if abs(f) <= 1.5 else f / 100.0


def _yld(node) -> float | None:
    """Yield fields are unit-inconsistent on Yahoo: dividendYield raw is
    a fraction (0.056) but fiveYearAvgDividendYield raw is percent units
    (5.86). Prefer the fmt string; fall back to magnitude heuristic."""
    if not isinstance(node, dict):
        return None
    s = node.get("fmt")
    if isinstance(s, str) and s.endswith("%"):
        try:
            return float(s[:-1].replace(",", "")) / 100.0
        except ValueError:
            pass
    v = node.get("raw")
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if abs(f) <= 1.5 else f / 100.0


def sat(x: float | None, target: float) -> float:
    """Saturating score: 0 at/below 0, 1 at/above target."""
    if x is None or not math.isfinite(x):
        return 0.0
    return max(0.0, min(1.0, x / target))


def series_of(rows: list[dict], type_name: str) -> dict[str, float]:
    """timeseries result -> {asOfDate: value} for one type."""
    out = {}
    for r in rows:
        if r.get("meta", {}).get("type") != [type_name]:
            continue
        arr = r.get(type_name) or []
        for e in arr:
            d = e.get("asOfDate")
            v = _raw(e.get("reportedValue"))
            if d and v is not None:
                out[d] = v
    return out


# ------------------------------------------------------------- universe ---

def _download(url: str, dest: Path, refresh: bool = False) -> Path:
    if dest.exists() and not refresh:
        return dest
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    dest.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(req, timeout=180) as r, open(dest, "wb") as f:
        f.write(r.read())
    return dest


def thai_universe(top_n: int, refresh: bool = False) -> list[str]:
    """Top-`top_n` SET common stocks by median daily turnover value
    (close*vol) over the current year, from the siamchart EOD zip."""
    zpath = DATA_DIR / "set-archive_EOD.zip"
    _download(SIAMCHART_ZIP, zpath, refresh)
    vals: dict[str, list[float]] = defaultdict(list)
    with zipfile.ZipFile(zpath) as z:
        for name in z.namelist():
            if not name.endswith(".csv"):
                continue
            with z.open(name) as fh:
                for row in csv.DictReader(io.TextIOWrapper(fh)):
                    t = row.get("<TICKER>", "")
                    # {2,6}: SET has real 2-letter common stocks (OR, BH,
                    # TU, CK, BA, EA, LH, AP...) — {3,6} silently dropped
                    # ~8 of the top-80 by turnover (card
                    # vi-scorecard-coverage-new-listings). Digit-leading
                    # tickers (2S, COM7, SET50/100 index rows) stay out;
                    # warrants/units carry -X suffixes and never match.
                    if t in TH_EXCLUDE or not re.fullmatch(r"[A-Z]{2,6}", t):
                        continue
                    try:
                        c, v = float(row["<CLOSE>"]), float(row["<VOL>"])
                    except (KeyError, ValueError):
                        continue
                    if c > 0 and v > 0:
                        vals[t].append(c * v)
    ranked = sorted(vals.items(),
                    key=lambda kv: -statistics.median(kv[1]))
    return [t + ".BK" for t, _ in ranked[:top_n]]


# ---------------------------------------------------------------- yahoo ---

class Yahoo:
    """Crumb-authenticated Yahoo quote client with polite pacing."""

    def __init__(self, refresh: bool = False):
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(CookieJar()))
        self.crumb: str | None = None
        self._session_file = DATA_DIR / "yahoo-session.json"
        if not refresh and self._session_file.exists():
            try:
                s = json.loads(self._session_file.read_text())
                self.crumb = s.get("crumb")
            except (OSError, json.JSONDecodeError):
                pass
        if not self.crumb:
            self._login()

    def _login(self):
        # Cookie bootstrap: finance.yahoo.com alone sets no cookies for
        # urllib (bot page); guce.yahoo.com/consent 302 sets A1/A1S/GUC
        # which getcrumb requires. fc.yahoo.com now 404s.
        for u in ("https://guce.yahoo.com/consent", "https://finance.yahoo.com"):
            try:
                self.opener.open(urllib.request.Request(
                    u, headers={"User-Agent": USER_AGENT}),
                    timeout=30).read()
            except Exception:  # noqa: BLE001 — best effort cookie seeding
                pass
        with self.opener.open(urllib.request.Request(
                "https://query2.finance.yahoo.com/v1/test/getcrumb",
                headers={"User-Agent": USER_AGENT}), timeout=30) as r:
            crumb = r.read().decode().strip()
        if crumb.startswith("{") or not crumb:
            # getcrumb returned a JSON error (cookies rejected) — a
            # bogus "crumb" makes every later call 401.
            raise RuntimeError(f"getcrumb failed: {crumb[:120]}")
        self.crumb = crumb
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self._session_file.write_text(json.dumps({"crumb": self.crumb}))

    def _get(self, url: str, tries: int = 4) -> dict:
        last = None
        for attempt in range(tries):
            try:
                req = urllib.request.Request(url, headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/json"})
                with self.opener.open(req, timeout=30) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                last = e
                if e.code == 401 and attempt < 2:
                    # crumb/session expiry or throttle — re-login and retry
                    self._login()
                    time.sleep(1.0)
                    continue
                if e.code == 429:
                    time.sleep(5 * (attempt + 1) + random.random() * 3)
                    continue
                if e.code in (400, 404):
                    return {}
                time.sleep(2 * (attempt + 1))
            except Exception as e:  # noqa: BLE001
                last = e
                time.sleep(2 * (attempt + 1))
        raise RuntimeError(f"yahoo GET failed {url[:90]}: {last}")

    def quote_summary(self, symbol: str) -> dict:
        for host in ("query2", "query1"):
            url = (f"https://{host}.finance.yahoo.com/v10/finance/"
                   f"quoteSummary/" + urllib.parse.quote(symbol, safe="")
                   + f"?modules={QS_MODULES}&crumb={self.crumb}")
            try:
                d = self._get(url)
            except RuntimeError:
                continue
            res = ((d.get("quoteSummary") or {}).get("result") or [None])[0]
            time.sleep(REQUEST_SLEEP)
            return res or {}
        return {}

    def timeseries(self, symbol: str) -> dict[str, dict[str, float]]:
        p1 = int(datetime(2005, 1, 1, tzinfo=timezone.utc).timestamp())
        p2 = int(datetime.now(timezone.utc).timestamp())
        types = ",".join(TS_TYPES)
        url = (TIMESERIES + urllib.parse.quote(symbol, safe="")
               + f"?symbol={urllib.parse.quote(symbol, safe='')}"
               + f"&type={types}&period1={p1}&period2={p2}")
        d = self._get(url)
        out: dict[str, dict[str, float]] = {}
        for r in (d.get("timeseries") or {}).get("result") or []:
            t = (r.get("meta") or {}).get("type") or [None]
            if t and t[0]:
                out[t[0]] = series_of([r], t[0])
        time.sleep(REQUEST_SLEEP)
        return out


def _pit_public_date(pit: dict, asof: str, ttype: str) -> str:
    """First public date (ISO) for one annual period inside a PIT-store
    record (built by scripts/vi-set-pit-audit.py --emit-store).

    pit.filing[asof] = {statement_group: earliest_filing_date, any, all}.
    The timeseries type's statement group gates it; a group with no SET
    row falls back to the period's earliest any-group date; a period
    with no filing row at all falls back to asof + fallback_lag_days.
    """
    filing = (pit.get("filing") or {}).get(asof) or {}
    grp = (pit.get("type_group") or {}).get(ttype)
    if grp and grp in filing:
        return filing[grp]
    if filing.get("any"):
        return filing["any"]
    if filing:
        return min(filing.values())
    try:
        lag = int(pit.get("fallback_lag_days", 150))
        return (date.fromisoformat(asof) + timedelta(days=lag)).isoformat()
    except (ValueError, TypeError):
        return asof


def load_pit_fundamentals(pit_dir: Path, symbol: str,
                          asof: str | None = None) -> dict:
    """PIT-store ingest (card vi-set-pit-fundamentals): read
    <pit_dir>/<SYM>.json — {quoteSummary, timeseries (full history),
    pit.filing} — and return a fundamentals record identical in shape to
    fetch_fundamentals(), with timeseries restricted to periods that
    were publicly filed on/before `asof` (default: run date).

    This is an ingest-source option only: scoring, gates and selection
    are untouched, and the default Yahoo path is unchanged.
    """
    safe = re.sub(r"[^A-Za-z0-9.]", "_", symbol)
    path = pit_dir / f"{safe}.json"
    rec = _cache_get(path)
    if rec is None:
        raise RuntimeError(f"pit fundamentals missing: {path}")
    cutoff = asof or datetime.now().strftime("%Y-%m-%d")
    pit = rec.get("pit") or {}
    ts = rec.get("timeseries") or {}
    filt = {t: {d: v for d, v in s.items()
                if _pit_public_date(pit, d, t) <= cutoff}
            for t, s in ts.items()}
    return {"symbol": symbol,
            "fetched_at": rec.get("fetched_at"),
            "quoteSummary": rec.get("quoteSummary") or {},
            "timeseries": filt,
            "pit_source": rec.get("pit_source")}


def _cache_get(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def fundamentals_stale(symbol: str, max_age_days: int) -> bool:
    """True when the fundamentals cache is missing, unreadable, or its
    fetched_at is older than max_age_days. Missing/unparseable counts
    as stale so callers refetch rather than silently freeze."""
    path = FUND_DIR / (re.sub(r"[^A-Za-z0-9.]", "_", symbol) + ".json")
    rec = _cache_get(path)
    if rec is None:
        return True
    try:
        age = (datetime.now(timezone.utc)
               - datetime.fromisoformat(rec["fetched_at"])).days
    except (KeyError, ValueError, TypeError):
        return True
    return age > max_age_days


def fetch_fundamentals(y: Yahoo, symbol: str, refresh: bool,
                       max_age_days: int | None = None) -> dict:
    """quoteSummary+timeseries record, disk-cached under FUND_DIR.

    max_age_days=None preserves the historical forever-cache; when set,
    a cache hit older than that (or with an unparseable fetched_at) is
    refetched — same age-check pattern as vi-paper.py's
    fetch_fundamentals_fresh (FUND_MAX_AGE_DAYS=75)."""
    path = FUND_DIR / (re.sub(r"[^A-Za-z0-9.]", "_", symbol) + ".json")
    if not refresh:
        hit = _cache_get(path)
        if hit:
            if max_age_days is None:
                return hit
            try:
                age = (datetime.now(timezone.utc)
                       - datetime.fromisoformat(hit["fetched_at"])).days
            except (KeyError, ValueError, TypeError):
                age = max_age_days + 1
            if age <= max_age_days:
                return hit
    qs = y.quote_summary(symbol)
    ts = y.timeseries(symbol)
    rec = {"symbol": symbol, "fetched_at": datetime.now(
        timezone.utc).isoformat(), "quoteSummary": qs, "timeseries": ts}
    FUND_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rec))
    return rec


# --------------------------------------------------------- fundamentals ---

def _hist_rows(qs: dict, module: str, inner: str) -> list[dict]:
    return (((qs.get(module) or {}).get(inner)) or [])


def _ann_series(ts: dict, type_name: str) -> list[tuple[str, float]]:
    m = ts.get(type_name) or {}
    return sorted(m.items())


def _latest_ann(ts: dict, type_name: str) -> float | None:
    rows = _ann_series(ts, type_name)
    return rows[-1][1] if rows else None


def _avg_last(ts: dict, type_name: str, n: int = 3) -> float | None:
    rows = _ann_series(ts, type_name)
    vals = [v for _, v in rows[-n:]]
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def _frac_positive(ts: dict, type_name: str, years: int = 5) -> tuple[float, int]:
    rows = _ann_series(ts, type_name)[-years:]
    if not rows:
        return 0.0, 0
    pos = sum(1 for _, v in rows if v > 0)
    return pos / len(rows), len(rows)


def _margin_cv(qs: dict, field: str, years: int = 5) -> float | None:
    rows = _hist_rows(qs, "incomeStatementHistory",
                      "incomeStatementHistory")[:years]
    rev = [_raw(e.get("totalRevenue")) for e in rows]
    marg = []
    for e, r in zip(rows, rev):
        f = _raw(e.get(field))
        if f is not None and r:
            marg.append(f / r)
    if len(marg) < 2:
        return None
    m = statistics.mean(marg)
    if m == 0:
        return None
    return statistics.pstdev(marg) / abs(m)


def _ratio_cv(ts: dict, num: str, den: str, years: int = 5
              ) -> float | None:
    """CV of num/den across the last `years` FYs having both — timeseries
    counterpart of _margin_cv (which reads the gutted quoteSummary
    incomeStatementHistory module)."""
    ns, ds = ts.get(num) or {}, ts.get(den) or {}
    dates = sorted(set(ns) & set(ds))[-years:]
    rats = [ns[d] / ds[d] for d in dates if ds[d]]
    if len(rats) < 3:
        return None
    mu = statistics.mean(rats)
    if mu == 0:
        return None
    return statistics.pstdev(rats) / abs(mu)


def compute_metrics(rec: dict, scorer: str = "v1") -> dict:
    """Pull scoring inputs out of a fundamentals record. scorer="v2"
    additionally resolves revenue from the timeseries endpoint so the
    moat proxies (capex/rev, rd/rev, margin CVs) have real inputs — v1
    keeps revenue=None to preserve the live paper-track scores exactly.
    """
    qs = rec.get("quoteSummary") or {}
    ts = rec.get("timeseries") or {}
    sd = qs.get("summaryDetail") or {}
    ks = qs.get("defaultKeyStatistics") or {}
    fd = qs.get("financialData") or {}

    m: dict = {"symbol": rec["symbol"]}
    m["price"] = _raw(sd.get("regularMarketPrice")) or _raw(fd.get("currentPrice"))
    m["market_cap"] = _raw(sd.get("marketCap"))
    m["trailing_pe"] = _raw(sd.get("trailingPE")) or _raw(ks.get("trailingPE"))
    m["forward_pe"] = _raw(sd.get("forwardPE")) or _raw(ks.get("forwardPE"))
    m["price_book"] = _raw(sd.get("priceToBook")) or _raw(ks.get("priceToBook"))
    m["dividend_yield"] = _yld(sd.get("dividendYield"))
    m["dividend_rate"] = _raw(sd.get("dividendRate"))
    m["div5y_avg_yield"] = _yld(sd.get("fiveYearAvgDividendYield"))
    m["held_insiders"] = _pct(ks.get("heldPercentInsiders"))
    m["held_institutions"] = _pct(ks.get("heldPercentInstitutions"))

    # --- annual series ---
    ni_rows = _ann_series(ts, "annualNetIncome")
    fcf_rows = _ann_series(ts, "annualFreeCashFlow")
    m["ni_history"] = [v for _, v in ni_rows]
    m["fcf_history"] = [v for _, v in fcf_rows]
    m["ni_frac_pos"], m["ni_years"] = _frac_positive(ts, "annualNetIncome")
    m["fcf_frac_pos"], m["fcf_years"] = _frac_positive(ts, "annualFreeCashFlow")

    # earnings swing: max/min over positive-NI years (cyclical detector).
    # Loss years are already penalised via ni_frac_pos; swing only compares
    # profitable years so a single near-zero NI doesn't explode the ratio.
    ni_pos = [v for v in m["ni_history"] if v is not None and v > 0]
    if len(ni_pos) >= 3:
        m["ni_swing"] = max(ni_pos) / min(ni_pos)
        m["ni_pos_median"] = statistics.median(ni_pos)
    else:
        m["ni_swing"] = None
        m["ni_pos_median"] = None

    equity = _latest_ann(ts, "annualStockholdersEquity")
    assets = _latest_ann(ts, "annualTotalAssets")
    debt = (_latest_ann(ts, "annualTotalDebt")
            or ((_latest_ann(ts, "annualLongTermDebt") or 0)
                + (_latest_ann(ts, "annualCurrentDebt") or 0)) or None)
    cash = _latest_ann(ts, "annualCashAndCashEquivalents")
    ebit = _latest_ann(ts, "annualEBIT")
    da = _latest_ann(ts, "annualDepreciationAndAmortization")
    opinc = _latest_ann(ts, "annualOperatingIncome")
    int_exp = _latest_ann(ts, "annualInterestExpense")
    capex = _latest_ann(ts, "annualCapitalExpenditure")
    revenue_rows = _ann_series(ts, "annualTotalRevenue")
    rev = revenue_rows[-1][1] if revenue_rows else None
    if rev is None and scorer == "v2":
        # timeseries-verified revenue (annualOperatingRevenue) — v1
        # deliberately does NOT use this so its scores stay identical
        rev = _latest_ann(ts, "annualOperatingRevenue")
    if rev is None:
        # fall back to income statement history latest
        hist = _hist_rows(qs, "incomeStatementHistory", "incomeStatementHistory")
        rev = _raw(hist[0].get("totalRevenue")) if hist else None
    rd = _latest_ann(ts, "annualResearchAndDevelopment")

    m["revenue"] = rev
    m["equity"] = equity
    m["assets"] = assets
    m["debt"] = debt
    m["cash"] = cash
    m["ebit"] = ebit
    m["da"] = da
    m["opinc"] = opinc
    m["int_exp"] = int_exp
    m["capex"] = capex
    m["rd"] = rd

    # --- derived ratios ---
    ni_latest = ni_rows[-1][1] if ni_rows else None
    ebitda = (ebit + da) if (ebit is not None and da is not None) else ebit
    m["ebitda"] = ebitda
    if equity and ni_latest is not None:
        m["roe"] = ni_latest / equity
    else:
        m["roe"] = _raw(fd.get("returnOnEquity"))
    # ROIC approx: NOPAT / (equity + debt - cash)
    tax_rate = 0.25
    nopat = opinc * (1 - tax_rate) if opinc is not None else None
    ic = None
    if equity is not None:
        ic = equity + (debt or 0) - (cash or 0)
    if nopat is not None and ic and ic > 0:
        m["roic"] = nopat / ic
    else:
        m["roic"] = None
    net_debt = (debt or 0) - (cash or 0) if debt is not None or cash else None
    m["net_debt"] = net_debt
    if net_debt is not None and ebitda and ebitda > 0:
        m["net_debt_ebitda"] = net_debt / ebitda
    else:
        m["net_debt_ebitda"] = None
    if int_exp and int_exp > 0 and opinc is not None:
        m["interest_coverage"] = opinc / int_exp
    else:
        m["interest_coverage"] = None

    shares = (_raw(sd.get("sharesOutstanding"))
              or _raw(ks.get("impliedSharesOutstanding")))
    m["shares"] = shares
    fcf_avg3 = _avg_last(ts, "annualFreeCashFlow", 3)
    ni_avg3 = _avg_last(ts, "annualNetIncome", 3)
    m["fcf_avg3"] = fcf_avg3
    m["ni_avg3"] = ni_avg3
    if shares and fcf_avg3:
        m["fcf_yield"] = fcf_avg3 / (shares * m["price"]) if m["price"] else None
        m["oe_per_share"] = fcf_avg3 / shares
    else:
        m["fcf_yield"] = None
        m["oe_per_share"] = None
    if shares and ni_avg3 and m["price"]:
        m["earnings_yield"] = ni_avg3 / (shares * m["price"])
    else:
        m["earnings_yield"] = None

    # mid-cycle normalisation (scorer v2): for names whose earnings swing
    # >CYCLE_NORM_SWING, spot/avg NI flatters the cycle peak — use the
    # more conservative of 3y-avg and the positive-year median instead.
    m["ni_norm"] = ni_avg3
    if (m.get("ni_swing") and m["ni_swing"] > CYCLE_NORM_SWING
            and m.get("ni_pos_median") is not None):
        cands = [v for v in (ni_avg3, m["ni_pos_median"])
                 if v is not None and v > 0]
        if cands:
            m["ni_norm"] = min(cands)
    if shares and m.get("ni_norm") and m["price"]:
        m["earnings_yield_norm"] = m["ni_norm"] / (shares * m["price"])
    else:
        m["earnings_yield_norm"] = None

    # intangible intensity (moat-v2 dossier field)
    goodwill = _latest_ann(ts, "annualGoodwillAndOtherIntangibleAssets")
    nppe = _latest_ann(ts, "annualNetPPE")
    if goodwill is not None and assets and assets > 0:
        m["intangibles_assets"] = goodwill / assets
    if nppe is not None and assets and assets > 0:
        m["nppe_assets"] = nppe / assets

    # margin stability (op margin CV over up to 5y). The quoteSummary
    # incomeStatementHistory module is gutted upstream -> both are
    # usually None; the _ts variants below use the timeseries endpoint.
    m["op_margin_cv"] = _margin_cv(qs, "operatingIncome")
    m["gross_margin_cv"] = _margin_cv(qs, "grossProfit")
    m["op_margin_cv_ts"] = _ratio_cv(ts, "annualOperatingIncome",
                                     "annualOperatingRevenue")
    m["gp_margin_cv_ts"] = _ratio_cv(ts, "annualGrossProfit",
                                     "annualOperatingRevenue")

    # asset-light: capex / revenue
    if capex is not None and rev and rev > 0:
        # timeseries capex is negative; use magnitude
        m["capex_rev"] = abs(capex) / rev
    else:
        m["capex_rev"] = None
    m["has_rd"] = bool(rd and rev and rd / rev > 0.02)
    m["rd_rev"] = (rd / rev) if (rd and rev and rev > 0) else None

    # scorer="bank": attach SET-factsheet/MD&A bank pillars for the 9
    # listed banks (scripts/vi-bank-fundamentals.py). Non-banks and
    # unreachable sources leave m["bank"] unset -> score() falls back
    # to the v1 legs, so the shadow variant still ranks everything.
    if scorer == "bank":
        bf = _bank_fundamentals()
        if bf is not None:
            bk = bf.bank_metrics(rec.get("symbol") or "")
            if bk:
                m["bank"] = bk

    # data sufficiency flags
    m["has_fcf"] = bool(fcf_rows)
    m["has_ni"] = bool(ni_rows)
    m["has_bs"] = bool(equity or assets)
    return m


# --------------------------------------------------------------- scoring --

_BANK_FUNDAMENTALS = None
_BANK_FUNDAMENTALS_TRIED = False


def _bank_fundamentals():
    """Lazy-load scripts/vi-bank-fundamentals.py — vi-score.py itself is
    spec-loaded by vi-paper.py so a plain sibling import would not
    resolve. Returns the module, or None when unavailable (the bank
    scorer then degrades to v1 legs for every name)."""
    global _BANK_FUNDAMENTALS, _BANK_FUNDAMENTALS_TRIED
    if not _BANK_FUNDAMENTALS_TRIED:
        _BANK_FUNDAMENTALS_TRIED = True
        try:
            spec = importlib.util.spec_from_file_location(
                "vi_bank_fundamentals",
                Path(__file__).resolve().parent
                / "vi-bank-fundamentals.py")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _BANK_FUNDAMENTALS = mod
        except Exception:  # noqa: BLE001 — never break scoring
            _BANK_FUNDAMENTALS = None
    return _BANK_FUNDAMENTALS


# scorer="bank" weights (card vi-bank-scorecard): bank-native pillars
# replace the industrial legs v1 applies to banks. Missing inputs score
# a neutral 0.3 (same convention as v1's cov_s/stab_s fallbacks) so a
# bank with partial fundamentals still ranks on what it has.
BANK_WEIGHTS = {"capital_adequacy": 20, "asset_quality": 20,
                "profitability": 20, "growth": 15,
                "owner_alignment": 10, "valuation": 15}


def _bank_score(m: dict) -> tuple[float, dict]:
    """Bank-native score for names carrying m['bank'] (attached by
    compute_metrics under scorer='bank' for the 9 listed SET banks).
    Pillars per the card: capital adequacy, asset quality, profitability,
    growth — plus owner alignment and valuation reused from v1
    conventions (insider/dividend track record, earnings yield, P/E, P/B).
    """
    b = m.get("bank") or {}
    c: dict[str, float] = {}

    # capital adequacy — CET1 is Pillar-3 disclosure and not in the SET
    # factsheet API; proxy = equity_parent/total_assets, full marks at
    # 15% (Thai listed banks run ~11-16%).
    eq_a = b.get("equity_assets")
    c["capital_adequacy"] = sat(eq_a, 0.15) if eq_a is not None else 0.3

    # asset quality — reported NPL + coverage from the bank-MD&A panel
    # where harvested (BBL/KBANK today); credit-cost proxy
    # (-ECL reversal / avg loans, latest FY) everywhere, blended in
    # where both exist. NPL 2%->1.0 / 5%->0; coverage 250%->1.0.
    npl, cov, cc = (b.get("npl_ratio"), b.get("coverage_ratio"),
                    b.get("credit_cost"))
    q_parts = []
    if npl is not None:
        q_parts.append(sat((0.05 - npl) / 0.03, 1.0))
    if cov is not None:
        q_parts.append(sat(cov, 2.5))
    mda_q = sum(q_parts) / len(q_parts) if q_parts else None
    cc_q = sat(-cc / 0.03, 1.0) if cc is not None else None
    if mda_q is not None:
        c["asset_quality"] = (0.6 * mda_q + 0.4 * cc_q
                              if cc_q is not None else mda_q)
    elif cc_q is not None:
        c["asset_quality"] = cc_q
    else:
        c["asset_quality"] = 0.3

    # profitability — latest ANNUAL factsheet-ratio period: ROE 13%,
    # NIM 4%, ROA 3% full marks (Thai bank norms ~8-15% / ~3-5% / ~2-4%).
    roe = b.get("roe")
    nim = b.get("nim")
    roa = b.get("roa")
    c["profitability"] = (0.4 * (sat(roe, 0.13) if roe is not None else 0.3)
                          + 0.3 * (sat(nim, 0.04) if nim is not None else 0.3)
                          + 0.3 * (sat(roa, 0.03) if roa is not None else 0.3))

    # growth — latest YoY from factsheet_growth: loans 8%, deposits 8%,
    # net profit 10% full marks; missing legs -> neutral 0.3.
    gl, gd, gn = (b.get("loan_growth"), b.get("deposit_growth"),
                  b.get("np_growth"))
    c["growth"] = (0.5 * (sat(gl, 0.08) if gl is not None else 0.3)
                   + 0.3 * (sat(gd, 0.08) if gd is not None else 0.3)
                   + 0.2 * (sat(gn, 0.10) if gn is not None else 0.3))

    # owner alignment — identical construction to the v1 leg: insider
    # ownership + dividend consistency (banks pay real dividends, so
    # this leg discriminates on payout track record).
    ins = m.get("held_insiders")
    ins_s = sat(ins, 0.30) if ins is not None else 0.3
    dy = m.get("dividend_yield")
    dy5 = m.get("div5y_avg_yield")
    div_s = 0.0
    if dy and dy > 0:
        div_s += 0.5
    if dy5 and dy5 > 0:
        div_s += 0.5
    if div_s == 0.0 and m.get("dividend_rate"):
        div_s = 0.4
    c["owner_alignment"] = 0.45 * ins_s + 0.45 * min(div_s, 1.0) + 0.10 * 0.5

    # valuation — earnings yield vs required yield only: bank "FCF"
    # (Yahoo annualFreeCashFlow) is not meaningful for lenders, so the
    # v1 owner-earnings leg is replaced by plain earnings yield. P/E
    # and P/B sanity identical to v1.
    req = REQ_YIELD.get("TH", 0.09)
    ey = m.get("earnings_yield")
    yld_s = sat(ey, req) if ey is not None else 0.0
    pe = m.get("trailing_pe")
    pe_s = sat(max(0.0, 25.0 - (pe or 99.0)) / 15.0, 1.0) if pe else 0.3
    pb = m.get("price_book")
    pb_s = sat(max(0.0, 3.0 - (pb or 99.0)) / 2.0, 1.0) if pb else 0.3
    c["valuation"] = 0.5 * yld_s + 0.25 * pe_s + 0.25 * pb_s

    total = sum(c[k] * BANK_WEIGHTS[k] for k in BANK_WEIGHTS)
    return total, c


def score(m: dict, region: str, scorer: str = "v1"
          ) -> tuple[float, dict]:
    """Layer-1 VI business score -> (total 0-100, component breakdown).

    scorer="v1" is the live paper-track scorer (unchanged). scorer="v2"
    is the parallel-track proposal (card ...-b1266f): cyclical earnings
    penalty on consistency, discriminating moat proxies, mid-cycle
    valuation normalisation. See docs/reports/vi-score-v2-*.md.
    scorer="bank" (card vi-bank-scorecard) uses bank-native pillars for
    names with m['bank'] attached; all other names fall through to v1.
    """
    c: dict[str, float] = {}

    # bank scorer: bank-native pillars where fundamentals exist;
    # everything else (non-banks, banks without data) keeps v1 legs so
    # the shadow book stays a full-universe ranking.
    if scorer == "bank" and m.get("bank"):
        return _bank_score(m)

    # profitability quality (w20): ROE>15%, ROIC>10%, margin stability
    roe_s = sat(m.get("roe"), 0.20)          # full marks at 20% ROE
    roic_s = sat(m.get("roic"), 0.15)
    cv = m.get("op_margin_cv")
    stab_s = 1.0 / (1.0 + (cv if cv is not None else 1.0)) if cv is not None else 0.3
    c["profitability"] = 0.45 * roe_s + 0.30 * roic_s + 0.25 * stab_s

    # earnings consistency (w15): >=4/5y profitable
    frac = m.get("ni_frac_pos") or 0.0
    yrs = m.get("ni_years") or 0
    if yrs >= 3:
        depth = min(yrs / 5.0, 1.0)
        cons = min(frac * (0.7 + 0.3 * depth), 1.0)
    else:
        cons = 0.2  # insufficient history
    if scorer == "v2":
        # cyclical penalty: snapshot frac_pos flatters names at a good
        # cycle point (RCL.BK lesson) — scale by inverse earnings swing
        # and hard-cap names swinging >CYCLE_SWING_CAP.
        sw = m.get("ni_swing")
        if sw and sw > 1.0:
            cons *= min(1.0, CYCLE_SWING_CAP / sw)
        if sw and sw > CYCLE_SWING_CAP:
            cons = min(cons, 0.5)
    c["earnings_consistency"] = cons

    # balance sheet (w20): net debt/EBITDA<3, interest coverage>3, FCF+ >=4/5y
    nd = m.get("net_debt_ebitda")
    if nd is None:
        lev_s = 0.2
    elif nd < 1.0:
        lev_s = 1.0
    elif nd < 4.0:
        lev_s = (4.0 - nd) / 3.0
    else:
        lev_s = 0.0
    cov = m.get("interest_coverage")
    cov_s = sat(cov, 5.0) if cov is not None else 0.3
    fcf_frac = m.get("fcf_frac_pos") or 0.0
    fcf_yrs = m.get("fcf_years") or 0
    fcf_s = min(fcf_frac, 1.0) if fcf_yrs >= 3 else 0.2
    c["balance_sheet"] = 0.40 * lev_s + 0.25 * cov_s + 0.35 * fcf_s

    # moat proxies (w15): margin stability vs sector (proxy: absolute
    # stability), asset-light, intangibles/R&D
    capex_rev = m.get("capex_rev")
    capex_term = (1.0 if capex_rev is not None and capex_rev < 0.05
                  else sat(max(0.0, 0.15 - (capex_rev or 0.99)) / 0.10, 1.0)
                  if capex_rev is not None else 0.3)
    if scorer == "v2":
        # v1 moat was ~flat (0.33 for nearly every name): stab_s is shared
        # with profitability and has_rd is binary. v2 uses two margin CVs,
        # continuous rd_rev intensity, and keeps capex/rev — intangibles/
        # nppe deliberately excluded: backtest showed both ANTI-predict
        # 12m returns (intangibles -0.113, nppe -0.099).
        stabs = []
        for k_ts, k_qs in (("op_margin_cv_ts", "op_margin_cv"),
                           ("gp_margin_cv_ts", "gross_margin_cv")):
            v = m.get(k_ts) if m.get(k_ts) is not None else m.get(k_qs)
            stabs.append(1.0 / (1.0 + v) if v is not None else 0.3)
        stab_m = sum(stabs) / len(stabs)
        rd_rev = m.get("rd_rev")
        rd_term = (sat(rd_rev, 0.15) if rd_rev is not None
                   else (0.4 if m.get("has_rd") else 0.2))
        c["moat_proxies"] = min(0.40 * stab_m + 0.30 * capex_term
                                + 0.30 * rd_term, 1.0)
    else:
        moat_s = 0.45 * stab_s + 0.30 * capex_term
        moat_s += 0.25 * (1.0 if m.get("has_rd") else 0.4)
        c["moat_proxies"] = min(moat_s, 1.0)

    # owner alignment (w10): insider ownership, dividend consistency,
    # (auditor churn: no free source — neutral partial)
    ins = m.get("held_insiders")
    ins_s = sat(ins, 0.30) if ins is not None else 0.3
    dy = m.get("dividend_yield")
    dy5 = m.get("div5y_avg_yield")
    div_s = 0.0
    if dy and dy > 0:
        div_s += 0.5
    if dy5 and dy5 > 0:
        div_s += 0.5
    if div_s == 0.0 and m.get("dividend_rate"):
        div_s = 0.4
    c["owner_alignment"] = 0.45 * ins_s + 0.45 * min(div_s, 1.0) + 0.10 * 0.5

    # valuation/MOS (w20): FCF yield & owner-earnings yield vs required,
    # P/E sanity vs 25x, P/B vs 3x
    req = REQ_YIELD.get(region, 0.08)
    fy = m.get("fcf_yield")
    # v2: cyclical names are valued on mid-cycle earnings (ni_norm), not
    # spot/3y-avg NI which flatters the cycle peak.
    ey = (m.get("earnings_yield_norm") if scorer == "v2" else None) \
        or m.get("earnings_yield")
    yld_s = 0.0
    if fy is not None:
        yld_s = max(sat(fy, req), sat(ey or 0.0, req) * 0.7)
    pe = m.get("trailing_pe")
    pe_s = sat(max(0.0, 25.0 - (pe or 99.0)) / 15.0, 1.0) if pe else 0.3
    pb = m.get("price_book")
    pb_s = sat(max(0.0, 3.0 - (pb or 99.0)) / 2.0, 1.0) if pb else 0.3
    c["valuation"] = 0.5 * yld_s + 0.25 * pe_s + 0.25 * pb_s

    if scorer == "v3":
        # OPS-2327 ablation hypothesis (shadow-only): owner_alignment
        # and valuation are the anti-predictive cheapness tilt in the
        # rule-faithful replay — hold both at neutral 0.5. Everything
        # else identical to v1; IV/MOS leg untouched.
        c["owner_alignment"] = 0.5
        c["valuation"] = 0.5

    if scorer == "dividend-owner":
        # Evidence-backed strategy #1 (vi-eval +16.3% net, DSR 0.90):
        # owner_alignment (dividend yield + consistency) is the surviving
        # edge; neutralize all other components. Shadow-only.
        c["profitability"] = 0.5
        c["earnings_consistency"] = 0.5
        c["balance_sheet"] = 0.5
        c["moat_proxies"] = 0.5
        # owner_alignment and valuation keep their v1 values

    if scorer == "v1-no-quality":
        # Evidence-backed strategy #2 (vi-eval +13.3% net, best 2026 excess):
        # quality pillars (profitability, consistency, moat) are
        # anti-predictive; neutralize them. Shadow-only.
        c["profitability"] = 0.5
        c["earnings_consistency"] = 0.5
        c["moat_proxies"] = 0.5
        # balance_sheet, owner_alignment, valuation keep their v1 values

    weights = {"profitability": 20, "earnings_consistency": 15,
               "balance_sheet": 20, "moat_proxies": 15,
               "owner_alignment": 10, "valuation": 20}
    total = sum(c[k] * weights[k] for k in weights)
    return total, c


def intrinsic_value(m: dict, region: str, scorer: str = "v1"
                    ) -> tuple[float | None, float | None, float | None]:
    """(IV, iv_fcf, iv_earn) per share, or Nones. scorer="v2" values
    earnings on mid-cycle-normalised NI (ni_norm) for cyclical names."""
    req = REQ_YIELD.get(region, 0.08)
    px = m.get("price")
    shares = m.get("shares")
    if not px or not shares:
        return None, None, None
    iv_fcf = iv_earn = None
    if m.get("oe_per_share"):
        iv_fcf = m["oe_per_share"] / req
    ni_for_iv = (m.get("ni_norm") if scorer == "v2" else None) \
        or m.get("ni_avg3")
    if ni_for_iv:
        iv_earn = (ni_for_iv / shares) / req
    if iv_fcf and iv_fcf <= 0:
        iv_fcf = None
    if iv_earn and iv_earn <= 0:
        iv_earn = None
    if iv_fcf and iv_earn:
        iv = min(iv_fcf, iv_earn)
    else:
        iv = iv_fcf or iv_earn
    if scorer == "bank" and m.get("bank"):
        # banks are valued on earnings — Yahoo FCF is not meaningful
        # for lenders, so the owner-earnings leg is dropped.
        iv = iv_earn
    return iv, iv_fcf, iv_earn


# ------------------------------------------------------------ price/trend --

def _load_backtester():
    spec = importlib.util.spec_from_file_location(
        "candle_backtest", ROOT / "scripts" / "candle-backtest.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def trend_metrics(bars) -> dict:
    """Entry-layer indicators from daily bars (Layer 2 support data)."""
    if not bars or len(bars) < 60:
        return {}
    closes = [b.c for b in bars]
    out: dict = {}
    n = len(closes)

    def sma(k: int, end: int | None = None) -> float | None:
        win = closes[max(0, (end or n) - k):(end or n)]
        return sum(win) / len(win) if len(win) == k else None

    out["close"] = closes[-1]
    out["sma200"] = sma(200)
    out["sma200_prev40"] = sma(200, n - 40)
    # weekly closes for 200w SMA (~1000 trading days)
    wk = closes[::5]
    out["sma200w"] = sum(wk[-200:]) / 200 if len(wk) >= 200 else None
    out["above_200d"] = (closes[-1] > out["sma200"]) if out["sma200"] else None
    out["above_200w"] = (closes[-1] > out["sma200w"]) if out["sma200w"] else None
    out["sma200_rising"] = (out["sma200"] and out["sma200_prev40"]
                            and out["sma200"] > out["sma200_prev40"])

    # Vortex VI+/VI- (14)
    k = min(14, n - 1)
    vm_p = vm_m = tr_sum = 0.0
    for i in range(n - k, n):
        b, p = bars[i], bars[i - 1]
        vm_p += abs(b.h - p.l)
        vm_m += abs(b.l - p.h)
        tr_sum += max(b.h - b.l, abs(b.h - p.c), abs(b.l - p.c))
    out["vi_plus"] = vm_p / tr_sum if tr_sum else None
    out["vi_minus"] = vm_m / tr_sum if tr_sum else None

    # ADX(14), Wilder smoothing
    trs, pms, mms = [], [], []
    for i in range(1, n):
        b, p = bars[i], bars[i - 1]
        up, dn = b.h - p.h, p.l - b.l
        trs.append(max(b.h - b.l, abs(b.h - p.c), abs(b.l - p.c)))
        pms.append(up if up > dn and up > 0 else 0.0)
        mms.append(dn if dn > up and dn > 0 else 0.0)
    if len(trs) >= 28:
        def wilder(xs):
            s = sum(xs[:14])
            out_s = [s]
            for x in xs[14:]:
                s = s - s / 14 + x
                out_s.append(s)
            return out_s
        trw, pmw, mmw = wilder(trs), wilder(pms), wilder(mms)
        dxs = []
        for tr_, pm_, mm_ in zip(trw, pmw, mmw):
            if tr_ == 0:
                continue
            pdi, mdi = 100 * pm_ / tr_, 100 * mm_ / tr_
            s = pdi + mdi
            dxs.append(100 * abs(pdi - mdi) / s if s else 0.0)
        if len(dxs) >= 14:
            adx = sum(dxs[:14]) / 14
            for x in dxs[14:]:
                adx = (adx * 13 + x) / 14
            out["adx"] = adx
            out["pdi"] = 100 * pmw[-1] / trw[-1] if trw[-1] else None
            out["mdi"] = 100 * mmw[-1] / trw[-1] if trw[-1] else None
    return out


# ------------------------------------------------------------------ main --

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--thai", type=int, default=80)
    ap.add_argument("--us", type=int, default=len(US_TICKERS))
    ap.add_argument("--no-bars", action="store_true")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--scorer", choices=("v1", "v2", "v3", "dividend-owner", "v1-no-quality", "bank"), default="v1",
                    help="v1 = live paper-track scorer (default, unchanged); "
                         "v2 = parallel-track: cyclical penalty + moat fix + mid-cycle valuation; "
                         "v3 = ablation: owner+valuation neutral 0.5; "
                         "dividend-owner = owner_alignment only; "
                         "v1-no-quality = v1 minus quality pillars; "
                         "bank = bank-native pillars for SET banks "
                         "(vi-bank-scorecard), v1 legs elsewhere")
    ap.add_argument("--json", type=Path, default=None)
    ap.add_argument("--md", type=Path, default=None)
    ap.add_argument("--fund-max-age", type=int, default=75,
                    help="refetch fundamentals cache older than N days "
                         "(0 = never expire, pre-2026-12-23 behavior)")
    ap.add_argument("--pit-dir", type=Path, default=None,
                    help="ingest fundamentals from a PIT store directory "
                         "(per-symbol JSON with quoteSummary + full "
                         "timeseries + pit.filing dates, built by "
                         "scripts/vi-set-pit-audit.py --emit-store) "
                         "instead of Yahoo; periods not yet publicly "
                         "filed are filtered out. Scoring/gates "
                         "unchanged; default live path unaffected")
    args = ap.parse_args()

    today = datetime.now().strftime("%Y-%m-%d")
    json_out = args.json or ROOT / "reports" / f"vi-score-{today}.json"
    md_out = args.md or ROOT / "reports" / f"vi-score-{today}.md"

    thai = thai_universe(args.thai, args.refresh)
    us = US_TICKERS[: args.us]
    universe = [(s, "TH") for s in thai] + [(s, "US") for s in us]
    print(f"universe: {len(thai)} TH + {len(us)} US = {len(universe)}", flush=True)

    y = None if args.pit_dir else Yahoo(refresh=args.refresh)
    cb = None if args.no_bars else _load_backtester()

    results = []
    for idx, (sym, region) in enumerate(universe):
        try:
            if args.pit_dir:
                rec = load_pit_fundamentals(args.pit_dir, sym)
            else:
                rec = fetch_fundamentals(y, sym, args.refresh,
                                         args.fund_max_age or None)
        except Exception as e:  # noqa: BLE001
            print(f"[{idx+1}/{len(universe)}] {sym}: FUNDAMENTALS FAIL {e}",
                  file=sys.stderr)
            continue
        m = compute_metrics(rec, scorer=args.scorer)
        if not m.get("price"):
            # dead symbol / no quoteSummary data
            print(f"[{idx+1}/{len(universe)}] {sym}: no price, skip",
                  file=sys.stderr)
            continue
        total, comps = score(m, region, args.scorer)
        iv, iv_fcf, iv_earn = intrinsic_value(m, region, args.scorer)
        px = m["price"]
        m["mos_flag"] = bool(iv and px <= MOS_RATIO * iv)
        m.update({
            "region": region, "score": round(total, 1),
            "components": {k: round(v, 3) for k, v in comps.items()},
            "iv": iv, "iv_fcf": iv_fcf, "iv_earn": iv_earn,
            "mos_ratio_actual": (px / iv) if iv else None,
        })
        if cb:
            try:
                bars = cb.fetch_bars(sym, BAR_START,
                                     datetime.now().strftime("%Y-%m-%d"),
                                     refresh=args.refresh)
                m.update(trend_metrics(bars))
            except Exception as e:  # noqa: BLE001
                m["trend_error"] = str(e)[:120]
        results.append(m)
        gate = "GATE" if (total >= GATE_SCORE and m["mos_flag"]) else "    "
        print(f"[{idx+1}/{len(universe)}] {gate} {sym:10s} score={total:5.1f} "
              f"px={px} iv={iv and round(iv,2)}", flush=True)

    # cross-sectional context for the report
    scored = sorted(results, key=lambda r: -r["score"])
    gated = [r for r in results
             if r["score"] >= GATE_SCORE and r["mos_flag"]]
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scorer": args.scorer,
        "universe": {"th": thai, "us": us},
        "gate": {"min_score": GATE_SCORE, "mos_ratio": MOS_RATIO,
                 "req_yield": REQ_YIELD},
        "n_scored": len(results),
        "n_gated": len(gated),
        "results": results,
        "ranked": [r["symbol"] for r in scored],
    }
    json_out.parent.mkdir(parents=True, exist_ok=True)
    json_out.write_text(json.dumps(payload, indent=1, default=str))
    write_markdown(md_out, payload, gated)
    print(f"\nwrote {json_out}\nwrote {md_out}")
    print(f"scored={len(results)} gated={len(gated)}")
    return 0


def _f(x, nd=2):
    return "—" if x is None else f"{x:.{nd}f}"


def _pctf(x):
    return "—" if x is None else f"{x*100:.1f}%"


def write_markdown(path: Path, payload: dict, gated: list) -> None:
    r = payload["results"]
    lines = [
        f"# VI-Quant Hybrid — Phase 0 scorecard ({payload['generated_at'][:10]})"
        + (f" — scorer {payload.get('scorer', 'v1')}"
           if payload.get("scorer") != "v1" else ""),
        "",
        f"Universe: {len(payload['universe']['th'])} liquid SET names "
        f"(siamchart turnover rank) + {len(payload['universe']['us'])} US "
        f"large caps. Scored {payload['n_scored']}; "
        f"**{payload['n_gated']} pass the gate** (score≥60 AND price ≤ "
        f"{payload['gate']['mos_ratio']:.0%} of intrinsic value).",
        "",
        "Data: Yahoo quoteSummary + fundamentals-timeseries (crumb auth) "
        "for annual fundamentals; Yahoo chart API for prices/trend. "
        "Thai cash-flow statement module is gutted upstream — FCF comes "
        "from the timeseries endpoint. See "
        "docs/ssot/jobs/analysis/2026-12-12-vi-score-phase0.yml.",
        "",
        "## Gated candidates (score + MOS)",
        "",
        "| Sym | Region | Score | Price | IV | P/IV | FCF yld | ROE | NetD/EBITDA | "
        "Int cov | >200d | VI+/VI- | ADX |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for g in gated:
        vi_p, vi_m = g.get("vi_plus"), g.get("vi_minus")
        lines.append(
            f"| {g['symbol']} | {g['region']} | {g['score']:.0f} | "
            f"{_f(g.get('price'))} | {_f(g.get('iv'))} | "
            f"{_f(g.get('mos_ratio_actual'),2)} | {_pctf(g.get('fcf_yield'))} | "
            f"{_pctf(g.get('roe'))} | {_f(g.get('net_debt_ebitda'),1)} | "
            f"{_f(g.get('interest_coverage'),1)} | "
            f"{'Y' if g.get('above_200d') else 'n' if g.get('above_200d') is False else '—'} | "
            f"{_f(vi_p,2)}/{_f(vi_m,2)} | {_f(g.get('adx'),0)} |")
    lines += [
        "",
        "## Top 25 by score (regardless of gate)",
        "",
        "| Sym | Region | Score | Gate | Price | IV | P/IV | Components |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for g in sorted(r, key=lambda x: -x["score"])[:25]:
        passed = "PASS" if (g["score"] >= GATE_SCORE and g["mos_flag"]) else "—"
        comps = g.get("components") or {}
        comp_s = " ".join(f"{k[:4]}={v:.2f}" for k, v in comps.items())
        lines.append(
            f"| {g['symbol']} | {g['region']} | {g['score']:.0f} | {passed} | "
            f"{_f(g.get('price'))} | {_f(g.get('iv'))} | "
            f"{_f(g.get('mos_ratio_actual'),2)} | {comp_s} |")
    lines += [
        "",
        "## Dossiers — gated names",
        "",
    ]
    for g in gated:
        lines += [
            f"### {g['symbol']} ({g['region']}) — score {g['score']:.0f}",
            "",
            f"- Price { _f(g.get('price')) } | IV {_f(g.get('iv'))} "
            f"(FCF {_f(g.get('iv_fcf'))} / earn {_f(g.get('iv_earn'))}) | "
            f"P/IV {_f(g.get('mos_ratio_actual'),2)}",
            f"- ROE {_pctf(g.get('roe'))} | ROIC {_pctf(g.get('roic'))} | "
            f"op-margin CV {_f(g.get('op_margin_cv'),2)}",
            f"- Net debt/EBITDA {_f(g.get('net_debt_ebitda'),1)} | "
            f"interest coverage {_f(g.get('interest_coverage'),1)} | "
            f"FCF+ {_pctf(g.get('fcf_frac_pos'))} of {g.get('fcf_years')}y | "
            f"NI+ {_pctf(g.get('ni_frac_pos'))} of {g.get('ni_years')}y | "
            f"NI swing {_f(g.get('ni_swing'),1)}x",
            f"- Div yield {_pctf(g.get('dividend_yield'))} (5y avg "
            f"{_pctf(g.get('div5y_avg_yield'))}) | insiders "
            f"{_pctf(g.get('held_insiders'))} | P/E {_f(g.get('trailing_pe'),1)} | "
            f"P/B {_f(g.get('price_book'),2)}",
            f"- Trend: px {'>' if g.get('above_200d') else '<'}200d "
            f"({'rising' if g.get('sma200_rising') else 'flat/falling'}), "
            f"{'>' if g.get('above_200w') else '<'}200w, "
            f"VI+ {_f(g.get('vi_plus'),2)} vs VI- {_f(g.get('vi_minus'),2)}, "
            f"ADX {_f(g.get('adx'),0)}",
            f"- Components: " + " ".join(
                f"{k}={v:.2f}" for k, v in (g.get("components") or {}).items()),
            "",
            "> Scuttlebutt needed: moat durability, owner quality, "
            "earnings-quality flags (accruals), segment mix.",
            "",
        ]
    lines += [
        "## Known data gaps (Phase 0)",
        "",
        "- Yahoo `cashflowStatementHistory` module is gutted (netIncome "
        "only); FCF/OCF/debt series come from `fundamentals-timeseries` "
        "which itself lacks EBITDA, dividends-paid, and ROE fields — "
        "EBITDA≈EBIT+D&A, ROE computed, dividends proxied by yield.",
        "- Insider ownership exists for .BK (`heldPercentInsiders`) but "
        "US coverage is spotty; auditor churn has no free source.",
        "- Thai universe = top-80 by median daily turnover (siamchart "
        "EOD zip), not official SET50/SET100 constituent lists.",
        "- Intrinsic value is a crude FCF-yield heuristic (9% TH / 7% US "
        "required yield) — a screening device, not a DCF.",
        "- Fundamentals are current-snapshot only; Layer-4 honest "
        "backtest needs point-in-time archives (Phase 1+).",
        "",
    ]
    path.write_text("\n".join(lines))


if __name__ == "__main__":
    sys.exit(main())
