#!/usr/bin/env python3
"""Dividend ex-date event study (card ops-scheduled-events-alpha,
anomaly 4).

Events: experiments/trading-strategy-eval/corporate-actions-v1.jsonl
kind=cash_dividend (SET API XD + Yahoo merge; xdate = first session
trading ex-dividend). Prices: set_pit_stocks raw close; bench = SET
index. CAR engine: scheduled_events_lib.car (market model, est
[-60,-11], min 30 obs) — same convention as event_study.py.

Pre-registered hypotheses:
  H1 pre-ex run-up : CAR[m10_0] > 0  (dividend-capture buying into XD)
  H2 mechanical drop: CAR[d0] ~= -div_yield  (residual ~ 0)
  H3 over/under-drop: residual = CAR[d0] + div_yield != 0;
     under-drop names (residual>0) should drift up post-ex
  H4 post-ex drift : CAR[p5]/[p10]/[p20] sign follows residual sign
  H5 yield scaling : effects grow with div_yield tercile

Placebo: per event, same ticker CAR at t0 shifted +/-126 trading days
(not colliding with another xdate of that ticker) — controls ticker
and rough seasonality.

Run: ../../.venv-lab/bin/python research/dividend_exdate_study.py
Outputs: data/dividend_exdate_study.json + _events.csv
"""
import json
import math
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scheduled_events_lib as L  # noqa: E402

OUT = os.path.join(L.EXP, "data")
CA = os.path.join(L.EXP, "..", "trading-strategy-eval",
                  "corporate-actions-v1.jsonl")
PIT_CSV = os.path.join(L.DATA, "set_constituents_pit.csv")
WIN = {"m10_1": (-10, -1), "m5_1": (-5, -1), "m10_0": (-10, 0),
       "m5_0": (-5, 0), "d0": (0, 0), "p1": (0, 1),
       "p1x": (1, 1), "p5x": (1, 5), "p10x": (1, 10), "p20x": (1, 20),
       "p5": (0, 5), "p20": (0, 20), "m5p20": (-5, 20)}
SHIFT = 126


def load_events():
    rows = []
    for line in open(CA):
        d = json.loads(line)
        if d.get("kind") != "cash_dividend":
            continue
        if not d.get("xdate") or not d.get("dividend_thb"):
            continue
        if float(d["dividend_thb"]) <= 0:
            continue
        rows.append({"ticker": d["ticker"], "xdate": d["xdate"],
                     "div": float(d["dividend_thb"]),
                     "source": d.get("source", ""),
                     "ca_type": d.get("ca_type", "")})
    df = pd.DataFrame(rows).drop_duplicates(
        subset=["ticker", "xdate", "div"]).reset_index(drop=True)
    return df


def main():
    events = load_events()
    print(f"cash_dividend events: {len(events)} "
          f"({events['ticker'].nunique()} tickers)")

    bench = L.bench_frame("SET")
    cal = bench["date"]
    bidx = {d: i for i, d in enumerate(cal)}
    bpos = {pd.Timestamp(d): i for i, d in enumerate(cal)}
    bench_ret = bench["ret"].values

    # SET50 membership intervals for the liquid subset flag
    pit = pd.read_csv(PIT_CSV, parse_dates=["valid_from", "valid_to"])
    s50 = pit[pit["index"] == "SET50"]
    mem_iv = {}
    for _, r in s50.iterrows():
        mem_iv.setdefault(r["symbol"], []).append(
            (r["valid_from"], r["valid_to"]))

    def in_set50(t, dt):
        return any(a <= dt <= b for a, b in mem_iv.get(t, []))

    # per-ticker price + returns aligned to bench calendar
    cache = {}

    def series_for(t):
        """Returns (ret_series, px_array) or (None, None)."""
        if t in cache:
            return cache[t]
        s = L.load_px(t)
        out = (None, None)
        if s is not None:
            sub = s.reindex(cal).ffill()
            if sub.notna().sum() >= 200:
                px = sub.values.astype(float)
                ret = np.full(len(px), np.nan)
                ret[1:] = np.log(px[1:] / px[:-1])
                out = (pd.Series(ret, index=cal), px)
        cache[t] = out
        return out

    recs = []
    n_skip = {"no_px": 0, "no_t0": 0, "est_fail": 0, "edge": 0}
    for _, e in events.iterrows():
        t, xd = e["ticker"], pd.Timestamp(e["xdate"])
        ser, ser_px = series_for(t)
        if ser is None:
            n_skip["no_px"] += 1
            continue
        # t0 = first bench day >= xdate (xdate is itself a trading day)
        i0 = None
        for cand in (xd,):
            if cand in bpos:
                i0 = bpos[cand]
        if i0 is None:
            # first trading day after xdate
            later = [d for d in cal if d >= xd]
            if not later:
                n_skip["no_t0"] += 1
                continue
            i0 = bpos[later[0]]
        # require full estimation + post window
        if i0 - EST_LO_CHECK < 0 or i0 + 20 >= len(cal):
            n_skip["edge"] += 1
            continue
        # price before ex-date for yield
        j = i0 - 1
        px_before = None
        if j >= 0 and np.isfinite(ser_px[j]):
            px_before = ser_px[j]
        dy = (e["div"] / px_before) if px_before else np.nan

        # CAR on raw returns vs bench (bench_ret aligned to cal)
        br = pd.Series(bench_ret, index=cal)
        cars = L.car(ser, br, i0, WIN)
        if cars is None:
            n_skip["est_fail"] += 1
            continue
        # placebo: shifted t0 by +-SHIFT td (pick the side farther from
        # other xdates of same ticker)
        plac = {}
        for sgn, tag in ((-1, "m"), (1, "p")):
            j0 = i0 + sgn * SHIFT
            if 0 <= j0 < len(cal):
                c2 = L.car(ser, br, j0, WIN)
                if c2:
                    plac[tag] = c2
        recs.append({"ticker": t, "xdate": str(xd.date()),
                     "i0": i0, "div": e["div"], "div_yield": dy,
                     "in_set50": bool(in_set50(t, xd)),
                     "src": e["source"],
                     **{f"car_{k}": v for k, v in cars.items()},
                     **{f"plac_{k}_{w}": v for k, c in plac.items()
                        for w, v in c.items()}})

    df = pd.DataFrame(recs)
    print("events scored:", len(df), "skipped:", n_skip)
    df["resid_d0"] = df["car_d0"] + df["div_yield"]   # +ve = under-drop
    df["excess_m5"] = df["car_m5_1"]
    os.makedirs(OUT, exist_ok=True)
    df.to_csv(os.path.join(OUT, "dividend_exdate_events.csv"), index=False)

    def stat(col, sub=None, cluster=None):
        d = df if sub is None else sub
        v = d[col].values.astype(float)
        m, t, n = L.ols_t(v)
        out = {"col": col, "n": n, "mean": m, "t": t}
        if cluster is not None:
            cm, ct, cn = L.cluster_t(d[col].values, d[cluster].values)
            out["cluster_t"] = ct
            out["cluster"] = cluster
        return out

    res = {"n_events": len(df),
           "n_tickers": int(df["ticker"].nunique()),
           "span": [df["xdate"].min(), df["xdate"].max()],
           "skipped": n_skip,
           "tests": []}

    # H1 pre-ex run-up (excludes ex-day)
    for w in ("car_m10_1", "car_m5_1"):
        res["tests"].append(stat(w, cluster="xdate"))
    # H2/H3 ex-day: car_d0 vs -yield; residual
    res["tests"].append(stat("car_d0", cluster="xdate"))
    res["tests"].append(stat("div_yield", cluster="xdate"))
    res["tests"].append(stat("resid_d0", cluster="xdate"))
    # H4 post-ex drift (excludes ex-day: p1x..p20x)
    for w in ("car_p1x", "car_p5x", "car_p10x", "car_p20x"):
        res["tests"].append(stat(w, cluster="xdate"))
    # placebo versions (avg of m/p shifts at +-126td);
    # columns are named plac_<shift>_<window> e.g. plac_m_p5x
    plac_means = {}
    for w in ("m10_1", "m5_1", "d0", "p1x", "p5x", "p20x"):
        cm_ = [f"plac_m_{w}", f"plac_p_{w}"]
        cm_ = [c for c in cm_ if c in df.columns]
        if cm_:
            pv = df[cm_].mean(axis=1, skipna=True).values
            m, t, n = L.ols_t(pv)
            plac_means[w] = {"n": n, "mean": m, "t": t}
    res["placebo_means"] = plac_means

    # H5 yield terciles
    df["yld_t"] = pd.qcut(df["div_yield"], 3, labels=["lo", "mid", "hi"])
    ter = {}
    for tname, sub in df.groupby("yld_t", observed=True):
        ter[str(tname)] = {
            "n": len(sub),
            "div_yield_mean": float(sub["div_yield"].mean()),
            **{w: stat(f"car_{w}", sub=sub, cluster="xdate")
               for w in ("m5_1", "d0", "p5x", "p20x")}}
    res["yield_terciles"] = ter

    # under/over-drop split
    med = df["resid_d0"].median()
    for lab, sub in (("under_drop", df[df["resid_d0"] > med]),
                     ("over_drop", df[df["resid_d0"] <= med])):
        res.setdefault("resid_split", {})[lab] = {
            "n": len(sub),
            "p5x": stat("car_p5x", sub=sub, cluster="xdate"),
            "p20x": stat("car_p20x", sub=sub, cluster="xdate"),
            "m5_1": stat("car_m5_1", sub=sub, cluster="xdate")}

    # SET50-only subset
    s50df = df[df["in_set50"]]
    if len(s50df) > 30:
        res["set50_subset"] = {
            "n": len(s50df),
            "m5_1": stat("car_m5_1", sub=s50df, cluster="xdate"),
            "d0": stat("car_d0", sub=s50df, cluster="xdate"),
            "resid_d0": stat("resid_d0", sub=s50df, cluster="xdate"),
            "p5x": stat("car_p5x", sub=s50df, cluster="xdate"),
            "p20x": stat("car_p20x", sub=s50df, cluster="xdate")}

    # decay: split by median xdate
    med_date = pd.to_datetime(df["xdate"]).median()
    xdt = pd.to_datetime(df["xdate"])
    for lab, sub in (("early", df[xdt <= med_date]),
                     ("late", df[xdt > med_date])):
        res.setdefault("decay", {})[lab] = {
            "n": len(sub), "span": [sub["xdate"].min(), sub["xdate"].max()],
            "m5_1": stat("car_m5_1", sub=sub, cluster="xdate"),
            "p20x": stat("car_p20x", sub=sub, cluster="xdate")}

    with open(os.path.join(OUT, "dividend_exdate_study.json"), "w") as f:
        json.dump(res, f, indent=1, default=str)

    print("\n=== dividend ex-date study ===")
    for t_ in res["tests"]:
        print(f"{t_['col']:>12} n={t_['n']:>5} mean={t_['mean']:+.4f} "
              f"t={t_['t']:+.2f} cl_t={t_.get('cluster_t')}")
    print("placebo:", {k: round(v["mean"], 4) for k, v in
                       plac_means.items()})
    print("terciles:", {k: {kk: round(vv, 4) if isinstance(vv, float)
                            else vv for kk, vv in v.items()
                            if kk in ("n", "div_yield_mean")}
                       for k, v in ter.items()})


# est-window guard defined after use in main? fix: constant
EST_LO_CHECK = 60

if __name__ == "__main__":
    main()
