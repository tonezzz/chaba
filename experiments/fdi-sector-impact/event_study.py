#!/usr/bin/env python3
"""Market-model event study for FDI/project announcements.

For every catalog event, compute CARs of the mapped sector-proxy baskets
vs the market benchmark (TH: SET index; US: SPY), windows per card spec:
[-5,0] pre-window, [0,5], [0,20], [0,63] (~3m), plus [-5,20], [-5,63],
[-5,126] for decay/chain-tempo analysis.

TH baskets = EW mean of siamchart .BK daily log returns (close-to-close;
no adjusted prices in the archive — dividends are small for SET and the
windows are short, disclosed in report). US baskets = single ETFs,
adjclose log returns.

Event -> t0 = first benchmark trading day >= event date.
Estimation window [-60,-11] trading days, min 30 obs (tech-shock
convention). Basket needs >= max(2, ceil(n_members/2)) members with a
finite return on a day to count that day.

Basket derivation:
  TH event: explicit "baskets" field, else sector_tags -> TAG2BASKET.
  US event: sector_tags -> US_TAG2ETF (GICS-ish ETF map).

Outputs:
  data/event_study_th.csv / data/event_study_us.csv  (event x basket x window)
  data/es_summary_th.json / data/es_summary_us.json
Run: .venv/bin/python event_study.py [th|us|all]
"""
import json, os, sys, math
import numpy as np
import pandas as pd
import yaml

ROOT = os.path.dirname(os.path.abspath(__file__))
SMAP = yaml.safe_load(open(os.path.join(ROOT, "sector_map.yml")))
CATDIR = os.path.join(ROOT, "catalog")
OUT = os.path.join(ROOT, "data")

WINDOWS = {
    "m5_0": (-5, 0), "d0": (0, 0), "p5": (0, 5), "p20": (0, 20),
    "p63": (0, 63), "m5p20": (-5, 20), "m5p63": (-5, 63),
    "m5p126": (-5, 126),
    # event-study standard [-1,+k] windows (card lab-cataloged-events-batch)
    "m1p1": (-1, 1), "m1p5": (-1, 5), "m1p21": (-1, 21),
}
EST_LO, EST_HI, MIN_EST = -60, -11, 30

TAG2BASKET = {
    "data_center": ["power", "construction", "estates", "utilities", "banks"],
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
    "pcb_materials": ["electronics", "suppliers", "construction", "estates"],
    "semiconductor_fab": ["electronics", "construction", "estates", "power"],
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

# chain tiers for the ordering test (TH baskets)
BASKET_TIER = {"estates": 0, "construction": 1, "suppliers": 1,
               "fitout": 2, "power": 2, "electronics": 2, "autos": 2,
               "operations": 3, "healthcare": 3, "tourism": 3,
               "logistics": 4, "utilities": 4, "banks": 4, "telecom": 4}


def load_bench_th():
    df = pd.read_csv(os.path.join(OUT, "set_stocks", "SET.csv"),
                     parse_dates=["date"]).sort_values("date") \
        .reset_index(drop=True)
    df["px"] = df["close"].astype(float)
    df["ret"] = np.log(df["px"] / df["px"].shift(1))
    return df


def load_bench_us():
    df = pd.read_csv(os.path.join(OUT, "us_prices", "SPY.csv"),
                     parse_dates=["date"]).sort_values("date") \
        .reset_index(drop=True)
    df["px"] = df["adjclose"].astype(float)
    df["ret"] = np.log(df["px"] / df["px"].shift(1))
    return df


def load_px_th(t, cal_dates):
    p = os.path.join(OUT, "set_stocks", t + ".csv")
    if not os.path.exists(p):
        return None
    df = pd.read_csv(p, parse_dates=["date"]).sort_values("date")
    s = df.set_index("date")["close"].astype(float)
    s = s[~s.index.duplicated()]
    sub = s.reindex(cal_dates).ffill()
    return sub


def load_px_us(t, cal_dates):
    p = os.path.join(OUT, "us_prices", t + ".csv")
    if not os.path.exists(p):
        return None
    df = pd.read_csv(p, parse_dates=["date"]).sort_values("date")
    s = df.set_index("date")["adjclose"].astype(float)
    s = s[~s.index.duplicated()]
    sub = s.reindex(cal_dates).ffill()
    return sub


def build_panels(mkt):
    """Return (bench_df, panels) where panels[basket] = pd.Series of EW
    daily log returns aligned to bench dates."""
    if mkt == "th":
        bench = load_bench_th()
        baskets = {b: ts for b, ts in SMAP["th"].items()}
        loader = load_px_th
        pxcol = "close"
    else:
        bench = load_bench_us()
        # us map is ETF->name; invert: each ETF is its own "basket"
        baskets = {t: [t] for t in SMAP["us"].keys()}
        loader = load_px_us
        pxcol = "adjclose"
    cal = bench["date"]
    panels = {}
    for b, tickers in baskets.items():
        pxs = {}
        for t in tickers:
            s = loader(t, cal)
            if s is not None and len(s.dropna()) > 100:
                s = s.copy()
                s.name = t
                pxs[t] = s
        if not pxs:
            continue
        P = pd.DataFrame(pxs)
        R = np.log(P / P.shift(1))
        min_mem = max(1, int(math.ceil(len(pxs) / 2)))
        n_ok = R.notna().sum(axis=1)
        basket_ret = R.mean(axis=1, skipna=True).where(n_ok >= min_mem)
        panels[b] = basket_ret
    return bench, panels


def car(basket_ret, bench_ret, t0_idx):
    est_b = basket_ret.iloc[t0_idx + EST_LO:t0_idx + EST_HI + 1]
    est_m = bench_ret.iloc[t0_idx + EST_LO:t0_idx + EST_HI + 1]
    j = pd.concat([est_b.rename("s"), est_m.rename("m")], axis=1).dropna()
    if len(j) < MIN_EST:
        return None
    b, a = np.polyfit(j["m"].values, j["s"].values, 1)
    out = {}
    n = len(basket_ret)
    for w, (lo, hi) in WINDOWS.items():
        i0, i1 = t0_idx + lo, t0_idx + hi
        if i0 < 1 or i1 >= n:
            out[w] = np.nan
            continue
        seg = pd.concat([basket_ret.iloc[i0:i1 + 1].rename("s"),
                         bench_ret.iloc[i0:i1 + 1].rename("m")],
                        axis=1).dropna()
        if len(seg) == 0:
            out[w] = np.nan
            continue
        ar = seg["s"].values - (a + b * seg["m"].values)
        out[w] = float(np.sum(ar))
    return out


def event_baskets(e, mkt):
    if e.get("baskets"):
        return [b for b in e["baskets"] if b in (SMAP["th"] if mkt == "th"
                                                else SMAP["us"])]
    if mkt == "th":
        out = []
        for tg in e.get("sector_tags", []):
            for b in TAG2BASKET.get(tg, []):
                if b not in out:
                    out.append(b)
        return out
    out = []
    for tg in e.get("sector_tags", []):
        for etf in US_TAG2ETF.get(tg, []):
            if etf not in out:
                out.append(etf)
    return out


def run(mkt):
    cat = os.path.join(CATDIR, f"events_{mkt}.jsonl")
    events = [json.loads(l) for l in open(cat) if l.strip()]
    bench, panels = build_panels(mkt)
    bench = bench.reset_index(drop=True)
    bench_ret = bench["ret"]
    bench_dates = bench["date"].values
    bmap = {d: i for i, d in enumerate(bench_dates)}

    rows, misses = [], []
    for e in events:
        ed = pd.Timestamp(e["date"])
        fut = bench_dates[bench_dates >= np.datetime64(ed)]
        if len(fut) == 0:
            misses.append((e["id"], "beyond-data")); continue
        t0 = fut[0]
        t0i = bmap[t0]
        if t0i < 70 or t0i + 127 >= len(bench):
            misses.append((e["id"], "window-edge")); continue
        for b in event_baskets(e, mkt):
            if b not in panels:
                misses.append((e["id"], b + ":no-panel")); continue
            cars = car(panels[b].reset_index(drop=True), bench_ret, t0i)
            if cars is None:
                misses.append((e["id"], b + ":est-fail")); continue
            for w, v in cars.items():
                rows.append({"event_id": e["id"], "date": e["date"],
                             "basket": b, "window": w, "car": v,
                             "direction": e["direction"],
                             "lifecycle": e["lifecycle"],
                             "value_thb": e.get("value_thb"),
                             "chain_position": e.get("chain_position"),
                             "investor_home": e.get("investor_home_country")})
    res = pd.DataFrame(rows)
    res.to_csv(os.path.join(OUT, f"event_study_{mkt}.csv"), index=False)

    summ = {"market": mkt.upper(), "n_events": len(events),
            "n_obs": int(len(res)), "n_misses": len(misses),
            "misses": misses[:300], "baskets": {}}
    focus_w = ["m5_0", "d0", "p5", "p20", "p63", "m5p20", "m5p63", "m5p126"]
    sub = res[res.window.isin(focus_w)] if len(res) else res
    for b, g in sub.groupby("basket"):
        summ["baskets"][b] = {
            "n_events": int(g.event_id.nunique()),
            "tier": BASKET_TIER.get(b),
            "windows": {w: {"n": int(len(x)),
                            "mean_car": float(x.car.mean()),
                            "median_car": float(x.car.median()),
                            "t": (float(x.car.mean() /
                                        (x.car.std() / math.sqrt(len(x))))
                                  if len(x) > 2 and x.car.std() else None)}
                        for w, x in g.groupby("window")}}
    # lifecycle split on p20
    summ["by_lifecycle_p20"] = {
        lc: {"n": int(len(x)), "mean": float(x.car.mean())}
        for lc, x in sub[(sub.window == "p20")].groupby("lifecycle")}
    json.dump(summ, open(os.path.join(OUT, f"es_summary_{mkt}.json"), "w"),
              indent=1)
    print(f"[{mkt}] events={len(events)} obs={len(res)} "
          f"misses={len(misses)}")
    for b, s in summ["baskets"].items():
        w20 = s["windows"].get("p20", {})
        w63 = s["windows"].get("p63", {})
        print(f"  {b:14s} n={s['n_events']:2d} tier={s['tier']} "
              f"p20 mean={w20.get('mean_car', 0)*100:+.2f}% "
              f"(t={w20.get('t')}) p63={w63.get('mean_car', 0)*100:+.2f}%")


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    for m in (["th", "us"] if which == "all" else [which]):
        run(m)
