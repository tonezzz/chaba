#!/usr/bin/env python3
"""Placebo control: are catalog-event CARs distinguishable from random dates?

For every (ticker) that appears in event_study.csv, draw N random valid
event-day indices (excluding +-40 trading days around ANY catalog event for
that ticker), compute the same market-model CARs, and compare distributions
vs the real event observations. Same for the SET electronics basket.

Run: .venv/bin/python placebo.py
"""
import json, os, sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import event_study as es
import thai_transmission as tt

ROOT = os.path.dirname(os.path.abspath(__file__))
PDIR = os.path.join(ROOT, "data", "us_prices")
OUT = os.path.join(ROOT, "data")
rng = np.random.default_rng(7)
N_PLACEBO = 8  # random dates per ticker

def placebo_us():
    res = pd.read_csv(os.path.join(OUT, "event_study.csv"))
    spy = es.load_px("SPY")
    spy_dates = spy["date"].values
    events = [json.loads(l) for l in open(es.CAT) if l.strip()]
    # real event t0 indices per ticker
    real_t0 = {}
    for e in events:
        fut = spy_dates[spy_dates >= np.datetime64(pd.Timestamp(e["date"]))]
        if len(fut):
            real_t0.setdefault(e["id"], int(np.where(spy_dates == fut[0])[0][0]))
    rows = []
    tickers = sorted(res.ticker.unique())
    for t in tickers:
        df = es.load_px(t)
        if df is None:
            continue
        sub = df.set_index("date").reindex(spy_dates).ffill().reset_index()
        sub.columns = ["date"] + list(sub.columns[1:])
        sub["ret"] = np.log(sub["adjclose"] / sub["adjclose"].shift(1))
        # forbidden zones: +-40d around every catalog event date (any ticker's event)
        forbidden = set()
        for e in events:
            fut = spy_dates[spy_dates >= np.datetime64(pd.Timestamp(e["date"]))]
            if len(fut):
                i = int(np.where(spy_dates == fut[0])[0][0])
                forbidden.update(range(max(0, i - 40), min(len(spy_dates), i + 41)))
        lo, hi = 70, len(sub) - 61
        valid = [i for i in range(lo, hi) if i not in forbidden]
        if len(valid) < N_PLACEBO:
            continue
        picks = rng.choice(valid, size=min(N_PLACEBO, len(valid)), replace=False)
        for i in picks:
            cars = es.car_for(sub, spy, int(i))
            if cars is None:
                continue
            for w, v in cars.items():
                rows.append({"ticker": t, "window": w, "car": v})
    p = pd.DataFrame(rows)
    p.to_csv(os.path.join(OUT, "placebo_us.csv"), index=False)
    # compare real vs placebo for each role (m5p20 + pre10)
    real = res[res.window.isin(["pre10", "day0", "m1p1", "m5p5", "m5p20", "m5p60"])]
    out = {}
    for w in ["pre10", "day0", "m1p1", "m5p5", "m5p20", "m5p60"]:
        rp = p[p.window == w].car
        rr = real[real.window == w].car
        # KS-like: compare means + share |car|>2%
        out[w] = {"real_n": int(len(rr)), "plac_n": int(len(rp)),
                  "real_mean": float(rr.mean()), "plac_mean": float(rp.mean()),
                  "real_med": float(rr.median()), "plac_med": float(rp.median()),
                  "real_abs2": float((rr.abs() > 0.02).mean()),
                  "plac_abs2": float((rp.abs() > 0.02).mean())}
    # by role m5p20
    out["by_role_m5p20"] = {}
    for role, g in real[real.window == "m5p20"].groupby("role"):
        out["by_role_m5p20"][role] = {"n": int(len(g)), "mean": float(g.car.mean()),
                                      "abs2": float((g.car.abs() > 0.02).mean())}
    pp = p[p.window == "m5p20"].car
    out["placebo_m5p20"] = {"n": int(len(pp)), "mean": float(pp.mean()),
                            "abs2": float((pp.abs() > 0.02).mean())}
    json.dump(out, open(os.path.join(OUT, "placebo_summary.json"), "w"), indent=1)
    print(json.dumps(out, indent=1))

def placebo_thai():
    idx_df = pd.read_csv(os.path.join(ROOT, "data", "set.csv"))
    idx_df.columns = [c.strip().lower() for c in idx_df.columns]
    idx_df = idx_df.rename(columns={"date": "date", "close": "close"})
    idx_df["date"] = pd.to_datetime(idx_df["date"])
    idx_df = idx_df.sort_values("date").reset_index(drop=True)
    idx_df["adjclose"] = idx_df["close"]
    idx_df["ret"] = np.log(idx_df["adjclose"] / idx_df["adjclose"].shift(1))
    idx_dates = idx_df["date"].values
    events = [json.loads(l) for l in open(es.CAT) if l.strip()]
    forbidden = set()
    for e in events:
        fut = idx_dates[idx_dates >= np.datetime64(pd.Timestamp(e["date"]))]
        if len(fut):
            i = int(np.where(idx_dates == fut[0])[0][0])
            forbidden.update(range(max(0, i - 40), min(len(idx_dates), i + 41)))
    px = {n: tt.load(n) for n in tt.NAMES}
    rows = []
    lo, hi = 70, len(idx_df) - 61
    valid = [i for i in range(lo, hi) if i not in forbidden]
    picks = rng.choice(valid, size=min(300, len(valid)), replace=False)
    for n in tt.NAMES:
        df = px[n]
        if df is None:
            continue
        sub = df.set_index("date").reindex(idx_df["date"]).ffill().reset_index()
        sub.columns = ["date"] + list(sub.columns[1:])
        sub["ret"] = np.log(sub["adjclose"] / sub["adjclose"].shift(1))
        for i in picks:
            cars = tt.car(sub, idx_df, int(i))
            if cars:
                rows.append({"name": n, "window": "m5p20", "car": cars["m5p20"]})
    p = pd.DataFrame(rows)
    p.to_csv(os.path.join(OUT, "placebo_thai.csv"), index=False)
    real = pd.read_csv(os.path.join(OUT, "thai_transmission.csv"))
    rr = real[(real.window == "m5p20") & real.electronics_event & (real.name != "BASKET_EW")].car
    pp = p.car
    print("THAI placebo m5p20: real_mean=%.4f plac_mean=%.4f real_abs2=%.3f plac_abs2=%.3f n=%d/%d" %
          (rr.mean(), pp.mean(), (rr.abs() > 0.02).mean(), (pp.abs() > 0.02).mean(), len(rr), len(pp)))

if __name__ == "__main__":
    placebo_us()
    placebo_thai()
