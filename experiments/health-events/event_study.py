#!/usr/bin/env python3
"""Event-study engine for the health-events catalog (OPS-2608 / OPS-2558 domain).

Method (market-model event study, adapted from
experiments/tech-shock-events/event_study.py):
  - event day t0 = first trading day >= catalog date (SET calendar)
  - estimation window [-180,-61] trading days -> OLS alpha,beta of stock
    on SET index (log returns on close; siamchart has no adjclose —
    disclosed limitation, dividends inside windows are rare)
  - abnormal return AR_d = r_stock_d - (alpha + beta*r_SET_d)
  - CAR windows relative to t0 (trading-day offsets):
      pre60_31  [-60,-31]   anticipation / run-up
      pre30_11  [-30,-11]   near anticipation
      pre10     [-10,-1]    immediate leakage
      day0      [0,0]       event day
      post1_5   [1,5]       short reaction
      post6_30  [6,30]      medium reaction
      m60p30    [-60,30]    full card-specified window
  - placebo: per (event,ticker) sample N random non-event t0 dates
    (no catalog event within +/-120 trading days for ANY health event,
    same ticker price coverage required); same CARs -> matched-control
    distribution.

Outputs:
  data/event_study.csv   one row per (event, ticker, window)
  data/placebo.csv       one row per (placebo draw, ticker, window)
  data/summary.json      aggregates for the report
Run: ../.venv/bin/python event_study.py   (or any pandas env)
"""
import json, os, sys
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
CAT = os.path.join(ROOT, "catalog", "events.jsonl")
PDIR = os.path.join(ROOT, "data", "set_stocks")
OUT = os.path.join(ROOT, "data")

TICKERS = ["PR9", "CHG", "BDMS", "BCH"]
MARKET = "SET"

WINDOWS = {
    "pre60_31": (-60, -31), "pre30_11": (-30, -11), "pre10": (-10, -1),
    "day0": (0, 0), "post1_5": (1, 5), "post6_30": (6, 30),
    "m60p30": (-60, 30),
}
EST_LO, EST_HI = -180, -61
MIN_EST = 60
PLACEBO_N = 20
PLACEBO_GUARD = 120  # trading days around any catalog event
RNG = np.random.default_rng(20261219)


def load_px(t):
    path = os.path.join(PDIR, t + ".csv")
    if not os.path.exists(path):
        return None
    df = pd.read_csv(path, parse_dates=["date"])
    df = df.dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
    if len(df) < 200:
        return None
    df["close"] = adjust_splits(df["close"].values)
    df["ret"] = np.log(df["close"] / df["close"].shift(1))
    return df


def adjust_splits(close):
    """Back-adjust for unadjusted share splits/par changes in the raw
    siamchart close (e.g. CHG 2015-05-11 ~10:1, BDMS 2014-04-29).
    |ret|>0.5 log-days are treated as split artifacts: all prices
    before the jump are scaled by the jump factor so the boundary
    return is ~0."""
    c = close.astype(float).copy()
    r = np.log(c[1:] / c[:-1])
    jumps = np.where(np.abs(r) > 0.5)[0]  # index into c[1:]
    for j in jumps[::-1]:
        f = c[j + 1] / c[j]
        c[:j + 1] *= f
    return c


def car_for(df, mkt, t0_idx):
    """window->CAR for t0_idx in df. mkt aligned to df's index via date join."""
    est = df.iloc[t0_idx + EST_LO:t0_idx + EST_HI + 1]
    estm = mkt.iloc[t0_idx + EST_LO:t0_idx + EST_HI + 1]
    common = est[["ret"]].join(estm[["ret"]], lsuffix="_s",
                                rsuffix="_m", how="inner").dropna()
    if len(common) < MIN_EST:
        return None
    x, y = common["ret_m"].values, common["ret_s"].values
    b, a = np.polyfit(x, y, 1)
    out = {}
    for wname, (lo, hi) in WINDOWS.items():
        i0, i1 = t0_idx + lo, t0_idx + hi
        if i0 < 1 or i1 >= len(df):
            out[wname] = np.nan
            continue
        seg = df.iloc[i0:i1 + 1]
        mseg = mkt.iloc[i0:i1 + 1]
        j = seg[["ret"]].join(mseg[["ret"]], lsuffix="_s",
                              rsuffix="_m", how="inner").dropna()
        if len(j) == 0:
            out[wname] = np.nan
            continue
        ar = j["ret_s"].values - (a + b * j["ret_m"].values)
        out[wname] = float(np.sum(ar))
    return out


def load_events():
    evs = []
    for line in open(CAT):
        line = line.strip()
        if line:
            evs.append(json.loads(line))
    return evs


def t0_index(df, date_str):
    """first trading day >= date_str -> integer index or None."""
    d = pd.Timestamp(date_str)
    pos = df.index[df["date"] >= d]
    return int(pos[0]) if len(pos) else None


def placebo_dates(df, mkt_idx, events_dates, n=PLACEBO_N):
    """random t0 indices with market-model estimable windows and no
    catalog event within PLACEBO_GUARD days of t0."""
    lo = -EST_LO + MIN_EST  # ensure est window inside
    hi = len(df) - 31 - 1   # ensure +30 window inside
    guard = set()
    for ed in events_dates:
        i = t0_index(df, ed)
        if i is not None:
            guard.update(range(max(0, i - PLACEBO_GUARD),
                                min(len(df), i + PLACEBO_GUARD + 1)))
    cand = [i for i in range(EST_LO * -1 + MIN_EST, hi)
            if i not in guard]
    # also require est window fully in-sample: i+EST_LO>=0 handled by lo
    cand = [i for i in cand if i + EST_LO >= 0 and i + 30 < len(df)]
    if not cand:
        return []
    picks = RNG.choice(cand, size=min(n, len(cand)), replace=False)
    return sorted(int(p) for p in picks)


def main():
    events = load_events()
    px = {t: load_px(t) for t in TICKERS + [MARKET]}
    mkt = px[MARKET]
    # align market returns onto each ticker's own trading calendar
    mkt_map = mkt.set_index("date")[["ret"]]
    rows, prows = [], []
    ev_dates = [e["date"] for e in events]
    for t in TICKERS:
        df = px[t]
        if df is None:
            print(f"!! no price data for {t}", file=sys.stderr)
            continue
        df = df.copy()
        df["mret"] = df["date"].map(mkt_map["ret"])
        mkt_al = df[["mret"]].rename(columns={"mret": "ret"})
        # market series restricted to the ticker's calendar
        for e in events:
            if t not in e.get("affected_names", []):
                continue
            i0 = t0_index(df, e["date"])
            if i0 is None:
                continue
            # need estimation window coverage
            if i0 + EST_LO < 0 or i0 + 30 >= len(df):
                continue
            cars = car_for(df, mkt_al, i0)
            if cars is None:
                continue
            for w, v in cars.items():
                rows.append({"event_id": e["id"], "date": e["date"],
                             "type": e["type"], "subtype": e["subtype"],
                             "severity": e["severity"], "ticker": t,
                             "window": w, "car": v})
        # placebo draws on the same calendar
        for i0 in placebo_dates(df, mkt_al, ev_dates):
            cars = car_for(df, mkt_al, i0)
            if cars is None:
                continue
            for w, v in cars.items():
                prows.append({"date": str(df.loc[i0, "date"].date()),
                              "ticker": t, "window": w, "car": v})
    os.makedirs(OUT, exist_ok=True)
    es = pd.DataFrame(rows)
    es.to_csv(os.path.join(OUT, "event_study.csv"), index=False)
    pl = pd.DataFrame(prows)
    pl.to_csv(os.path.join(OUT, "placebo.csv"), index=False)

    summ = {}
    for (t, w), g in es.groupby(["ticker", "window"]):
        s = summ.setdefault(t, {})
        s[w] = {"n": int(len(g)), "mean_car": float(g["car"].mean()),
                "median_car": float(g["car"].median()),
                "pct_pos": float((g["car"] > 0).mean())}
    # placebo pooled stats per ticker/window
    psumm = {}
    for (t, w), g in pl.groupby(["ticker", "window"]):
        psumm.setdefault(t, {})[w] = {
            "n": int(len(g)), "mean_car": float(g["car"].mean()),
            "std_car": float(g["car"].std()),
            "p95_abs": float(g["car"].abs().quantile(0.95))}
    # severity split for m60p30
    sev = {}
    g = es[es["window"] == "m60p30"]
    for (t, s_), gg in g.groupby(["ticker", "severity"]):
        sev.setdefault(t, {})[str(s_)] = {
            "n": int(len(gg)), "mean_car": float(gg["car"].mean()),
            "median_car": float(gg["car"].median())}
    json.dump({"events": len(events), "tickers": TICKERS,
               "car_by_ticker_window": summ,
               "placebo_by_ticker_window": psumm,
               "m60p30_by_severity": sev},
              open(os.path.join(OUT, "summary.json"), "w"), indent=2)
    print(f"events={len(events)} rows={len(es)} placebo={len(pl)}")
    print(json.dumps(summ, indent=1)[:3000])


if __name__ == "__main__":
    main()
