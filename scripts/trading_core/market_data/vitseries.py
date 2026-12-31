"""vitseries.py — VI-quant fundamentals-timeseries + dividend-adjusted
bars fetchers, extracted verbatim from scripts/trading/vi/vi-backtest.py
(card OPS-3707).

Same endpoints, cache layout and TTL semantics (OPS-3203); the only
change is that the cache root is a parameter (`data_dir`) instead of a
module constant, so vi-backtest.py and future tracks share one
implementation while keeping their own cache directories.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.parse
from pathlib import Path

from . import yahoo

USER_AGENT = yahoo.USER_AGENT
REQUEST_SLEEP = yahoo.REQUEST_SLEEP
CHUNK_DAYS = yahoo.CHUNK_DAYS
# Cache freshness window (OPS-3203): caches older than this are
# refetched on read. 400d covers an annual fundamentals cycle plus
# margin; PIT panel builders are unaffected — metrics_at gates on
# asOfDate+publication-lag, so newer rows are simply ineligible at old
# score_dates. Pass max_age_days=None for the legacy forever-cache
# behavior.
CACHE_MAX_AGE_DAYS = 400
BAR_START = "2020-01-01"          # div history + 200d SMA warmup for layer-2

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


def _raw(node) -> float | None:
    if not isinstance(node, dict):
        return None
    v = node.get("raw")
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _get_json(url: str, tries: int = 4) -> dict:
    return yahoo.get_json(url, tries=tries, user_agent=USER_AGENT)


def _ts_cache(data_dir: Path, sym: str) -> Path:
    return data_dir / "timeseries" / f"{yahoo.safe_sym(sym)}.json"


def _bar_cache(data_dir: Path, sym: str) -> Path:
    return data_dir / "bars" / f"{yahoo.safe_sym(sym)}.json"


def _cache_hit(path: Path, max_age_days: int | None,
               sym: str, kind: str):
    """Return parsed cache if fresh enough, else None. Age is file
    mtime (write time = fetch time); None max_age = legacy forever-
    cache. Stale hits are logged so silent staleness is visible
    (OPS-3203 — same failure class as OPS-3154's vi-score freeze)."""
    if max_age_days is None:
        return True
    age = yahoo.cache_age_days(path)
    if age is not None and age <= max_age_days:
        return True
    print(f"cache stale: {sym} {kind} age="
          f"{age if age is not None else 'unreadable'}d "
          f"> {max_age_days}d — refetching", file=sys.stderr)
    return False


def fetch_timeseries(data_dir: Path, sym: str, refresh: bool,
                     max_age_days: int | None = CACHE_MAX_AGE_DAYS
                     ) -> dict[str, dict[str, float]]:
    """{type: {asOfDate: value}} for annual types, merged across a recent
    window and a legacy window (the endpoint caps ~4-5 latest points per
    response, so older FYs need an earlier period2)."""
    path = _ts_cache(data_dir, sym)
    if path.exists() and not refresh \
            and _cache_hit(path, max_age_days, sym, "timeseries"):
        try:
            return json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            pass
    now = int(time.time())
    windows = [
        (yahoo.ts("2021-01-01"), now),          # recent FYs
        (yahoo.ts("2000-01-01"), yahoo.ts("2023-07-01")),  # legacy FYs
    ]
    merged: dict[str, dict[str, float]] = {}
    types = ",".join(TS_TYPES)
    for p1, p2 in windows:
        url = (yahoo.TS_API + urllib.parse.quote(sym, safe="")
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


def fetch_bars(data_dir: Path, sym: str, refresh: bool,
               max_age_days: int | None = CACHE_MAX_AGE_DAYS,
               bar_start: str | None = None) -> dict:
    """Daily bars {t,o,h,l,c,v,adj} + dividend events, cached.
    `bar_start` overrides BAR_START (callers like royal-group-study
    patch the module constant for longer history)."""
    path = _bar_cache(data_dir, sym)
    if path.exists() and not refresh \
            and _cache_hit(path, max_age_days, sym, "bars"):
        try:
            return json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            pass
    p1, p2 = yahoo.ts(bar_start or BAR_START), int(time.time())
    bars: dict[int, list] = {}
    divs: dict[int, float] = {}
    p = p1
    while p < p2:
        pe = min(p + CHUNK_DAYS * 86400, p2)
        url = (yahoo.CHART_API + urllib.parse.quote(sym, safe="")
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
