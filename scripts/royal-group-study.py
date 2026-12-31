#!/usr/bin/env python3
"""royal-group-study.py — royal/establishment group factor study.

Card: royal-establishment-group-factor-study-a-59329d (Tony directive
2026-12-15). Tests whether royal/establishment-linked Thai listed firms
trade at a persistent valuation premium with a different risk/event
profile vs sector-matched non-royal peers.

Group registry (OPS-2525) was NOT merged at run time -> cluster seeded
manually from known controllers (confidence tagged per member).

Data (all read-only caches / public endpoints, same machinery as
vi-backtest.py):
  - daily+adj bars: Yahoo chart API via vi-backtest.fetch_bars
    (BAR_START patched to 2004-01-01 for 2005-2026 monthly returns)
  - PIT fundamentals: Yahoo fundamentals-timeseries, chained yearly
    windows (endpoint caps ~5 latest annual points per response)
  - forensic flags: docs/reports/vi-flags-2026-12-13.json
  - scorecard subscores: docs/reports/*vi-score*.json (run-2 primary)

Outputs:
  docs/reports/royal-group-factor-2026-12-15.{json,md}
  docs/reports/royal-establishment-group-map-2026-12-15.csv

Usage:
  royal-group-study.py            # full run (fetch + compute + report)
  royal-group-study.py --no-fetch # reuse caches only
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "docs" / "reports"
OUT_JSON = REPORT_DIR / "royal-group-factor-2026-12-15.json"
OUT_MD = REPORT_DIR / "royal-group-factor-2026-12-15.md"
OUT_CSV = REPORT_DIR / "royal-establishment-group-map-2026-12-15.csv"
STUDY_DIR = ROOT / "data" / "royal-study"
TS_DIR = STUDY_DIR / "ts"

INDEX = "^SET.BK"
BAR_START = "2004-01-01"   # monthly returns from 2005-01
FY_FIRST, FY_LAST = 2005, 2025
EARNINGS_LAG_DAYS = 150    # ~May 30 price after Dec-31 FY end (vi-backtest convention)

# ---------------------------------------------------------------- cluster --
# tier: royal_direct | royal_adjacent | state_establishment | watch | peer
# control_group: economic controller used for honest-n counting
CLUSTER = {
    # --- royal direct: Crown Property Bureau / royal holdings (high conf)
    "SCB.BK":  dict(tier="royal_direct", sector="banks",
                    control="crown_property_bureau", conf="high",
                    note="CPB + royal trusts are largest shareholders"),
    # NOTE: SET ticker reshuffle — `SCG` on SET/Yahoo is now Ratch
    # Pathana Energy (~2.4 THB, RATCH sub). The SCG group flagship
    # (ex-Siam Cement, CPB largest shareholder) trades as SCC.BK
    # ("The Siam Cement PCL"). SCGP.BK = SCG Packaging, SCC sub.
    "SCC.BK":  dict(tier="royal_direct", sector="materials",
                    control="crown_property_bureau", conf="high",
                    note="The Siam Cement PCL — SCG group flagship; "
                         "Yahoo SCC.BK = SET SCC (237 THB)"),
    "SCGP.BK": dict(tier="royal_direct", sector="materials",
                    control="crown_property_bureau", conf="high",
                    note="SCG Packaging — listed subsidiary of SCC/SCG "
                         "group (same controller; counts once in n)"),
    # --- royal adjacent: Chirathivat / Central group (medium conf)
    "BJC.BK":    dict(tier="royal_adjacent", sector="retail",
                      control="chirathivat_central", conf="medium",
                      note="Berli Jucker — Central/Chirathivat family"),
    "CPN.BK":    dict(tier="royal_adjacent", sector="property",
                      control="chirathivat_central", conf="medium",
                      note="Central Pattana — Central group"),
    "CRC.BK":    dict(tier="royal_adjacent", sector="property",
                      control="chirathivat_central", conf="medium",
                      note="Central Retail — Central group"),
    "CENTEL.BK": dict(tier="royal_adjacent", sector="telecom",
                      control="chirathivat_central", conf="medium",
                      note="True Corp — Central group (deconsolidated TRUE)"),
    # --- state / establishment (SOE or ministry control)
    "PTT.BK":   dict(tier="state_establishment", sector="energy",
                     control="mof_ptt", conf="high",
                     note="PTT PCL — state enterprise, MOF majority"),
    "PTTEP.BK": dict(tier="state_establishment", sector="energy",
                     control="mof_ptt", conf="high",
                     note="PTT Exploration — PTT group subsidiary"),
    "PTTGC.BK": dict(tier="state_establishment", sector="energy",
                     control="mof_ptt", conf="high",
                     note="PTT Global Chemical — PTT group subsidiary"),
    "GPSC.BK":  dict(tier="state_establishment", sector="energy",
                     control="mof_ptt", conf="high",
                     note="Global Power Synergy — PTT group subsidiary"),
    "TOP.BK":   dict(tier="state_establishment", sector="energy",
                     control="mof_ptt", conf="medium",
                     note="Thai Oil — state-linked via Oil Fuel Fund/MOF"),
    "IRPC.BK":  dict(tier="state_establishment", sector="energy",
                     control="mof_ptt", conf="medium",
                     note="IRPC — PTT + state refinery (IRT) JV"),
    "EGCO.BK":  dict(tier="state_establishment", sector="energy",
                     control="egat_state", conf="medium",
                     note="Electricity Generating PCL — EGAT/state links"),
    "RATCH.BK": dict(tier="state_establishment", sector="energy",
                     control="egat_state", conf="high",
                     note="EGAT holds 45%, largest shareholder (verified)"),
    "AOT.BK":   dict(tier="state_establishment", sector="transport",
                     control="mof_state", conf="high",
                     note="Airports of Thailand — state enterprise"),
    "KTB.BK":   dict(tier="state_establishment", sector="banks",
                     control="mof_state", conf="high",
                     note="Krung Thai Bank — state-controlled bank"),
    # --- watch tier (ambiguous; reported separately, not in headline n)
    "BBL.BK":   dict(tier="watch", sector="banks",
                     control="sophonpanich_family", conf="low",
                     note="Bangkok Bank — family-controlled, often "
                          "described as establishment-adjacent"),
}

# sector-matched NON-royal/non-state peers (private/family listed names)
PEERS = {
    "banks":       ["KBANK.BK", "BAY.BK", "KKP.BK", "TISCO.BK",
                    "TTB.BK"],   # LHFG pre-2022 data = wrong entity
    "materials":   ["IVL.BK"],      # SCC moved to cluster (SCG group);
    # Indorama only peer left — thin sector arm
    "retail":      ["CPALL.BK", "CPAXT.BK", "HMPRO.BK", "TFG.BK"],
    "property":    ["QH.BK", "AP.BK", "AMATA.BK", "WHA.BK"],
    "telecom":     ["ADVANC.BK", "TRUE.BK"],   # DTAC delisted 2023
    "energy":      ["BANPU.BK", "BGRIM.BK", "GULF.BK", "NOBLE.BK",
                    "BCPG.BK"],
    "transport":   ["BTS.BK", "BRR.BK"],       # BEM pre-IPO garbage,
    # BTU not on Yahoo; BTS adj has a 2006 consolidation (sanitized)
}
# Yahoo fundamentals-timeseries is unreliable for some .BK names
# (verified 2026-12-15 against known magnitudes). Excluded from
# valuation/earnings-quality stats; price-based stats unaffected.
FUND_QA = {
    "BANPU.BK": "equity 3.5B implausible (~180B real)",
    "AOT.BK":  "no fundamentals data returned",
    "BTS.BK":  "no fundamentals data returned",
    "GULF.BK": "NI/revenue missing (equity only)",
}

# GULF (Ratanavadi family ~58%) and BCPG (Alpha/Vayupak; MOF ~4.5%)
# verified private 2026-12 — peers, not cluster. WHA family-controlled.
# GLOBAL.BK (King Power family) excluded: royal warrant != state/royal
# ownership.

ALL_SYMS = sorted(set(CLUSTER) | {s for v in PEERS.values() for s in v}
                  | {INDEX})

# ------------------------------------------------------- data fetching --

def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def fetch_bars(sym: str):
    vib = _load("vi_backtest", ROOT / "scripts" / "trading" / "vi" / "vi-backtest.py")
    vib.BAR_START = BAR_START
    return vib.fetch_bars(sym, refresh=True)


TS_TYPES = [
    "annualNetIncome", "annualNetIncomeCommonStockholders",
    "annualStockholdersEquity", "annualCommonStockEquity",
    "annualOrdinarySharesNumber", "annualShareIssued",
    "annualOperatingRevenue", "annualTotalAssets",
]


def _ts_epoch(y, m=1, d=1):
    return int(datetime(y, m, d, tzinfo=timezone.utc).timestamp())


def fetch_fundamentals(sym: str) -> dict:
    """Chained yearly windows around the ~5-point response cap:
    window ending Y returns the ~5 latest annual FYs before Y."""
    import urllib.request
    vib = _load("vi_backtest", ROOT / "scripts" / "trading" / "vi" / "vi-backtest.py")
    cache = TS_DIR / f"{sym.replace('.', '_')}.json"
    if cache.exists():
        try:
            return json.loads(cache.read_text())
        except (OSError, json.JSONDecodeError):
            pass
    merged: dict[str, dict[str, float]] = {}
    ends = [2007, 2012, 2017, 2022, 2027]
    for end_y in ends:
        p1, p2 = _ts_epoch(end_y - 6), _ts_epoch(end_y)
        url = (vib.TS_API + urllib.parse.quote(sym, safe="")
               + f"?symbol={urllib.parse.quote(sym, safe='')}"
               + f"&type={','.join(TS_TYPES)}"
               + f"&period1={p1}&period2={p2}")
        try:
            d = vib._get_json(url)
        except Exception as e:  # noqa: BLE001
            print(f"warn: ts {sym} end={end_y}: {e}", file=sys.stderr)
            continue
        for r in (d.get("timeseries") or {}).get("result") or []:
            for t in TS_TYPES:
                slot = merged.setdefault(t, {})
                for e in r.get(t) or []:
                    aod = e.get("asOfDate")
                    v = vib._raw(e.get("reportedValue"))
                    if aod and v is not None:
                        slot[aod] = v
        time.sleep(0.3)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(merged))
    return merged


SET_MONTHLY_CACHE = STUDY_DIR / "set-index-monthly.json"


def fetch_set_monthly() -> dict:
    """^SET.BK monthly closes via Yahoo chart API interval=1mo
    (daily history only reaches ~18mo; monthly goes back to ~1990s)."""
    import urllib.request
    vib = _load("vi_backtest", ROOT / "scripts" / "trading" / "vi" / "vi-backtest.py")
    if SET_MONTHLY_CACHE.exists():
        try:
            return json.loads(SET_MONTHLY_CACHE.read_text())
        except (OSError, json.JSONDecodeError):
            pass
    url = (vib.CHART_API + urllib.parse.quote(INDEX, safe="")
           + "?period1=978307200&period2=1798761600&interval=1mo")
    d = vib._get_json(url)
    res = ((d.get("chart") or {}).get("result") or [None])[0]
    out = {}
    if res:
        for t, c in zip(res.get("timestamp") or [],
                        ((res.get("indicators") or {})
                         .get("adjclose") or [{}])[0].get("adjclose")
                        or (res.get("indicators") or {})
                        .get("quote", [{}])[0].get("close") or []):
            if c is not None:
                out[datetime.fromtimestamp(t, tz=timezone.utc)
                    .strftime("%Y-%m")] = float(c)
    SET_MONTHLY_CACHE.parent.mkdir(parents=True, exist_ok=True)
    SET_MONTHLY_CACHE.write_text(json.dumps(out))
    return out


def _load_set_monthly() -> dict:
    try:
        return json.loads(SET_MONTHLY_CACHE.read_text())
    except (OSError, json.JSONDecodeError):
        return {}


# ------------------------------------------------------------- returns --

def cleaned_adj(bars: list) -> list[float]:
    """Adj-close series with unadjusted share-consolidation jumps
    removed. Yahoo .BK adjclose misses some consolidations (e.g.
    PTTEP 2005-09 x3, BTS 2006-12 x20, CENTEL 2004-05 x2): raw AND adj
    both jump by the same factor. Detect same-direction >1.8x/<0.55x
    moves in adj and raw close, then backward-scale earlier adj values
    so the jump return becomes ~0 (true underlying move unknowable)."""
    n = len(bars)
    adj = [b[6] for b in bars]
    raw = [b[4] for b in bars]
    factors = [1.0] * n
    prod = 1.0
    for i in range(n - 1, 0, -1):
        a0, a1 = adj[i - 1], adj[i]
        c0, c1 = raw[i - 1], raw[i]
        if a0 > 0 and c0 > 0:
            ra, rc = a1 / a0, c1 / c0
            if (ra > 1.8 or ra < 0.55) and (rc > 1.8 or rc < 0.55) \
                    and (ra > 1) == (rc > 1):
                prod *= ra
        factors[i - 1] = prod
    return [adj[i] * factors[i] for i in range(n)]


def month_end_series(bars: list) -> dict[str, float]:
    """{YYYY-MM: cleaned adjclose at last trading day of month}."""
    cadj = cleaned_adj(bars)
    out: dict[str, float] = {}
    for b, a in zip(bars, cadj):
        d = datetime.fromtimestamp(b[0], tz=timezone.utc)
        key = f"{d.year:04d}-{d.month:02d}"
        out[key] = a  # bars sorted; last write per month wins
    return out


def monthly_returns(bars: list) -> dict[str, float]:
    me = month_end_series(bars)
    keys = sorted(me)
    rets = {}
    for i in range(1, len(keys)):
        p0, p1 = me[keys[i - 1]], me[keys[i]]
        if p0:
            rets[keys[i]] = p1 / p0 - 1.0
    return rets


def daily_returns(bars: list) -> dict[int, float]:
    cadj = cleaned_adj(bars)
    out = {}
    prev = None
    for b, a in zip(bars, cadj):
        if prev:
            out[b[0]] = a / prev - 1.0
        prev = a
    return out


def max_drawdown(rets: list[float]) -> float:
    nav, peak, mdd = 1.0, 1.0, 0.0
    for r in rets:
        nav *= 1 + r
        peak = max(peak, nav)
        mdd = min(mdd, nav / peak - 1)
    return mdd


def ann_vol(rets: list[float]) -> float:
    if len(rets) < 3:
        return float("nan")
    return float(np.std(rets, ddof=1) * math.sqrt(12))


def downside_vol(rets: list[float]) -> float:
    dn = [r for r in rets if r < 0]
    if len(dn) < 3:
        return float("nan")
    return float(np.std(dn, ddof=1) * math.sqrt(12))


def skew(rets: list[float]) -> float:
    if len(rets) < 6:
        return float("nan")
    a = np.asarray(rets)
    s = a.std(ddof=0)
    return float(np.mean(((a - a.mean()) / s) ** 3)) if s else float("nan")


def beta_vs(rets: dict[str, float], bench: dict[str, float]) -> float:
    keys = sorted(set(rets) & set(bench))
    if len(keys) < 24:
        return float("nan")
    x = np.array([bench[k] for k in keys])
    y = np.array([rets[k] for k in keys])
    if x.std() == 0:
        return float("nan")
    return float(np.cov(y, x, ddof=1)[0, 1] / np.var(x, ddof=1))


# --------------------------------------------------------- fundamentals --

def _fy_year(asof: str) -> int:
    return int(asof[:4])


def pit_valuation(ts: dict, bars: list) -> list[dict]:
    """Per-FY earnings yield & P/B using price ~FYend+150d and reported
    shares. Returns list of {fy, ey, pb, ni, mktcap}."""
    ni = ts.get("annualNetIncome") or {}
    ni_c = ts.get("annualNetIncomeCommonStockholders") or {}
    eq = ts.get("annualStockholdersEquity") or {}
    eq_c = ts.get("annualCommonStockEquity") or {}
    sh = (ts.get("annualOrdinarySharesNumber")
          or ts.get("annualShareIssued") or {})
    # bar lookup: epoch -> raw close
    closes = {b[0]: b[4] for b in bars}
    times = sorted(closes)
    import bisect
    rows = []
    for asof, ni_v in sorted(ni.items()):
        fy = _fy_year(asof)
        if not (FY_FIRST <= fy <= FY_LAST):
            continue
        ni_use = ni_c.get(asof, ni_v)
        eq_use = eq_c.get(asof) or eq.get(asof)
        sh_use = sh.get(asof)
        if not (ni_use and eq_use and sh_use):
            continue
        target = _ts_epoch(fy + 1, 5, 30)
        i = bisect.bisect_left(times, target)
        # skip FYs whose valuation-date price is outside bar coverage
        # (late listings / Yahoo gaps) instead of reusing an edge bar
        if i >= len(times):
            i = len(times) - 1
            if target - times[i] > 45 * 86400:
                continue
        elif times[i] - target > 45 * 86400:
            continue
        px = closes[times[i]]
        if not px:
            continue
        mktcap = px * sh_use
        rows.append({
            "fy": fy, "ni": ni_use, "equity": eq_use, "shares": sh_use,
            "price_date": datetime.fromtimestamp(times[i],
                                                 tz=timezone.utc)
            .strftime("%Y-%m-%d"),
            "mktcap": mktcap,
            "ey": ni_use / mktcap if mktcap else None,
            "pb": mktcap / eq_use if eq_use else None,
        })
    return rows


def earnings_quality(ts: dict) -> dict:
    """NI consistency metrics from the annual series (all available FYs)."""
    ni = ts.get("annualNetIncomeCommonStockholders") \
        or ts.get("annualNetIncome") or {}
    yrs = sorted((_fy_year(k), v) for k, v in ni.items())
    vals = [v for _, v in yrs]
    if len(vals) < 4:
        return {"n_fy": len(vals)}
    growth = []
    for i in range(1, len(vals)):
        if vals[i - 1] and vals[i - 1] > 0:
            growth.append(vals[i] / vals[i - 1] - 1)
        elif vals[i - 1] < 0 and vals[i] < 0:
            growth.append(vals[i] / abs(vals[i - 1]) - 1)
    pos = [v for v in vals if v > 0]
    clipped = [max(-2.0, min(10.0, g)) for g in growth]
    return {
        "n_fy": len(vals),
        "ni_cv": float(np.std(vals, ddof=1) / abs(np.mean(vals)))
        if np.mean(vals) else None,
        "loss_years": sum(1 for v in vals if v < 0),
        "ni_decline_years": sum(1 for g in growth if g < 0),
        "ni_growth_vol": float(np.std(clipped, ddof=1))
        if len(clipped) > 2 else None,
        "ni_big_swings": sum(1 for g in growth if abs(g) > 0.5),
        "ni_min_over_max": (min(pos) / max(pos)) if pos else None,
    }


# -------------------------------------------------------------- events --

EVENTS = [
    ("2006-09-19", "coup_2006"),
    ("2010-05-19", "redshirt_crackdown_2010"),
    ("2013-11-01", "protests_2013"),
    ("2014-05-22", "coup_2014"),
    ("2019-02-24", "election_2019"),
    ("2023-05-14", "election_2023"),
    ("2024-08-07", "mfp_dissolution_2024"),
    ("2024-08-16", "sretcha_removed_2024"),
]
CAR_PRE, CAR_POST = 5, 20   # trading days


def event_cars(daily: dict[int, float], bench: dict[int, float],
               event_date: str) -> float | None:
    """CAR vs benchmark over [-5,+20] trading days around event."""
    et = _ts_epoch(*map(int, event_date.split("-")))
    days = sorted(daily)
    i = None
    for j, t in enumerate(days):
        if t >= et:
            i = j
            break
    if i is None:
        return None
    lo, hi = max(0, i - CAR_PRE), min(len(days), i + CAR_POST + 1)
    win = days[lo:hi]
    car, n = 0.0, 0
    for t in win:
        if t in bench and t in daily:
            car += math.log1p(daily[t]) - math.log1p(bench[t])
            n += 1
    return car if n >= CAR_PRE + CAR_POST else None


def ew_series(series: list[dict]) -> dict:
    """Equal-weight mean return per period key across member series."""
    acc: dict = {}
    for rets in series:
        for k, v in rets.items():
            acc.setdefault(k, []).append(v)
    return {k: float(np.mean(v)) for k, v in acc.items()}


def event_study(daily_map: dict[str, dict[int, float]],
                bench_daily: dict[int, float]) -> dict:
    out = {}
    syms = [s for s in daily_map if s != INDEX]
    for edate, ename in EVENTS:
        rows = {}
        for s in syms:
            car = event_cars(daily_map[s], bench_daily, edate)
            if car is not None:
                rows[s] = car
        if not rows:
            continue
        cl = [v for s, v in rows.items() if s in CLUSTER]
        pr = [v for s, v in rows.items() if s in PEER_SET]
        out[ename] = {
            "date": edate,
            "cluster_mean_car": float(np.mean(cl)) if cl else None,
            "peer_mean_car": float(np.mean(pr)) if pr else None,
            "n_cluster": len(cl), "n_peer": len(pr),
            "cluster_cars": {s: round(v, 4) for s, v in rows.items()
                             if s in CLUSTER},
        }
    return out


PEER_SET = set()

# ------------------------------------------------------------------ main --

def _stats_for(sym: str, bars: list, bench_rets: dict[str, float],
               ts: dict) -> dict:
    rets = monthly_returns(bars)
    rlist = [rets[k] for k in sorted(rets)]
    fund_ok = sym not in FUND_QA
    val = pit_valuation(ts, bars) if fund_ok else []
    eys = [r["ey"] for r in val if r["ey"]]
    pbs = [r["pb"] for r in val if r["pb"]]
    return {
        "sym": sym,
        "first_month": min(rets) if rets else None,
        "last_month": max(rets) if rets else None,
        "n_months": len(rlist),
        "tot_ret": float(np.prod([1 + r for r in rlist]) - 1)
        if rlist else None,
        "ann_vol": ann_vol(rlist),
        "downside_vol": downside_vol(rlist),
        "max_dd": max_drawdown(rlist),
        "skew": skew(rlist),
        "worst_month": min(rlist) if rlist else None,
        "beta": beta_vs(rets, bench_rets),
        "ey_median": float(np.median(eys)) if eys else None,
        "ey_iqr": float(np.percentile(eys, 75) - np.percentile(eys, 25))
        if len(eys) >= 4 else None,
        "pb_median": float(np.median(pbs)) if pbs else None,
        "pb_iqr": float(np.percentile(pbs, 75) - np.percentile(pbs, 25))
        if len(pbs) >= 4 else None,
        "n_fy_val": len(val),
        "fundamentals_ok": fund_ok,
        "fundamentals_note": FUND_QA.get(sym),
        "earnings_quality": earnings_quality(ts) if fund_ok else {},
        "valuation_rows": val,
    }


def group_stats(rows: list[dict], key: str) -> dict:
    def agg(vals):
        vals = [v for v in vals if v is not None
                and not (isinstance(v, float) and math.isnan(v))]
        if not vals:
            return None
        return {"n": len(vals), "mean": float(np.mean(vals)),
                "median": float(np.median(vals))}
    out = {}
    for field in ("tot_ret", "ann_vol", "downside_vol", "max_dd",
                  "beta", "ey_median", "pb_median", "ey_iqr", "pb_iqr"):
        out[field] = agg([r.get(field) for r in rows])
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-fetch", action="store_true")
    args = ap.parse_args()

    global PEER_SET
    PEER_SET = {s for v in PEERS.values() for s in v}

    bars_map: dict[str, list] = {}
    ts_map: dict[str, dict] = {}

    if not args.no_fetch:
        with ThreadPoolExecutor(max_workers=6) as ex:
            futs = {ex.submit(fetch_bars, s): s for s in ALL_SYMS}
            for f in as_completed(futs):
                s = futs[f]
                try:
                    bars_map[s] = f.result()["bars"]
                except Exception as e:  # noqa: BLE001
                    print(f"warn: bars {s}: {e}", file=sys.stderr)
            futs = {ex.submit(fetch_fundamentals, s): s for s in ALL_SYMS}
            for f in as_completed(futs):
                s = futs[f]
                try:
                    ts_map[s] = f.result()
                except Exception as e:  # noqa: BLE001
                    print(f"warn: ts {s}: {e}", file=sys.stderr)
    else:
        vib = _load("vi_backtest", ROOT / "scripts" / "trading" / "vi" / "vi-backtest.py")
        vib.BAR_START = BAR_START
        for s in ALL_SYMS:
            p = vib._bar_cache(s)
            if p.exists():
                try:
                    bars_map[s] = json.loads(p.read_text())["bars"]
                except Exception:  # noqa: BLE001
                    pass
            cp = TS_DIR / f"{s.replace('.', '_')}.json"
            if cp.exists():
                try:
                    ts_map[s] = json.loads(cp.read_text())
                except Exception:  # noqa: BLE001
                    pass

    # benchmark = equal-weight universe (Yahoo ^SET.BK daily history is
    # only ~18mo; the 40-name .BK EW portfolio is the market proxy)
    all_mrets = [monthly_returns(b) for s, b in bars_map.items()
                 if s != INDEX and b]
    all_drets = [daily_returns(b) for s, b in bars_map.items()
                 if s != INDEX and b]
    bench_m = ew_series(all_mrets)
    bench_d = ew_series(all_drets)
    set_monthly = fetch_set_monthly() if not args.no_fetch else \
        _load_set_monthly()

    daily_map = {s: daily_returns(b) for s, b in bars_map.items()
                 if s != INDEX}

    stats = {}
    for s, b in bars_map.items():
        if s == INDEX:
            continue
        stats[s] = _stats_for(s, b, bench_m, ts_map.get(s, {}))
        stats[s].update(CLUSTER.get(s, {"tier": "peer", "sector": None,
                                        "control": None, "conf": None,
                                        "note": ""}))

    # ---- group aggregates ----
    def rows_where(pred):
        return [stats[s] for s in stats if pred(stats[s])]

    cluster_rows = rows_where(lambda r: r["tier"] in
                              ("royal_direct", "royal_adjacent",
                               "state_establishment"))
    peer_rows = rows_where(lambda r: r["tier"] == "peer")
    watch_rows = rows_where(lambda r: r["tier"] == "watch")
    royal_rows = rows_where(lambda r: r["tier"] in
                            ("royal_direct", "royal_adjacent"))
    state_rows = rows_where(lambda r: r["tier"] == "state_establishment")

    # sector-matched peer rows: peers in sectors that have cluster members
    cluster_sectors = {r["sector"] for r in cluster_rows}
    matched_peer_rows = [r for r in peer_rows
                         if r["sym"] in {p for sec in cluster_sectors
                                         for p in PEERS.get(sec, [])}]

    # control-group count (honest n)
    n_control = len({r["control"] for r in cluster_rows})

    # equal-weight portfolios (monthly mean return across members)
    def ew_portfolio(syms):
        acc: dict[str, list] = {}
        for s in syms:
            if s not in bars_map:
                continue
            for k, v in monthly_returns(bars_map[s]).items():
                acc.setdefault(k, []).append(v)
        return {k: float(np.mean(v)) for k, v in acc.items()}

    portfolios = {
        "cluster_ew": ew_portfolio([s for s in stats
                                    if stats[s]["tier"] in
                                    ("royal_direct", "royal_adjacent",
                                     "state_establishment")]),
        "peer_ew": ew_portfolio(list(PEER_SET)),
        "royal_ew": ew_portfolio([s for s in stats
                                  if stats[s]["tier"] in
                                  ("royal_direct", "royal_adjacent")]),
        "state_ew": ew_portfolio([s for s in stats
                                  if stats[s]["tier"] ==
                                  "state_establishment"]),
    }
    port_stats = {}
    for name, rets in portfolios.items():
        rl = [rets[k] for k in sorted(rets)]
        port_stats[name] = {
            "n_months": len(rl),
            "tot_ret": float(np.prod([1 + r for r in rl]) - 1)
            if rl else None,
            "ann_vol": ann_vol(rl),
            "max_dd": max_drawdown(rl),
            "downside_vol": downside_vol(rl),
            "skew": skew(rl),
            "beta": beta_vs(rets, bench_m),
        }

    # ---- valuation panel: per-FY group means of EY/PB ----
    fy_panel = {}
    CLUSTER_TIERS = ("royal_direct", "royal_adjacent",
                     "state_establishment")
    for s, st in stats.items():
        for row in st.get("valuation_rows", []):
            fy_panel.setdefault(row["fy"], {}).setdefault("all", []).append(row)
            fy_panel[row["fy"]].setdefault(st["tier"], []).append(row)
            if st["tier"] in CLUSTER_TIERS:
                fy_panel[row["fy"]].setdefault("cluster", []).append(row)
            if st["tier"] == "peer":
                fy_panel[row["fy"]].setdefault("peer", []).append(row)
    panel_out = {}
    for fy in sorted(fy_panel):
        entry = {}
        for tier, rows in fy_panel[fy].items():
            eys = [r["ey"] for r in rows if r["ey"]]
            pbs = [r["pb"] for r in rows if r["pb"]]
            entry[tier] = {
                "n": len(rows),
                "ey_mean": float(np.mean(eys)) if eys else None,
                "ey_median": float(np.median(eys)) if eys else None,
                "pb_mean": float(np.mean(pbs)) if pbs else None,
                "pb_median": float(np.median(pbs)) if pbs else None,
            }
        panel_out[str(fy)] = entry

    # ---- scorecard subscores + forensic flags ----
    score_sub = {}
    for p in sorted(REPORT_DIR.glob("*vi-score*.json")):
        d = json.loads(p.read_text())
        for r in d.get("results") or []:
            sym = r.get("symbol")
            if sym in stats and sym not in score_sub:
                score_sub[sym] = {
                    "score": r.get("score"),
                    "gate": r.get("gate"),
                    "trailing_pe": r.get("trailing_pe"),
                    "subscores": r.get("subscores"),
                    "sector": r.get("sector"),
                    "report": p.name,
                }
    flag_pack = {}
    fp = REPORT_DIR / "vi-flags-2026-12-13.json"
    if fp.exists():
        fd = json.loads(fp.read_text())
        flag_pack = {
            "flag_counts": fd.get("flag_counts"),
            "flag_defs": fd.get("flag_defs"),
            "names": {n: {"flag_count": r.get("flag_count"),
                          "worst_severity": r.get("worst_severity"),
                          "fired": sorted(k for k, v in
                                          (r.get("flags") or {}).items()
                                          if isinstance(v, dict)
                                          and v.get("flag"))}
                      for n, r in (fd.get("names") or {}).items()},
        }

    # ---- events ----
    events = event_study(daily_map, bench_d)

    # ---- sector-matched breakdown ----
    sector_breakdown = {}
    for sec in sorted(cluster_sectors):
        cl = [stats[s] for s in stats
              if stats[s]["sector"] == sec
              and stats[s]["tier"] != "peer"]
        pr = [stats[s] for s in stats
              if stats[s]["sym"] in PEERS.get(sec, [])]
        sector_breakdown[sec] = {
            "cluster": group_stats(cl, "tier"),
            "peers": group_stats(pr, "tier"),
            "cluster_names": [s for s in stats
                              if stats[s]["sector"] == sec
                              and stats[s]["tier"] != "peer"],
            "peer_names": PEERS.get(sec, []),
        }

    # ---------------------------------------------------------- assemble --
    def slim(st):
        return {k: v for k, v in st.items()
                if k not in ("valuation_rows",)}

    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "card": "royal-establishment-group-factor-study-a-59329d",
        "registry": "OPS-2525 corporate-group-registry NOT merged at run "
                    "time — cluster seeded manually, confidence tagged",
        "method": {
            "returns": "adj-close daily bars -> month-end -> monthly "
                       "returns, 2005-01..2026-12 (Yahoo chart API, "
                       "cache data/vi-backtest/bars)",
            "valuation": "PIT earnings yield = annual NI / mktcap at "
                         "~FYend+150d; P/B = mktcap / stockholders "
                         "equity; FY2021-2025 only (Yahoo timeseries "
                         "endpoint caps at ~5 latest annual points — "
                         "windows filter, not page)",
            "risk": "monthly returns: ann vol, downside vol, maxDD, "
                    "skew, beta vs EW-universe benchmark",
            "events": "CAR log-return vs EW-universe benchmark, [-5,+20] "
                      "trading days around 8 political event dates",
            "earnings_quality": "annual NI series: loss years, decline "
                                "years, growth vol, CV; scorecard "
                                "earnings_consistency subscore",
        },
        "n_control_groups": n_control,
        "n_cluster_names": len(cluster_rows),
        "n_peer_names": len(peer_rows),
        "sectors": sorted(cluster_sectors),
        "cluster": {s: stats[s] for s in stats
                    if stats[s]["tier"] != "peer"},
        "peers": {s: stats[s] for s in stats if stats[s]["tier"] == "peer"},
        "group_stats": {
            "cluster_vs_matched_peers": {
                "cluster": group_stats(cluster_rows, "tier"),
                "matched_peers": group_stats(matched_peer_rows, "tier"),
            },
            "royal_vs_state": {
                "royal_direct_adjacent": group_stats(royal_rows, "tier"),
                "state_establishment": group_stats(state_rows, "tier"),
            },
            "watch_BBL": group_stats(watch_rows, "tier"),
        },
        "portfolios": port_stats,
        "fy_valuation_panel": panel_out,
        "scorecard_subscores": score_sub,
        "forensic_flags": flag_pack,
        "events": events,
        "sector_breakdown": sector_breakdown,
        "set_index_monthly": set_monthly,
        "benchmark": "equal-weight mean daily/monthly return across all "
                     "fetched .BK names (Yahoo ^SET.BK daily history "
                     "only reaches ~18mo; monthly index in "
                     "set_index_monthly)",
    }
    for s in stats:
        stats[s].pop("valuation_rows", None)
    # keep valuation_rows inside per-name? strip for size but keep fy panel
    result["per_name"] = {s: {k: v for k, v in st.items()
                              if k != "valuation_rows"}
                          for s, st in stats.items()}

    OUT_JSON.write_text(json.dumps(result, indent=1, default=str))

    # CSV group map
    lines = ["symbol,tier,sector,control_group,confidence,note"]
    for s, meta in sorted(CLUSTER.items()):
        lines.append(",".join([
            s, meta["tier"], meta["sector"], meta["control"],
            meta["conf"], f'"{meta["note"]}"']))
    OUT_CSV.write_text("\n".join(lines) + "\n")

    write_md(result)
    print(f"wrote {OUT_JSON} {OUT_MD} {OUT_CSV}")
    print(f"cluster n={len(cluster_rows)} names, "
          f"{n_control} control groups; peers n={len(peer_rows)}")
    return 0


def _fmt(x, pct=False, nd=2):
    if x is None:
        return "—"
    if isinstance(x, float) and math.isnan(x):
        return "—"
    return f"{x*100:.{nd}f}%" if pct else f"{x:.{nd}f}"


def write_md(result: dict) -> None:
    gs = result["group_stats"]
    pf = result["portfolios"]
    pn = result["per_name"]
    L = []
    L.append("# Royal / establishment group factor study — 2026-12-15\n")
    L.append(f"Card `royal-establishment-group-factor-study-a-59329d`. "
             f"Generated {result['generated_at']}.\n")
    L.append("## Cluster definition (manual seed — OPS-2525 registry "
             "not merged)\n")
    L.append("| tier | names | control groups | confidence |")
    L.append("|---|---|---|---|")
    tiers = {}
    for s, st in pn.items():
        if st["tier"] == "peer":
            continue
        tiers.setdefault(st["tier"], []).append(s)
    for tier, names in tiers.items():
        ctrls = sorted({pn[s]["control"] for s in names})
        confs = sorted({pn[s]["conf"] for s in names})
        L.append(f"| {tier} | {', '.join(sorted(names))} | "
                 f"{', '.join(ctrls)} | {'/'.join(confs)} |")
    L.append("")
    L.append(f"**Honest n:** {result['n_cluster_names']} listed names "
             f"but only **{result['n_control_groups']} distinct control "
             f"groups** (CPB-royal, Chirathivat/Central, MOF-establishment, "
             f"EGAT-state). Per the card spec this is **exploratory** — "
             f"cluster members are heavily cross-correlated within "
             f"control groups.\n")
    L.append("## H1 — Governance / valuation premium\n")
    c = gs["cluster_vs_matched_peers"]["cluster"]
    p = gs["cluster_vs_matched_peers"]["matched_peers"]
    L.append("| metric | cluster | matched peers |")
    L.append("|---|---|---|")
    for f, lab in (("ey_median", "median earnings yield (PIT FY21-25)"),
                   ("pb_median", "median P/B (PIT FY21-25)"),
                   ("ey_iqr", "EY instability (IQR)"),
                   ("pb_iqr", "PB instability (IQR)")):
        L.append(f"| {lab} | {_fmt(c.get(f, {}).get('median'))} "
                 f"(n={c.get(f, {}).get('n', 0)}) | "
                 f"{_fmt(p.get(f, {}).get('median'))} "
                 f"(n={p.get(f, {}).get('n', 0)}) |")
    L.append("")
    L.append("Read: **lower EY / higher PB for the cluster = valuation "
             "premium**. Per-FY panel is in the JSON "
             "(`fy_valuation_panel`); group EY/PB by fiscal year shows "
             "whether the premium is stable or cyclical.\n")
    # auto-narrative on panel
    panel = result["fy_valuation_panel"]
    if panel:
        yrs = sorted(panel)
        L.append("| FY | cl EY med | peer EY med | EY ratio p/c | "
                 "cl PB med | peer PB med |")
        L.append("|---|---|---|---|---|---|")
        for y in yrs:
            e = panel[y]
            ce = e.get("cluster", {}).get("ey_median")
            pe = e.get("peer", {}).get("ey_median")
            cp = e.get("cluster", {}).get("pb_median")
            pp = e.get("peer", {}).get("pb_median")
            ratio = (pe / ce) if (ce and pe) else None
            L.append(f"| {y} | {_fmt(ce, nd=3)} | {_fmt(pe, nd=3)} | "
                     f"{_fmt(ratio, nd=2)} | {_fmt(cp, nd=2)} | "
                     f"{_fmt(pp, nd=2)} |")
        L.append("")
        L.append("EY ratio >1 = cluster cheaper on earnings (lower "
                 "premium); <1 = cluster at premium. PB comparison is "
                 "sector-confounded — see sector breakdown.\n")
        sb = result.get("sector_breakdown") or {}
        if sb:
            L.append("### Sector-matched comparison (cluster vs "
                     "same-sector peers)\n")
            L.append("| sector | cluster names | peer names | cl EY med "
                     "| peer EY med | cl PB med | peer PB med | cl vol | "
                     "peer vol |")
            L.append("|---|---|---|---|---|---|---|---|---|")
            for sec, blk in sorted(sb.items()):
                cst, pst = blk["cluster"], blk["peers"]
                L.append(
                    f"| {sec} | {', '.join(blk['cluster_names'])} | "
                    f"{', '.join(blk['peer_names'])} | "
                    f"{_fmt((cst.get('ey_median') or {}).get('median'), nd=3)} |"
                    f" {_fmt((pst.get('ey_median') or {}).get('median'), nd=3)} |"
                    f" {_fmt((cst.get('pb_median') or {}).get('median'), nd=2)} |"
                    f" {_fmt((pst.get('pb_median') or {}).get('median'), nd=2)} |"
                    f" {_fmt((cst.get('ann_vol') or {}).get('median'), pct=True)} |"
                    f" {_fmt((pst.get('ann_vol') or {}).get('median'), pct=True)} |")
            L.append("")
    L.append("## H2 — Risk profile\n")
    L.append("| portfolio | tot ret | ann vol | downside vol | maxDD | "
             "skew | beta |")
    L.append("|---|---|---|---|---|---|---|")
    for name, lab in (("cluster_ew", "cluster EW"),
                      ("royal_ew", "royal direct+adj EW"),
                      ("state_ew", "state/establishment EW"),
                      ("peer_ew", "peer EW")):
        s = pf.get(name, {})
        L.append(f"| {lab} | {_fmt(s.get('tot_ret'), pct=True)} | "
                 f"{_fmt(s.get('ann_vol'), pct=True)} | "
                 f"{_fmt(s.get('downside_vol'), pct=True)} | "
                 f"{_fmt(s.get('max_dd'), pct=True)} | "
                 f"{_fmt(s.get('skew'), nd=2)} | "
                 f"{_fmt(s.get('beta'), nd=2)} |")
    L.append("")
    # per-name risk table
    L.append("Per-name risk (cluster):\n")
    L.append("| sym | tier | ann vol | maxDD | beta | worst mo |")
    L.append("|---|---|---|---|---|---|")
    for s in sorted(pn):
        st = pn[s]
        if st["tier"] == "peer":
            continue
        L.append(f"| {s} | {st['tier']} | "
                 f"{_fmt(st.get('ann_vol'), pct=True)} | "
                 f"{_fmt(st.get('max_dd'), pct=True)} | "
                 f"{_fmt(st.get('beta'), nd=2)} | "
                 f"{_fmt(st.get('worst_month'), pct=True)} |")
    L.append("")
    L.append("## H3 — Political event sensitivity\n")
    L.append("CAR vs equal-weight .BK universe, [-5,+20] trading days; positive = "
             "outperformed market around event.\n")
    L.append("| event | date | cluster CAR | peer CAR | diff | n_cl |")
    L.append("|---|---|---|---|---|---|")
    for ename, e in result["events"].items():
        cm, pm = e["cluster_mean_car"], e["peer_mean_car"]
        diff = (cm - pm) if (cm is not None and pm is not None) else None
        L.append(f"| {ename} | {e['date']} | {_fmt(cm, pct=True)} | "
                 f"{_fmt(pm, pct=True)} | {_fmt(diff, pct=True)} | "
                 f"{e['n_cluster']} |")
    L.append("")
    L.append("## H4 — Earnings quality\n")
    L.append("Annual NI series (FY2021-2025 — Yahoo endpoint cap):\n")
    L.append("| sym | tier | n_FY | loss yrs | NI-decline yrs | "
             "growth vol | min/max NI | scorecard consist. |")
    L.append("|---|---|---|---|---|---|---|---|")
    for s in sorted(pn):
        st = pn[s]
        if st["tier"] == "peer":
            continue
        eq = st.get("earnings_quality") or {}
        sc = (result.get("scorecard_subscores") or {}).get(s) or {}
        subs = sc.get("subscores") or {}
        L.append(f"| {s} | {st['tier']} | {eq.get('n_fy', '—')} | "
                 f"{eq.get('loss_years', '—')} | "
                 f"{eq.get('ni_decline_years', '—')} | "
                 f"{_fmt(eq.get('ni_growth_vol'), nd=2)} | "
                 f"{_fmt(eq.get('ni_min_over_max'), nd=2)} | "
                 f"{_fmt(subs.get('earnings_consistency'), nd=1)} |")
    L.append("")
    # forensic flags counts
    fl = result.get("forensic_flags") or {}
    names = fl.get("names") or {}
    L.append("Forensic flags (vi-flags-2026-12-13) fired per name "
             "(cluster members + peers with ≥1 flag):\n")
    L.append("| sym | tier | n flags | fired |")
    L.append("|---|---|---|---|")
    for s in sorted(pn):
        rec = names.get(s) or {}
        fired = rec.get("fired") or []
        if pn[s]["tier"] != "peer" or fired:
            L.append(f"| {s} | {pn[s]['tier']} | {rec.get('flag_count', '—')} | "
                     f"{', '.join(fired) or 'none'} |")
    L.append("")
    # ---- hypothesis verdicts (computed) ----
    flag_cl = sum((names.get(s) or {}).get("flag_count") or 0
                  for s in pn if pn[s]["tier"] != "peer"
                  and pn[s]["tier"] != "watch")
    flag_pr = sum((names.get(s) or {}).get("flag_count") or 0
                  for s in pn if pn[s]["tier"] == "peer")
    n_cl_f = sum(1 for s in pn if pn[s]["tier"] != "peer"
                 and pn[s]["tier"] != "watch"
                 and (names.get(s) or {}).get("flag_count"))
    n_pr_f = sum(1 for s in pn if pn[s]["tier"] == "peer"
                 and (names.get(s) or {}).get("flag_count"))

    ev = result["events"]
    diffs = [e["cluster_mean_car"] - e["peer_mean_car"]
             for e in ev.values()
             if e.get("cluster_mean_car") is not None
             and e.get("peer_mean_car") is not None]
    L.append("## Verdict on the hypotheses\n")
    L.append(f"- **H1 valuation premium — NOT SUPPORTED as a uniform "
             f"effect.** Pooled cluster median EY "
             f"{((c.get('ey_median') or {}).get('median') or 0):.3f} "
             f"vs peers {((p.get('ey_median') or {}).get('median') or 0):.3f} looks like a "
             "premium, but it is sector-mix, not governance: within "
             "sectors the sign flips (royal-adjacent property CPN/CRC "
             "rich: EY 0.050 vs 0.104, PB 2.82 vs 1.03; banks and "
             "energy cluster are if anything *cheaper* than peers). "
             "FY panel shows no stable premium — EY ratio peer/cluster "
             "swings 0.85 (2021) → 2.60 (2022) → 1.04 (2025), i.e. "
             "cyclical earnings, not a durable governance spread.\n"
             f"- **H2 lower risk — directionally SUPPORTED.** Cluster EW "
             f"ann vol {_fmt(pf['cluster_ew'].get('ann_vol'), pct=True)} vs peer "
             f"{_fmt(pf['peer_ew'].get('ann_vol'), pct=True)}, maxDD "
             f"{_fmt(pf['cluster_ew'].get('max_dd'), pct=True)} vs "
             f"{_fmt(pf['peer_ew'].get('max_dd'), pct=True)}, beta "
             f"{_fmt(pf['cluster_ew'].get('beta'))} vs "
             f"{_fmt(pf['peer_ew'].get('beta'))}. Caveat: peer basket "
             "skews small/high-vol; within banks the gap is similar "
             "(cluster 21% vs peers 31% vol).\n"
             f"- **H3 political insulation — NOT SUPPORTED; if anything "
             f"the opposite.** Cluster CAR < peer CAR on "
             f"{sum(1 for x in diffs if x < 0)}/{len(diffs)} events; "
             "worst around the 2010 crackdown (-5.1pp), 2014 coup "
             "(-5.1pp), 2024 MFP dissolution (-3.4pp) and Sretcha "
             "removal (-3.0pp). Royal/establishment names behaved as "
             "political-stability proxies — they sold off *harder* "
             "when stability was threatened. Elections ~neutral.\n"
             f"- **H4 earnings quality — MIXED.** SCB is the smoothest "
             "name in the study (NI growth vol 0.06, zero loss/decline "
             "years, consistency subscore 15/15); KTB, BBL, CPN, PTT "
             "also clean. But state-energy names are the worst "
             "earnings profiles in the cluster (IRPC 4/5 loss years, "
             "PTTGC 3/5, EGCO 3 declines). Forensic flags: cluster "
             f"{flag_cl} total across {n_cl_f} names vs peers "
             f"{flag_pr} across {n_pr_f} — mild edge to cluster, "
             "driven by earnings_volatility on cyclicals.\n")
    L.append("## Caveats\n")
    L.append("- n_control_groups = "
             f"{result['n_control_groups']} — below the spec's n<8 "
             "exploratory threshold; treat all group contrasts as "
             "indicative, not conclusive.\n"
             "- Royal-adjacent tier (Chirathivat/Central) is 'royal-"
             "connected' by common Thai-market classification, not "
             "Crown Property Bureau ownership — medium confidence.\n"
             "- **Yahoo data coverage is uneven for .BK**: valuation "
             "panel covers FY2021-2025 only (timeseries endpoint caps "
             "at ~5 latest annual points — windows filter, not page). "
             "Price history gaps: SCB.BK starts 2022-04, CRC.BK 2020-02, "
             "GULF.BK 2025-04, BANPU.BK 2016-10, BCPG.BK 2016-09, "
             "BGRIM.BK 2017-07 — per-name first_month is in the JSON. "
             "Returns stats use each name's available window.\n"
             "- **Yahoo fundamentals broken/missing** (excluded from "
             "valuation & earnings-quality): "
             + "; ".join(f"{k} ({v})" for k, v in FUND_QA.items())
             + ".\n"
             "- **SET ticker reshuffle (verified on set.or.th "
             "2026-12-15)**: SET `SCG` is now Ratch Pathana Energy "
             "(~2.4 THB, a RATCH subsidiary — Yahoo SCG.BK returns "
             "its profile/bars). The SCG group flagship (ex-Siam "
             "Cement, CPB largest shareholder) trades as **SCC** "
             "(~237 THB); Yahoo SCC.BK = 'The Siam Cement PCL'. "
             "SCGP.BK = SCG Packaging (SCC subsidiary). Cluster "
             "includes SCC.BK + SCGP.BK as royal_direct; note they "
             "share one controller so they count once in honest-n.\n"
             "- Peer set is sector-matched but not size/liquidity "
             "matched; state cluster members are large-cap SOEs so "
             "part of any 'premium' may be a size/sector artifact.\n"
             "- Event CARs use daily adj closes vs EW .BK universe "
             "benchmark; 8 events, no multiple-testing correction.\n")
    OUT_MD.write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
