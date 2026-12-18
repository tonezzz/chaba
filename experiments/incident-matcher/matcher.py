#!/usr/bin/env python3
"""Incident->analog matcher core (OPS-2559 / card ops-incident-analog-matcher).

Pipeline per the card spec:
  1. fingerprint   — normalize any catalog event into the OPS-2558 schema
                     {event_type, geo, severity_band, exposure_classes,
                      market_regime}
  2. analogs       — k-NN over PAST events only (point-in-time)
  3. theory match  — a position pattern is traded only if its trailing
                     (walk-forward) stats are PROVED as of the event date
  4. position map  — exposure classes -> sector_map baskets -> tickers,
                     with groups.yaml ownership overlay
  5. wave rules    — entry at t0+entry_lag close, exit +exit_td close;
                     sizing from trailing hit-rate x |mean excess|
  6. backtest      — run_backtest.py replays every cataloged event

Catalogs adapted (all JSONL, append-mostly):
  tech-shock-events/catalog/events.jsonl      (96 US tech shocks, OPS-2490)
  fdi-sector-impact/catalog/events_{th,us}.jsonl   (FDI announcements)
  fdi-sector-impact/catalog/macro_events_th.jsonl  (MOC trade releases)
  fdi-sector-impact/catalog/news_events_{th,us}.jsonl
  <GEOPOLITICAL_CATALOG>                      (OPS-2558 — pending; see
      catalog/geopolitical_events.jsonl contract in README)

Prices:
  TH — <GOLD_DATA>/set_pit_stocks/<T>.csv + SET.csv index (read-only,
       path overridable via INCIDENT_MATCHER_TH_DATA env)
  US — data/us_prices/<T>.csv (fetch_us_prices.py, Yahoo adjclose)
  FX — <GOLD_DATA>/usd_thb.csv for the USDTHB pseudo-basket
"""
import json, os, math, glob
import numpy as np
import pandas as pd
import yaml

ROOT = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(ROOT, "..", ".."))
FDI = os.path.join(REPO, "experiments", "fdi-sector-impact")
TS = os.path.join(REPO, "experiments", "tech-shock-events")
GOLD_DATA = os.environ.get(
    "INCIDENT_MATCHER_TH_DATA",
    os.path.expanduser("~/CascadeProjects/chaba/experiments/"
                       "gold-thb-usd-causality/data"))
TH_PIT = os.path.join(GOLD_DATA, "set_pit_stocks")

SMAP = yaml.safe_load(open(os.path.join(FDI, "sector_map.yml")))
GROUPS = yaml.safe_load(open(os.path.join(
    REPO, "docs", "ssot", "trading", "groups.yaml")))

# OPS-2558 taxonomy slots — geopolitical catalog lands here when built.
GEOPOLITICAL_CATALOG = os.path.join(ROOT, "catalog",
                                    "geopolitical_events.jsonl")

# fingerprint geo buckets
GEO_REGION = {
    "TH": "TH", "US": "US", "CN": "CN", "JP": "JP", "KR": "KR",
    "TW": "TW", "VN": "VN", "SG": "ASEAN", "MY": "ASEAN",
    "ID": "ASEAN", "PH": "ASEAN", "EU": "EU", "UK": "EU",
    "DE": "EU", "FR": "EU", "RU": "ME_EU", "UA": "ME_EU",
    "IR": "ME", "IL": "ME", "SA": "ME", "AE": "ME",
    "IN": "SA", "PK": "SA", "BD": "SA", "GLOBAL": "GLOBAL",
}

SEVERITY_MAP = {  # event class / first_of_kind / lifecycle -> 1..3
    "incremental_refresh": 1, "announced": 1, "news_flow": 1,
    "approved": 2, "under_construction": 2, "commissioned": 2,
    "scaled_back": 1, "jv_project": 2, "fdi_investment": 2,
    "new_category_launch": 2, "first_commercial_milestone": 2,
    "mass_production_start": 2, "patent_breakthrough": 1,
    "hot_conflict": 3, "sanctions_export_controls": 3,
    "trade_tax_wall": 3, "accident_disaster": 2, "sovereign_stress": 3,
    "political_tension": 2, "moc_trade_monthly": 1, "bot_mpc": 2,
    "set_index_review": 2, "motor_show": 2, "fomc": 2,
}


def geo_region(country):
    return GEO_REGION.get((country or "").upper(), "OTHER")


# ---------------------------------------------------------------- catalogs

def _jlines(path):
    if not os.path.exists(path):
        return []
    out = []
    for line in open(path):
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def load_tech_shock():
    evs = []
    for e in _jlines(os.path.join(TS, "catalog", "events.jsonl")):
        roles = [{"name": c.get("name"), "ticker": c.get("ticker"),
                  "role": c.get("role"), "market": "us"}
                 for c in e.get("affected_companies", [])]
        evs.append({
            "id": e["id"], "date": e["date"], "catalog": "tech_shock",
            "event_type": "tech_shock",
            "subtype": e.get("class"), "geo": "US",
            "severity": SEVERITY_MAP.get(e.get("class"), 2),
            "direction": 0, "kind": "unscheduled",
            "sector_tags": e.get("affected_sectors", []),
            "roles": roles,
            "headline": f"{e.get('company')}: {e.get('product')}",
            "note": e.get("note"), "source": e.get("source"),
        })
    return evs


def load_fdi(mkt):
    evs = []
    for e in _jlines(os.path.join(FDI, "catalog", f"events_{mkt}.jsonl")):
        evs.append({
            "id": e["id"], "date": e["date"], "catalog": f"fdi_{mkt}",
            "event_type": "fdi_investment",
            "subtype": e.get("project_type"),
            "geo": geo_region(e.get("target_country")),
            "country": e.get("target_country"),
            "severity": SEVERITY_MAP.get(e.get("project_type"), 2),
            "direction": 0, "kind": "unscheduled",
            "sector_tags": e.get("sector_tags", []),
            "flow": e.get("direction"),  # inbound|outbound
            "lifecycle": e.get("lifecycle"),
            "first_of_kind": bool(e.get("first_of_kind")),
            "baskets": [], "roles": [],
            "headline": f"{e.get('investor')} -> {e.get('target_country')}: "
                        f"{e.get('target_sector')}",
            "note": e.get("note"), "source": e.get("source"),
        })
    return evs


def load_macro_th():
    evs = []
    for e in _jlines(os.path.join(FDI, "catalog", "macro_events_th.jsonl")):
        sign = (e.get("surprise") or {}).get("sign") or 0
        evs.append({
            "id": e["id"], "date": e["date"], "catalog": "macro_th",
            "event_type": "macro_release",
            "subtype": e.get("event_class"),
            "geo": "TH", "severity": SEVERITY_MAP.get(
                e.get("event_class"), 1),
            "direction": int(sign), "kind": e.get("kind", "scheduled"),
            "sector_tags": [], "baskets": e.get("baskets", []),
            "roles": [], "flags": e.get("flags", []),
            "headline": e.get("headline"), "note": e.get("note"),
            "source": e.get("source"),
        })
    return evs


def load_news(mkt):
    evs = []
    for e in _jlines(os.path.join(FDI, "catalog", f"news_events_{mkt}.jsonl")):
        dmap = e.get("dir_map") or {}
        # direction: bullish=+1 bearish=-1; dir_map tickers refine it
        d = {"bullish": 1, "bearish": -1}.get(e.get("direction"), 0)
        evs.append({
            "id": e["id"], "date": e["date"], "catalog": f"news_{mkt}",
            "event_type": "news_flow",
            "subtype": e.get("event_type"), "geo": "TH" if mkt == "th" else "US",
            "severity": SEVERITY_MAP.get("news_flow", 1),
            "direction": d, "kind": "unscheduled",
            "sector_tags": e.get("sector_tags", []),
            "baskets": e.get("baskets", []), "dir_map": dmap,
            "roles": [], "headline": e.get("headline"),
            "note": e.get("note"), "source": e.get("source"),
        })
    return evs


def load_geopolitical():
    """OPS-2558 contract: JSONL rows with {id,date,type,geo,severity,
    affected_sectors/exposure_classes,headline,source}. Returns [] until
    the geopolitical-risk-study card lands its catalog."""
    evs = []
    for e in _jlines(GEOPOLITICAL_CATALOG):
        evs.append({
            "id": e.get("id") or e.get("catalog_id"),
            "date": e["date"], "catalog": "geopolitical",
            "event_type": e.get("type") or "geopolitical",
            "subtype": None,
            "geo": geo_region(e.get("geography") or e.get("geo")),
            "severity": int(e.get("severity") or 2),
            "direction": int(e.get("direction") or 0),
            "kind": "unscheduled",
            "sector_tags": e.get("affected_sectors", []),
            "exposure_classes": e.get("affected_exposure_classes", []),
            "baskets": [], "roles": [],
            "headline": e.get("headline"), "note": e.get("note"),
            "source": e.get("source_url") or e.get("source"),
        })
    return evs


def load_all_events():
    evs = []
    evs += load_tech_shock()
    evs += load_fdi("th") + load_fdi("us")
    evs += load_macro_th()
    evs += load_news("th") + load_news("us")
    evs += load_geopolitical()
    evs.sort(key=lambda e: e["date"])
    return evs


# ---------------------------------------------------------------- prices

_bench_cache = {}


def bench_returns(mkt):
    """Benchmark daily log-return Series indexed by date."""
    if mkt in _bench_cache:
        return _bench_cache[mkt]
    if mkt == "th":
        df = pd.read_csv(os.path.join(TH_PIT, "SET.csv"),
                         parse_dates=["date"]).sort_values("date")
        s = df.set_index("date")["close"].astype(float)
    elif mkt == "us":
        df = pd.read_csv(os.path.join(ROOT, "data", "us_prices", "SPY.csv"),
                         parse_dates=["date"]).sort_values("date")
        s = df.set_index("date")["adjclose"].astype(float)
    else:
        raise ValueError(mkt)
    s = s[~s.index.duplicated()]
    r = np.log(s / s.shift(1)).dropna()
    _bench_cache[mkt] = r
    return r


def bench_dates(mkt):
    return bench_returns(mkt).index


def t0_index(mkt, datestr):
    """First benchmark trading day >= event date -> positional index."""
    bd = bench_dates(mkt)
    d = pd.Timestamp(datestr)
    i = int(np.searchsorted(bd.values, np.datetime64(d), side="left"))
    return i if i < len(bd) else None


def px_series_th(t, cal):
    p = os.path.join(TH_PIT, f"{t}.csv")
    if not os.path.exists(p):
        return None
    df = pd.read_csv(p, parse_dates=["date"]).sort_values("date")
    s = df.set_index("date")["close"].astype(float)
    s = s[~s.index.duplicated()]
    return s.reindex(cal).ffill()


def px_series_us(t, cal):
    p = os.path.join(ROOT, "data", "us_prices",
                     t.replace("^", "_") + ".csv")
    if not os.path.exists(p):
        return None
    df = pd.read_csv(p, parse_dates=["date"]).sort_values("date")
    s = df.set_index("date")["adjclose"].astype(float)
    s = s[~s.index.duplicated()]
    return s.reindex(cal).ffill()


def stock_ret_th(t):
    s = px_series_th(t, bench_dates("th"))
    return None if s is None else np.log(s / s.shift(1))


def stock_ret_us(t):
    s = px_series_us(t, bench_dates("us"))
    return None if s is None else np.log(s / s.shift(1))


_basket_cache = {}


def basket_returns_th(name, members=None):
    """EW daily log return of a TH sector_map basket (or raw ticker list)."""
    key = ("th", name, tuple(members or []))
    if key in _basket_cache:
        return _basket_cache[key]
    tickers = members if members is not None else SMAP["th"].get(name, [])
    if name == "USDTHB":
        df = pd.read_csv(os.path.join(GOLD_DATA, "usd_thb.csv"),
                         parse_dates=["date"]).sort_values("date")
        s = df.set_index("date")["close"].astype(float)
        s = s[~s.index.duplicated()].reindex(bench_dates("th")).ffill()
        r = np.log(s / s.shift(1))
        _basket_cache[key] = r
        return r
    if name in ("SET", "SET50", "SET100", "SETHD", "MAI"):
        s = px_series_th(name, bench_dates("th"))
        r = np.log(s / s.shift(1)) if s is not None else None
        _basket_cache[key] = r
        return r
    cal = bench_dates("th")
    rets = {}
    for t in tickers:
        px = px_series_th(t, cal)
        if px is not None and px.notna().sum() > 100:
            rets[t] = np.log(px / px.shift(1))
    if not rets:
        _basket_cache[key] = None
        return None
    R = pd.DataFrame(rets)
    min_mem = max(1, int(math.ceil(len(rets) / 2)))
    n_ok = R.notna().sum(axis=1)
    r = R.mean(axis=1, skipna=True).where(n_ok >= min_mem)
    _basket_cache[key] = r
    return r


def basket_returns_us(name):
    """US 'basket' = single ETF/ticker adjclose log return."""
    key = ("us", name)
    if key in _basket_cache:
        return _basket_cache[key]
    s = px_series_us(name, bench_dates("us"))
    r = np.log(s / s.shift(1)) if s is not None else None
    _basket_cache[key] = r
    return r


# sector_tags -> basket expansion (fdi-sector-impact convention)
TAG2BASKET = {
    "data_center": ["power", "construction", "estates", "utilities",
                    "banks"],
    "power": ["power", "utilities"], "utilities": ["utilities", "power"],
    "power_generation": ["power", "utilities", "banks"],
    "auto_assembly": ["autos", "construction", "estates", "operations"],
    "ev_parts": ["autos", "electronics", "fitout", "construction",
                 "estates", "suppliers"],
    "ev_battery_cells": ["electronics", "autos", "fitout", "construction",
                         "estates", "power", "suppliers"],
    "ev_inverters": ["autos", "fitout", "electronics", "construction",
                     "estates"],
    "ev_battery": ["autos", "electronics", "fitout", "construction",
                   "estates", "power"],
    "auto_steel_cord": ["suppliers", "autos", "construction"],
    "smart_appliances": ["electronics", "operations", "construction",
                         "estates", "fitout"],
    "pcb_materials": ["electronics", "suppliers", "construction",
                      "estates"],
    "semiconductor_fab": ["electronics", "construction", "estates",
                          "power"],
    "semiconductor_packaging": ["electronics", "construction", "estates"],
    "lcd_manufacturing": ["electronics", "construction", "estates"],
    "building_materials": ["construction", "suppliers", "operations"],
    "plastic_packaging": ["suppliers", "operations"],
    "consumer_electrical": ["operations", "electronics", "logistics"],
    "food_processing": ["operations", "suppliers", "logistics"],
    "petrochemical": ["utilities", "suppliers", "power"],
    "telecom": ["telecom", "power"],
    "healthcare": ["healthcare", "operations"],
    "tourism": ["tourism", "operations", "logistics"],
    "general_manufacturing": ["construction", "fitout", "estates",
                              "operations", "banks"],
}

US_TAG2ETF = {
    "tech": ["XLK"], "industrials": ["XLI"], "materials": ["XLB"],
    "consumer_discretionary": ["XLY"], "consumer_staples": ["XLP"],
    "financials": ["XLF"], "energy": ["XLE"], "health_care": ["XLV"],
    "utilities": ["XLU"], "real_estate": ["XLRE"],
    "communication_services": ["XLC"],
}


def exposure_baskets_th(ev):
    """Event -> list of TH basket names."""
    if ev.get("baskets"):
        return [b for b in ev["baskets"]
                if b in SMAP["th"] or b in ("SET", "SET50", "SET100",
                                            "SETHD", "MAI", "USDTHB")]
    out = []
    for tg in ev.get("sector_tags", []):
        for b in TAG2BASKET.get(tg, []):
            if b not in out and b in SMAP["th"]:
                out.append(b)
    return out


US_ETF_SET = {t for v in US_TAG2ETF.values() for t in v}


def exposure_baskets_us(ev):
    if ev.get("baskets"):
        return list(ev["baskets"])
    out = []
    for tg in ev.get("sector_tags", []):
        for b in US_TAG2ETF.get(tg, []):
            if b not in out:
                out.append(b)
    return out


# ---------------------------------------------------------------- fingerprint

def regime_at(mkt, datestr):
    """bull|neutral|bear from trailing 126td benchmark return (point-in-time)."""
    r = bench_returns(mkt)
    d = pd.Timestamp(datestr)
    hist = r[r.index < d].tail(126)
    if len(hist) < 60:
        return "unknown"
    tot = float(np.exp(hist.sum()) - 1)
    vol = float(hist.std() * math.sqrt(252))
    if tot > 0.10 and vol < 0.25:
        return "bull"
    if tot < -0.10 or vol > 0.35:
        return "bear"
    return "neutral"


def fingerprint(ev, mkt=None):
    mkt = mkt or ("th" if ev["geo"] == "TH" else "us")
    exposure = exposure_baskets_th(ev) if mkt == "th" else \
        exposure_baskets_us(ev)
    if ev["catalog"] == "tech_shock":
        exposure = sorted({r["role"] for r in ev.get("roles", [])}) or \
            ["announcer"]
    return {
        "event_type": ev["event_type"],
        "subtype": ev.get("subtype"),
        "geo": ev["geo"],
        "geo_region": geo_region(ev["geo"] if len(ev["geo"]) == 2
                                 else ev.get("country", "")),
        "severity": ev["severity"],
        "kind": ev["kind"],
        "exposure": exposure,
        "direction": ev.get("direction", 0),
        "regime": regime_at(mkt, ev["date"]),
        "catalog": ev["catalog"],
    }


# ---------------------------------------------------------------- analog kNN

def analog_distance(fp_a, fp_b):
    """Lower = more similar. Type dominates; geo/severity/regime/exposure tune."""
    d = 0.0
    if fp_a["event_type"] != fp_b["event_type"]:
        d += 1.0
    elif fp_a.get("subtype") != fp_b.get("subtype"):
        d += 0.15
    ga, gb = fp_a["geo_region"], fp_b["geo_region"]
    if ga != gb:
        d += 0.3 if (ga == "GLOBAL" or gb == "GLOBAL" or ga == gb) else 0.5
    d += 0.2 * abs(int(fp_a["severity"]) - int(fp_b["severity"]))
    if fp_a["regime"] != fp_b["regime"]:
        d += 0.15
    ea, eb = set(fp_a["exposure"]), set(fp_b["exposure"])
    if ea or eb:
        j = len(ea & eb) / max(1, len(ea | eb))
        d += 0.3 * (1 - j)
    if fp_a["kind"] != fp_b["kind"]:
        d += 0.1
    return d


def retrieve_analogs(fp, past_events, k=5, max_dist=2.5):
    """k nearest PAST events -> [(event, fingerprint, distance)].
    past_events = [(event, fingerprint)] already filtered to dates
    strictly before the query event by the caller."""
    scored = sorted(
        ((analog_distance(fp, pfp), ev, pfp) for ev, pfp in past_events),
        key=lambda x: x[0])
    return [(ev, pfp, dist) for dist, ev, pfp in scored
            if dist <= max_dist][:k]


# ---------------------------------------------------------------- ownership

def ownership_overlay(mkt, tickers):
    """groups.yaml lookup -> {ticker: {group_id, controller_type, role}}."""
    out = {}
    if mkt != "th":
        return out
    t2g = {}
    for g in GROUPS.get("groups", []):
        for m in g.get("members", []):
            t = m.get("ticker")
            if t:
                t2g[t] = {"group_id": g["group_id"],
                           "controller_type": g.get("controller_type"),
                           "member_role": m.get("role")}
    for t in tickers:
        if t in t2g:
            out[t] = t2g[t]
    return out


def basket_members_th(basket):
    return SMAP["th"].get(basket, [])


def basket_members_us(basket):
    return [basket]  # ETF-level
