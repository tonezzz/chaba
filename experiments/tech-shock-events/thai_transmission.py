#!/usr/bin/env python3
"""Thai-angle transmission test: do global tech shocks move SET electronics names?

For every catalog event, map the event date to the first SET trading day
(>= date, from the union of the Thai tickers' own calendars), then compute
market-model CARs for the SET electronics basket vs the SET index
(local data/set.csv pulled from tony-dell).

SET electronics basket (PIT-consistent subset of ETRON/COMM):
  DELTA.BK (Delta Electronics TH - power/ICT components)
  HANA.BK  (Hana Microelectronics - OSAT)
  KCE.BK   (KCE Electronics - components distribution)
  COM7.BK  (Com7 - IT retail; consumer-electronics channel)

Output: data/thai_transmission.csv (one row per event x name x window)
        plus printed summary grouped by whether the event's tech_type is
electronics-relevant (display_panel, smartphone, ai_chip, pc_chip,
semiconductor*, consumer_electronics, vr_ar, telecom_5g).
Run: .venv/bin/python thai_transmission.py
"""
import json, os
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
CAT = os.path.join(ROOT, "catalog", "events.jsonl")
PDIR = os.path.join(ROOT, "data", "us_prices")
SETIDX = os.path.join(ROOT, "data", "set.csv")
OUT = os.path.join(ROOT, "data")

NAMES = ["DELTA.BK", "HANA.BK", "KCE.BK", "COM7.BK"]
ELECTRONICS_TECH = {"display_panel", "smartphone", "ai_chip", "pc_chip",
                    "consumer_electronics", "vr_ar", "telecom_5g",
                    "consumer_audio", "wearable_health", "console_gaming",
                    "semiconductor", "semiconductor_process"}
WINDOWS = {"pre10": (-10, -1), "day0": (0, 0), "m1p1": (-1, 1),
           "m5p5": (-5, 5), "m5p20": (-5, 20), "m5p60": (-5, 60)}
EST_LO, EST_HI, MIN_EST = -60, -11, 30

def load(t):
    p = os.path.join(PDIR, t + ".csv")
    if not os.path.exists(p):
        return None
    df = pd.read_csv(p, parse_dates=["date"]).dropna(subset=["adjclose"])
    df = df.sort_values("date").reset_index(drop=True)
    df["ret"] = np.log(df["adjclose"] / df["adjclose"].shift(1))
    return df

def car(df, mkt, t0):
    est = df.iloc[t0 + EST_LO:t0 + EST_HI + 1]
    estm = mkt.iloc[t0 + EST_LO:t0 + EST_HI + 1]
    j = est[["ret"]].join(estm[["ret"]], lsuffix="_s", rsuffix="_m", how="inner").dropna()
    if len(j) < MIN_EST:
        return None
    b, a = np.polyfit(j["ret_m"].values, j["ret_s"].values, 1)
    out = {}
    for w, (lo, hi) in WINDOWS.items():
        i0, i1 = t0 + lo, t0 + hi
        if i0 < 1 or i1 >= len(df):
            out[w] = np.nan; continue
        seg = df.iloc[i0:i1 + 1][["ret"]].join(
            mkt.iloc[i0:i1 + 1][["ret"]], lsuffix="_s", rsuffix="_m", how="inner").dropna()
        if len(seg) == 0:
            out[w] = np.nan; continue
        out[w] = float(np.sum(seg["ret_s"].values - (a + b * seg["ret_m"].values)))
    return out

def main():
    events = [json.loads(l) for l in open(CAT) if l.strip()]
    # SET index
    idx = pd.read_csv(SETIDX)
    idx.columns = [c.strip().lower() for c in idx.columns]
    dcol = [c for c in idx.columns if "date" in c][0]
    ccol = [c for c in idx.columns if c in ("close", "c", "last")][0]
    idx = idx[[dcol, ccol]].rename(columns={dcol: "date", ccol: "close"})
    idx["date"] = pd.to_datetime(idx["date"])
    idx = idx.sort_values("date").reset_index(drop=True)
    idx["adjclose"] = idx["close"]
    idx["ret"] = np.log(idx["adjclose"] / idx["adjclose"].shift(1))
    idx_dates = idx["date"].values

    px = {n: load(n) for n in NAMES}
    # common SET calendar = index dates
    rows = []
    for e in events:
        ed = pd.Timestamp(e["date"])
        # catalog announcements are US/Europe-timed -> SET reacts the NEXT
        # trading day; use first SET trading day STRICTLY after event date
        fut = idx_dates[idx_dates > np.datetime64(ed)]
        if len(fut) == 0:
            continue
        t0d = fut[0]
        t0i = int(np.where(idx_dates == t0d)[0][0])
        if t0i < 70 or t0i + 61 >= len(idx):
            continue
        basket = {}
        for n in NAMES:
            df = px[n]
            if df is None:
                continue
            sub = df.set_index("date").reindex(idx["date"]).ffill().reset_index()
            sub.columns = ["date"] + list(sub.columns[1:])
            sub["ret"] = np.log(sub["adjclose"] / sub["adjclose"].shift(1))
            cars = car(sub, idx, t0i)
            if cars is None:
                continue
            for w, v in cars.items():
                rows.append({"event_id": e["id"], "date": e["date"], "name": n,
                             "tech_type": e["tech_type"], "class": e["class"],
                             "first_of_kind": e["first_of_kind"],
                             "electronics_event": e["tech_type"] in ELECTRONICS_TECH,
                             "window": w, "car": v})
            basket[n] = cars
        # equal-weight basket CAR per window
        for w in WINDOWS:
            vals = [basket[n][w] for n in basket if not np.isnan(basket[n][w])]
            if vals:
                rows.append({"event_id": e["id"], "date": e["date"], "name": "BASKET_EW",
                             "tech_type": e["tech_type"], "class": e["class"],
                             "first_of_kind": e["first_of_kind"],
                             "electronics_event": e["tech_type"] in ELECTRONICS_TECH,
                             "window": w, "car": float(np.mean(vals))})
    res = pd.DataFrame(rows)
    res.to_csv(os.path.join(OUT, "thai_transmission.csv"), index=False)

    b = res[(res.name == "BASKET_EW") & res.window.isin(["pre10", "day0", "m5p5", "m5p20", "m5p60"])]
    print("== SET electronics basket CAR by event electronics-relevance ==")
    for flag, g in b.groupby("electronics_event"):
        print(f"\nelectronics_event={flag}  n_events={g.event_id.nunique()}")
        for w, x in g.groupby("window"):
            print(f"  {w:6s} n={len(x):3d} mean={x.car.mean()*100:+6.2f}% med={x.car.median()*100:+6.2f}% |car|>2%:{(x.car.abs()>0.02).mean()*100:4.0f}%")
    # biggest SET-electronics moves
    print("\n== top |basket m5p20| ==")
    top = b[b.window == "m5p20"].reindex(b[b.window == "m5p20"].car.abs().sort_values(ascending=False).index).head(12)
    evmap = {e["id"]: e for e in events}
    for _, r in top.iterrows():
        e = evmap[r.event_id]
        print(f"  {r.event_id} {e['date']} {e['company'][:28]:28s} car={r.car*100:+7.2f}%  {e['product'][:50]}")
    # per-name breakdown for electronics events only
    print("\n== per-name mean CAR m5p20, electronics events only ==")
    pe = res[(res.window == "m5p20") & res.electronics_event & (res.name != "BASKET_EW")]
    print(pe.groupby("name").car.agg(["count", "mean", "median"]).to_string())

if __name__ == "__main__":
    main()
