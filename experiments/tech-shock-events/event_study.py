#!/usr/bin/env python3
"""Event-study engine for the tech-shock catalog.

Method (standard market-model event study):
  - event day t0 = first US trading day >= catalog date (SPY calendar)
  - estimation window: [-60,-11] trading days -> OLS alpha,beta of stock on SPY
  - abnormal return AR_d = r_stock_d - (alpha + beta*r_SPY_d), log returns on adjclose
  - CAR over windows relative to t0 (trading-day offsets):
      pre10  [-10,-1]   leakage / anticipation
      day0   [0,0]
      m1p1   [-1,1]
      m5p1   [-5,1]
      m5p5   [-5,5]
      m5p20  [-5,20]
      m5p60  [-5,60]
  - roles: announcer | peer | supplier | competitor | customer | partner | affiliated

Outputs:
  data/event_study.csv      one row per (event, ticker, window)
  data/summary.json         aggregates for the report
  data/announce_car.csv     per-event announcer summary
Run: .venv/bin/python event_study.py
"""
import json, os, math
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
CAT = os.path.join(ROOT, "catalog", "events.jsonl")
PDIR = os.path.join(ROOT, "data", "us_prices")
OUT = os.path.join(ROOT, "data")

WINDOWS = {
    "pre10": (-10, -1), "day0": (0, 0), "m1p1": (-1, 1),
    "m5p1": (-5, 1), "m5p5": (-5, 5), "m5p20": (-5, 20), "m5p60": (-5, 60),
}
EST_LO, EST_HI = -60, -11  # estimation window trading-day offsets
MIN_EST = 30

# tickers that trade outside the US but are Yahoo-fetchable; map catalog
# shorthand -> fetched ticker (files saved under the fetched name)
TICKER_ALIAS = {"HSI": "0660.HK"}

def canon(t):
    return TICKER_ALIAS.get(t, t)

def load_px(t):
    path = os.path.join(PDIR, canon(t).replace("^", "_") + ".csv")
    if not os.path.exists(path):
        return None
    df = pd.read_csv(path, parse_dates=["date"])
    df = df.dropna(subset=["adjclose"]).sort_values("date").reset_index(drop=True)
    if len(df) < 100:
        return None
    df["ret"] = np.log(df["adjclose"] / df["adjclose"].shift(1))
    return df

def car_for(df, mkt, t0_idx):
    """Return dict window->CAR or None. t0_idx = index of event day in df."""
    est = df.iloc[t0_idx + EST_LO:t0_idx + EST_HI + 1]
    estm = mkt.iloc[t0_idx + EST_LO:t0_idx + EST_HI + 1]
    common = est[["ret"]].join(estm[["ret"]], lsuffix="_s", rsuffix="_m", how="inner").dropna()
    if len(common) < MIN_EST:
        return None
    x, y = common["ret_m"].values, common["ret_s"].values
    # OLS y = a + b x
    b, a = np.polyfit(x, y, 1)
    out = {}
    for wname, (lo, hi) in WINDOWS.items():
        i0, i1 = t0_idx + lo, t0_idx + hi
        if i0 < 1 or i1 >= len(df):
            out[wname] = np.nan; continue
        seg = df.iloc[i0:i1 + 1]
        mseg = mkt.iloc[i0:i1 + 1]
        j = seg[["ret"]].join(mseg[["ret"]], lsuffix="_s", rsuffix="_m", how="inner").dropna()
        if len(j) == 0:
            out[wname] = np.nan; continue
        ar = j["ret_s"].values - (a + b * j["ret_m"].values)
        out[wname] = float(np.sum(ar))
    return out

def main():
    events = [json.loads(l) for l in open(CAT) if l.strip()]
    spy = load_px("SPY")
    spy_dates = spy["date"].values
    spy_map = {d: i for i, d in enumerate(spy_dates)}
    px_cache = {}
    def px(t):
        if t not in px_cache:
            px_cache[t] = load_px(t)
        return px_cache[t]

    rows, misses = [], []
    n_with_data = 0
    for e in events:
        edate = pd.Timestamp(e["date"])
        # first trading day >= event date
        fut = spy_dates[spy_dates >= np.datetime64(edate)]
        if len(fut) == 0:
            misses.append((e["id"], "event-date-beyond-data")); continue
        t0 = fut[0]
        t0_idx = spy_map[t0]
        # ticker -> role for this event
        mapping = {}
        for c in e["affected_companies"]:
            t = c.get("ticker")
            if t:
                mapping[t] = c["role"]
        for t, role in mapping.items():
            df = px(t)
            if df is None:
                misses.append((e["id"], t)); continue
            ft = canon(t)
            # non-US calendars (HK/BK) ride the SPY-calendar reindex+ffill below;
            # only skip if the series is mostly absent on US trading days
            # align stock calendar to SPY calendar: need rows on spy dates
            sub = df.set_index("date").reindex(spy_dates)
            # sparsity judged on the event neighborhood only (pre-IPO NaNs are
            # expected and handled by the estimation-window dropna -> est-fail)
            lo, hi = max(0, t0_idx - 300), min(len(spy_dates), t0_idx + 80)
            if sub["adjclose"].iloc[lo:hi].isna().mean() > 0.5:
                misses.append((e["id"], t + ":sparse")); continue
            sub = sub.ffill().reset_index()
            sub.columns = ["date"] + list(sub.columns[1:])
            sub["ret"] = np.log(sub["adjclose"] / sub["adjclose"].shift(1))
            if t0_idx < 70 or t0_idx + 61 >= len(sub):
                misses.append((e["id"], t + ":window-edge")); continue
            cars = car_for(sub, spy, t0_idx)
            if cars is None:
                misses.append((e["id"], t + ":est-fail")); continue
            n_with_data += 1
            for w, v in cars.items():
                rows.append({"event_id": e["id"], "date": e["date"], "ticker": t,
                             "role": role, "class": e["class"],
                             "first_of_kind": e["first_of_kind"],
                             "tech_type": e["tech_type"], "window": w, "car": v})
        # market CAR for context
        cars_m = car_for(spy, spy, t0_idx)  # SPY vs itself -> ~0, skip
    res = pd.DataFrame(rows)
    res.to_csv(os.path.join(OUT, "event_study.csv"), index=False)

    # ---- summary ----
    summ = {"n_events": len(events), "n_event_ticker_obs": n_with_data,
            "n_misses": len(misses), "misses": misses[:200]}
    # per-role x window mean CAR (only m5p* and pre10 + day0)
    focus = res[res.window.isin(["pre10", "day0", "m1p1", "m5p5", "m5p20", "m5p60"])]
    summ["by_role"] = {}
    for role, g in focus.groupby("role"):
        summ["by_role"][role] = {w: {"n": int(len(x)), "mean_car": float(x.car.mean()),
                                     "median_car": float(x.car.median()),
                                     "pct_abs_gt2": float((x.car.abs() > 0.02).mean())}
                                 for w, x in g.groupby("window")}
    # announcer only
    ann = focus[focus.role == "announcer"]
    summ["announcer"] = {w: {"n": int(len(x)), "mean_car": float(x.car.mean()),
                             "median_car": float(x.car.median()),
                             "pct_abs_gt2": float((x.car.abs() > 0.02).mean())}
                         for w, x in ann.groupby("window")}
    # class comparison on announcer m5p20
    summ["by_class_announcer_m5p20"] = {
        c: {"n": int(len(x)), "mean": float(x.car.mean())}
        for c, x in ann[ann.window == "m5p20"].groupby("class")}
    fok = ann[ann.window == "m5p20"]
    summ["first_of_kind_vs_not_m5p20"] = {
        "fok": {"n": int((fok.first_of_kind == True).sum()), "mean": float(fok[fok.first_of_kind == True].car.mean()) if (fok.first_of_kind == True).any() else None},
        "not_fok": {"n": int((fok.first_of_kind == False).sum()), "mean": float(fok[fok.first_of_kind == False].car.mean()) if (fok.first_of_kind == False).any() else None}}
    # top/bottom announcer moves m5p20
    a20 = ann[ann.window == "m5p20"].copy()
    summ["top_announcer_moves"] = a20.nlargest(10, "car")[
        ["event_id", "ticker", "date", "class", "car"]].to_dict("records")
    summ["bottom_announcer_moves"] = a20.nsmallest(10, "car")[
        ["event_id", "ticker", "date", "class", "car"]].to_dict("records")
    # peer/supplier/competitor means by class
    for cls in sorted(focus["class"].unique()):
        g = focus[(focus["class"] == cls) & (focus.role.isin(["peer", "supplier", "competitor"])) & (focus.window == "m5p20")]
        summ.setdefault("affected_by_class_m5p20", {})[cls] = {
            "n": int(len(g)), "mean_car": float(g.car.mean()) if len(g) else None}
    json.dump(summ, open(os.path.join(OUT, "summary.json"), "w"), indent=1)
    print(json.dumps({k: v for k, v in summ.items() if k != "misses"}, indent=1)[:4000])
    print(f"misses: {len(misses)} (first 10: {misses[:10]})")

if __name__ == "__main__":
    main()
