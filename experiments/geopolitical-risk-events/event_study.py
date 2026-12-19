#!/usr/bin/env python3
"""Event-study engine for the geopolitical-risk catalog (Phase 3 — DO NOT RUN
in the catalog-build card; code delivered for the study phase).

Method: market-model CAR, same windows as tech-shock-events/event_study.py.
Per-exchange calendars and benchmarks (HYPOTHESES.md):
  SET names  -> ^SET.BK benchmark on the SET trading calendar
  US names   -> SPY benchmark on the US trading calendar
Other exchanges in the matrix are rejected loudly (extend TICKER_ALIAS/
EXCHANGE_MODEL when needed).

Pairing (which companies are measured per event):
  --pairing exposure (default): company matches event when one of its
    exposure_channels "TYPE:SCOPE" entries has TYPE == event.type AND
    SCOPE resolves against the event — SCOPE matches if it is one of the
    event's sectors, a geography country, a countries_exposed entry, or a
    lowercase token found in the event title.
  --pairing all: every matrix company x every event (placebo/debug).

Outputs:
  data/event_study.csv    one row per (event, ticker, window)
  data/summary.json       aggregates by event type / sector / window
Run: python3 event_study.py [--pairing exposure|all]
"""
import argparse, json, os, re
import numpy as np
import pandas as pd
import yaml

ROOT = os.path.dirname(os.path.abspath(__file__))
CAT = os.path.join(ROOT, "catalog", "events.jsonl")
MATRIX = os.path.join(ROOT, "exposure-matrix.yaml")
PDIR_SET = os.path.join(ROOT, "data", "set_prices")
PDIR_US = os.path.join(ROOT, "data", "us_prices")
OUT = os.path.join(ROOT, "data")

WINDOWS = {
    "pre10": (-10, -1), "day0": (0, 0), "m1p1": (-1, 1),
    "m5p1": (-5, 1), "m5p5": (-5, 5), "m5p20": (-5, 20), "m5p60": (-5, 60),
}
EST_LO, EST_HI = -60, -11
MIN_EST = 30

# Permanent artifact screen (Phase-2.1 repair, card
# geopolitical-risk-phase21-catalog-repair): |daily log return| > 0.6 on
# adjclose (~1.8x price ratio in a day — impossible for these large caps;
# COVID-era airline moves top out ~0.5) marks a split/bonus print or bad
# tick, not a real move. fetch_prices.py now writes TR-adjusted adjclose
# for SET names so artifacts should be ~0 — this screen is the permanent
# guard for residual cases (Yahoo glitches, non-TR fallbacks, lineage
# seams, unrecorded corporate actions like the BANPU 2026-08-04 halt
# repricing).
#
# Screening is PER-WINDOW, not per-pair: an artifact inside the estimation
# span [t0-60, t0-11] poisons beta -> drop the pair; an artifact inside a
# post-event window invalidates only the windows containing it (windows
# nest, so e.g. a +47d crash kills m5p60 but not m5p20). Real extreme
# moves (PCG's -0.74 bankruptcy crash 2019-01-14) still trip the screen —
# that is the intended conservative behavior; the pair keeps every window
# whose span is clean.
ARTIFACT_LOG_RET = 0.6
ARTIFACT_HI = 60                    # max post-event window offset
MAX_FFILL_DAYS = 90                 # don't bridge calendar gaps > ~3mo
                                    # (e.g. CPAXT MAKRO->CPAXT lineage hole)


def artifact_mask(ret_values):
    """Elementwise |log ret| > ARTIFACT_LOG_RET (NaN-safe)."""
    a = np.abs(np.asarray(ret_values, dtype=float))
    return np.isfinite(a) & (a > ARTIFACT_LOG_RET)


def est_artifact(am, t0_idx):
    """True if the estimation span around t0 contains an artifact ret —
    the market-model beta would be poisoned, so the whole pair drops."""
    lo = max(0, t0_idx + EST_LO)
    hi = min(len(am), t0_idx + EST_HI + 1)
    return bool(am[lo:hi].any()) if hi > lo else False


def ffill_capped(sub, max_gap_days=MAX_FFILL_DAYS):
    """ffill adjclose without bridging calendar gaps > max_gap_days.

    `sub` is a DataFrame reindexed on the benchmark calendar (DatetimeIndex).
    Rows further than max_gap_days from the last valid adjclose stay NaN so
    returns/windows drop out instead of measuring a frozen price across a
    data hole (ticker lineage seams, long suspensions).
    """
    s = sub["adjclose"]
    last_valid = pd.Series(sub.index, index=sub.index).where(s.notna()).ffill()
    gap = (sub.index - last_valid).dt.days      # NaN before first valid obs
    filled = s.ffill()
    keep = s.notna() | (gap <= max_gap_days)
    out = sub.copy()
    out["adjclose"] = filled.where(keep)
    return out

# exchange -> (price dir, benchmark ticker, benchmark file)
EXCHANGE_MODEL = {
    "SET":    (PDIR_SET, "^SET.BK"),
    "NYSE":   (PDIR_US,  "SPY"),
    "NASDAQ": (PDIR_US,  "SPY"),
}
BENCH_FILE = {"^SET.BK": "_SET.BK.csv", "SPY": "SPY.csv"}


def load_px(path):
    if not os.path.exists(path):
        return None
    df = pd.read_csv(path, parse_dates=["date"])
    df = df.dropna(subset=["adjclose"]).sort_values("date").reset_index(drop=True)
    if len(df) < 100:
        return None
    df["ret"] = np.log(df["adjclose"] / df["adjclose"].shift(1))
    return df


def px_path(pdir, t):
    return os.path.join(pdir, t.replace("^", "_") + ".csv")


def car_for(df, mkt, t0_idx, art=None):
    est = df.iloc[t0_idx + EST_LO:t0_idx + EST_HI + 1]
    estm = mkt.iloc[t0_idx + EST_LO:t0_idx + EST_HI + 1]
    common = est[["ret"]].join(estm[["ret"]], lsuffix="_s", rsuffix="_m", how="inner").dropna()
    if len(common) < MIN_EST:
        return None
    x, y = common["ret_m"].values, common["ret_s"].values
    b, a = np.polyfit(x, y, 1)
    out = {}
    for wname, (lo, hi) in WINDOWS.items():
        i0, i1 = t0_idx + lo, t0_idx + hi
        if i0 < 1 or i1 >= len(df):
            out[wname] = np.nan; continue
        if art is not None and art[i0:i1 + 1].any():
            out[wname] = np.nan; continue   # artifact inside this window
        seg = df.iloc[i0:i1 + 1]
        mseg = mkt.iloc[i0:i1 + 1]
        j = seg[["ret"]].join(mseg[["ret"]], lsuffix="_s", rsuffix="_m", how="inner").dropna()
        if len(j) == 0:
            out[wname] = np.nan; continue
        ar = j["ret_s"].values - (a + b * j["ret_m"].values)
        out[wname] = float(np.sum(ar))
    return out


def scope_matches(scope, event):
    """Does an exposure_channels SCOPE token apply to this event?"""
    ev_sectors = set(event.get("sectors", []))
    ev_ctys = set(event.get("geography", {}).get("country", [])) | set(event.get("countries_exposed", []))
    title_l = event.get("title", "").lower()
    scope_l = scope.lower()
    # compound scopes like autos:CN-US -> split on ':' already done; also allow '-' parts
    parts = re.split(r"[:\-_/]", scope_l)
    return (scope_l in ev_sectors or scope_l in ev_ctys
            or scope_l in title_l
            or any(p in ev_sectors or p in ev_ctys or (len(p) > 3 and p in title_l) for p in parts if p))


ISO2 = set("""TH CN US JP KR VN MY KH LA MM SG ID PH IN AU GB DE FR IT ES NL BE CH SE NO DK FI PL
TR SA AE QA KW IQ IR IL JO EG LB SY YE LY TN DZ MA NG KE ET GH ZA ZM ZW AR BR MX CL CO PE VE EC BO
PK BD LK HK TW NZ CA RU UA BY KZ UZ AZ AM GE EU""".split())


def company_countries(c):
    """ISO-2 countries implied by a company's revenue_geography keys + asset_location."""
    out = set()
    keys = list(c.get("revenue_geography", {}).keys()) + list(c.get("asset_location", []))
    for k in keys:
        # split composite buckets like KH_LA_CN / US_EU_JP / ASIA_EX_TH
        for tok in re.split(r"[_\s\-]+", k):
            if tok in ISO2:
                out.add(tok)
    return out


def paired(companies, event, pairing):
    if pairing == "all":
        return list(companies)
    out = []
    etype = event["type"]
    ev_geo = set(event.get("geography", {}).get("country", []))
    affected = set(event.get("affected_ticker") or [])
    for c in companies:
        hit = False
        # accident_disaster: the attributed firm pairs directly via
        # affected_ticker (announcer leg of the H5 test); sector-vulnerable
        # names still pair through accident_disaster:* exposure channels.
        if etype == "accident_disaster" and c["ticker"] in affected:
            hit = True
        for ch in c.get("exposure_channels", []):
            if ":" not in ch:
                continue
            ctype, scope = ch.split(":", 1)
            if ctype == etype and scope_matches(scope, event):
                hit = True
                break
        # country-channel fallback: political_tension / sovereign_stress events
        # transmit through geography even when the channel scope is generic
        # (e.g. "regulatory", "TH") — pair on shared ISO countries.
        if not hit and etype in ("political_tension", "sovereign_stress"):
            cc = company_countries(c)
            if ev_geo & cc:
                hit = True
        if hit:
            out.append(c)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairing", choices=["exposure", "all"], default="exposure")
    a = ap.parse_args()

    events = [json.loads(l) for l in open(CAT) if l.strip()]
    matrix = yaml.safe_load(open(MATRIX))["companies"]

    # group companies by exchange model
    by_model = {}
    for c in matrix:
        model = EXCHANGE_MODEL.get(c["exchange"])
        if model is None:
            print(f"skip {c['ticker']}: unsupported exchange {c['exchange']}")
            continue
        by_model.setdefault(model, []).append(c)

    # load benchmarks + build per-model calendar
    models = {}
    for model, comps in by_model.items():
        pdir, bench_t = model
        bench_path = os.path.join(pdir, BENCH_FILE.get(bench_t, bench_t.replace("^", "_") + ".csv"))
        bench = load_px(bench_path)
        if bench is None:
            print(f"FATAL: benchmark {bench_t} missing at {bench_path} — run fetch_prices.py")
            continue
        models[model] = {"bench": bench, "companies": comps,
                         "dates": bench["date"].values,
                         "map": {d: i for i, d in enumerate(bench["date"].values)}}

    rows, misses = [], []
    for e in events:
        for model, m in models.items():
            pdir, bench_t = model
            edate = pd.Timestamp(e["date"])
            fut = m["dates"][m["dates"] >= np.datetime64(edate)]
            if len(fut) == 0:
                continue
            t0 = fut[0]
            t0_idx = m["map"][t0]
            for c in paired(m["companies"], e, a.pairing):
                t = c["ticker"]
                df = load_px(px_path(pdir, t))
                if df is None:
                    misses.append((e["id"], t + ":no-data")); continue
                # align stock calendar onto benchmark calendar
                sub = df.set_index("date").reindex(m["dates"])
                lo, hi = max(0, t0_idx - 300), min(len(m["dates"]), t0_idx + 80)
                if sub["adjclose"].iloc[lo:hi].isna().mean() > 0.5:
                    misses.append((e["id"], t + ":sparse")); continue
                sub = ffill_capped(sub)
                sub = sub.reset_index()
                sub.columns = ["date"] + list(sub.columns[1:])
                sub["ret"] = np.log(sub["adjclose"] / sub["adjclose"].shift(1))
                if t0_idx < 70 or t0_idx + 61 >= len(sub):
                    misses.append((e["id"], t + ":window-edge")); continue
                # permanent artifact screen: estimation-span hits drop the
                # pair; event-window hits NaN only the contaminated windows
                am = artifact_mask(sub["ret"].values)
                if est_artifact(am, t0_idx):
                    misses.append((e["id"], t + ":artifact")); continue
                cars = car_for(sub, m["bench"], t0_idx, art=am)
                if cars is None:
                    misses.append((e["id"], t + ":est-fail")); continue
                for w, v in cars.items():
                    rows.append({"event_id": e["id"], "date": e["date"], "ticker": t,
                                 "exchange": c["exchange"], "sectors": ",".join(c.get("sectors", [])),
                                 "type": e["type"], "severity": e["severity"],
                                 "cluster_id": e.get("cluster_id") or "",
                                 "geography": ",".join(e["geography"]["country"]),
                                 "window": w, "car": v})
    res = pd.DataFrame(rows)
    os.makedirs(OUT, exist_ok=True)
    res.to_csv(os.path.join(OUT, "event_study.csv"), index=False)

    summ = {"n_events": len(events), "pairing": a.pairing,
            "n_obs": len(res), "n_misses": len(misses), "misses": misses[:300]}
    focus = res[res.window.isin(["pre10", "day0", "m5p5", "m5p20", "m5p60"])] if len(res) else res
    summ["by_type"] = {}
    for t_, g in focus.groupby("type"):
        summ["by_type"][t_] = {w: {"n": int(len(x)), "mean_car": float(x.car.mean()),
                                   "median_car": float(x.car.median())}
                               for w, x in g.groupby("window")}
    json.dump(summ, open(os.path.join(OUT, "summary.json"), "w"), indent=1)
    print(json.dumps({k: v for k, v in summ.items() if k != "misses"}, indent=1)[:3000])
    print(f"misses: {len(misses)} (first 10: {misses[:10]})")


if __name__ == "__main__":
    main()
