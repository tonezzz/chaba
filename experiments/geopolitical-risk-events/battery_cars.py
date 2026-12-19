#!/usr/bin/env python3
"""Phase-3 CAR battery engine — geopolitical-risk-events.

Computes, for EVERY (catalog event x matrix company) pair on the company's
exchange calendar:
  car      — market-model CAR (estimation [-60,-11], windows per HYPOTHESES.md)
  car_ctl  — same windows but residuals from an extended regression
             stock ~ market + oil(Brent) + fx, estimated on the same window.
             fx = USD/THB for SET names, DXY for US names.
Also computes placebo CARs: N_PLACEBO random event-free dates per ticker
(+-40 trading days excluded around every catalog event on that calendar),
same two CAR variants.

Pairing/sector/trade logic lives in analyze_battery.py — this script is the
measurement layer only. Outputs:
  data/car_all.csv      event_id,date,ticker,exchange,type,severity,cluster_id,window,car,car_ctl
  data/placebo.csv      ticker,exchange,window,car,car_ctl,is_placebo=1
  data/car_artifact_flags.csv  artifact-screen hits (Phase-2.1 repair):
                        kind=estimation -> pair dropped (beta poisoned);
                        kind=window + window=<name> -> that CAR window NaN'd
Run: python3 battery_cars.py
"""
import json, os, sys
import numpy as np
import pandas as pd
import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import event_study as es

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data")
TIER = os.path.expanduser("~/CascadeProjects/chaba-data/gold-thb-usd-causality/data")
N_PLACEBO = 8
rng = np.random.default_rng(11)

FACTOR_FILES = {
    "oil":  os.path.join(TIER, "brent.csv"),
    "fx_thb": os.path.join(TIER, "usd_thb.csv"),
    "fx_us":  os.path.join(TIER, "dxy.csv"),
}


def load_factor(path):
    df = pd.read_csv(path, parse_dates=["date"]).dropna(subset=["close"])
    df = df.sort_values("date").reset_index(drop=True)
    px = df.set_index("date")["close"]
    ret = np.log(px / px.shift(1))
    return ret  # Series indexed by date


def build_models():
    matrix = yaml.safe_load(open(es.MATRIX))["companies"]
    by_model = {}
    for c in matrix:
        model = es.EXCHANGE_MODEL.get(c["exchange"])
        if model is None:
            print(f"skip {c['ticker']}: unsupported exchange {c['exchange']}")
            continue
        by_model.setdefault(model, []).append(c)
    models = {}
    for model, comps in by_model.items():
        pdir, bench_t = model
        bench_path = os.path.join(pdir, es.BENCH_FILE.get(bench_t, bench_t.replace("^", "_") + ".csv"))
        bench = es.load_px(bench_path)
        if bench is None:
            print(f"FATAL benchmark {bench_t} missing"); continue
        models[model] = {"bench": bench, "companies": comps,
                         "dates": bench["date"].values,
                         "map": {d: i for i, d in enumerate(bench["date"].values)},
                         "pdir": pdir}
    return models


def aligned_stock(df, dates):
    sub = df.set_index("date").reindex(dates)
    if sub["adjclose"].isna().mean() > 0.5:
        return None
    sub = es.ffill_capped(sub)
    sub = sub.reset_index()
    sub.columns = ["date"] + list(sub.columns[1:])
    sub["ret"] = np.log(sub["adjclose"] / sub["adjclose"].shift(1))
    return sub


def factor_frame(dates, model_key):
    """DataFrame of factor returns aligned to `dates` (exchange calendar)."""
    cols = {}
    for name, path in FACTOR_FILES.items():
        r = load_factor(path)
        cols[name] = pd.Series(r).reindex(pd.DatetimeIndex(dates)).values
    fxcol = "fx_thb" if model_key == "SET" else "fx_us"
    out = pd.DataFrame({"oil": cols["oil"], fxcol: cols[fxcol]}, index=dates)
    return out


def cars_pair(stock, bench_ret, fac, fxcol, t0_idx, art=None):
    """Return dict window -> (car_mkt, car_ctl) or None.

    `art` is an artifact_mask() over stock positions: windows whose span
    contains a flagged |log ret|>0.6 return get (nan, nan) — per-window
    screening (estimation-span hits are dropped by the caller)."""
    i0, i1 = t0_idx + es.EST_LO, t0_idx + es.EST_HI
    est = pd.DataFrame({
        "y": stock["ret"].values[i0:i1 + 1],
        "m": bench_ret.values[i0:i1 + 1],
        "oil": fac["oil"].values[i0:i1 + 1],
        "fx": fac[fxcol].values[i0:i1 + 1],
    }).dropna()
    if len(est) < es.MIN_EST:
        return None
    # market model
    x, y = est["m"].values, est["y"].values
    b, a = np.polyfit(x, y, 1)
    # extended model: y ~ 1 + m + oil + fx
    X = np.column_stack([np.ones(len(est)), est["m"], est["oil"], est["fx"]])
    beta, *_ = np.linalg.lstsq(X, est["y"].values, rcond=None)
    out = {}
    for wname, (lo, hi) in es.WINDOWS.items():
        j0, j1 = t0_idx + lo, t0_idx + hi
        if j0 < 1 or j1 >= len(stock):
            out[wname] = (np.nan, np.nan); continue
        if art is not None and art[j0:j1 + 1].any():
            out[wname] = (np.nan, np.nan); continue   # artifact in window
        seg = pd.DataFrame({
            "y": stock["ret"].values[j0:j1 + 1],
            "m": bench_ret.values[j0:j1 + 1],
            "oil": fac["oil"].values[j0:j1 + 1],
            "fx": fac[fxcol].values[j0:j1 + 1],
        }).dropna()
        if len(seg) == 0:
            out[wname] = (np.nan, np.nan); continue
        ar_mkt = seg["y"].values - (a + b * seg["m"].values)
        pred = (beta[0] + beta[1] * seg["m"] + beta[2] * seg["oil"]
                + beta[3] * seg["fx"])
        ar_ctl = seg["y"].values - pred.values
        out[wname] = (float(np.sum(ar_mkt)), float(np.sum(ar_ctl)))
    return out


def main():
    events = [json.loads(l) for l in open(es.CAT) if l.strip()]
    models = build_models()

    # pre-align all stocks per model
    aligned = {}   # (model_key, ticker) -> df
    for model, m in models.items():
        key = "SET" if model[1] == "^SET.BK" else ("US" if model[1] == "SPY" else "X")
        fac = factor_frame(m["dates"], key)
        m["fac"] = fac
        m["bench_ret"] = m["bench"]["ret"].values
        m["key"] = key
        for c in m["companies"]:
            df = es.load_px(es.px_path(m["pdir"], c["ticker"]))
            if df is None:
                print(f"no data {c['ticker']}"); continue
            sub = aligned_stock(df, m["dates"])
            if sub is not None:
                aligned[(key, c["ticker"])] = sub

    rows = []
    flags = []
    for e in events:
        edate = pd.Timestamp(e["date"])
        for model, m in models.items():
            fut = m["dates"][m["dates"] >= np.datetime64(edate)]
            if len(fut) == 0:
                continue
            t0 = fut[0]
            t0_idx = m["map"][t0]
            if t0_idx < 70 or t0_idx + 61 >= len(m["dates"]):
                continue
            for c in m["companies"]:
                key_t = (m["key"], c["ticker"])
                if key_t not in aligned:
                    continue
                stock = aligned[key_t]
                # permanent artifact screen (Phase-2.1): estimation-span
                # hits drop the pair; event-window hits NaN only the
                # contaminated windows (per-window screening)
                am = es.artifact_mask(stock["ret"].values)
                if es.est_artifact(am, t0_idx):
                    rseg = stock["ret"].values[max(0, t0_idx + es.EST_LO):
                                                 min(len(stock), t0_idx + es.ARTIFACT_HI + 1)]
                    rseg = rseg[np.isfinite(rseg)]
                    flags.append({"event_id": e["id"], "date": e["date"],
                                  "ticker": c["ticker"], "exchange": c["exchange"],
                                  "type": e["type"], "kind": "estimation",
                                  "window": "", "cluster_id": e.get("cluster_id") or "",
                                  "max_abs_logret": float(np.abs(rseg).max()) if len(rseg) else np.nan})
                    continue
                cars = cars_pair(stock, pd.Series(m["bench_ret"], index=range(len(m["dates"]))),
                                 m["fac"], "fx_thb" if m["key"]=="SET" else "fx_us", t0_idx, art=am)
                if cars is None:
                    continue
                for w, (cm, cc) in cars.items():
                    if np.isnan(cm) and am is not None:
                        lo, hi = es.WINDOWS[w]
                        j0 = max(1, t0_idx + lo); j1 = min(len(am) - 1, t0_idx + hi)
                        if j1 >= j0 and am[j0:j1 + 1].any():
                            flags.append({"event_id": e["id"], "date": e["date"],
                                          "ticker": c["ticker"], "exchange": c["exchange"],
                                          "type": e["type"], "kind": "window",
                                          "window": w, "cluster_id": e.get("cluster_id") or "",
                                          "max_abs_logret": float(np.abs(
                                              stock["ret"].values[j0:j1 + 1][am[j0:j1 + 1]]).max())})
                    rows.append({"event_id": e["id"], "date": e["date"], "ticker": c["ticker"],
                                 "exchange": c["exchange"], "type": e["type"],
                                 "severity": e["severity"],
                                 "cluster_id": e.get("cluster_id") or "",
                                 "window": w,
                                 "car": cm, "car_ctl": cc})
    res = pd.DataFrame(rows)
    res.to_csv(os.path.join(DATA, "car_all.csv"), index=False)
    print(f"car_all: {len(res)} rows, {res.event_id.nunique()} events, {res.ticker.nunique()} tickers")
    fl = pd.DataFrame(flags)
    fl.to_csv(os.path.join(DATA, "car_artifact_flags.csv"), index=False)
    print(f"artifact screen: {len(fl)} (event,ticker) pairs dropped")

    # ---------- placebo ----------
    prows = []
    for model, m in models.items():
        key = m["key"]
        n = len(m["dates"])
        # forbidden indices: +-40 around every catalog event t0 on this calendar
        forbidden = set()
        for e in events:
            fut = m["dates"][m["dates"] >= np.datetime64(pd.Timestamp(e["date"]))]
            if len(fut):
                i = m["map"][fut[0]]
                forbidden.update(range(max(0, i - 40), min(n, i + 41)))
        valid = [i for i in range(70, n - 61) if i not in forbidden]
        if len(valid) < N_PLACEBO:
            print(f"{key}: only {len(valid)} valid placebo slots"); continue
        picks = rng.choice(valid, size=min(N_PLACEBO, len(valid)), replace=False)
        bench_s = pd.Series(m["bench_ret"], index=range(n))
        for c in m["companies"]:
            kt = (key, c["ticker"])
            if kt not in aligned:
                continue
            stock = aligned[kt]
            for i in picks:
                # same artifact screen as the event run — a contaminated
                # placebo date would inflate the placebo variance
                am = es.artifact_mask(stock["ret"].values)
                if es.est_artifact(am, int(i)):
                    continue
                cars = cars_pair(stock, bench_s, m["fac"], "fx_thb" if key=="SET" else "fx_us", int(i), art=am)
                if cars is None:
                    continue
                for w, (cm, cc) in cars.items():
                    prows.append({"ticker": c["ticker"], "exchange": c["exchange"],
                                  "window": w, "car": cm, "car_ctl": cc})
    p = pd.DataFrame(prows)
    p.to_csv(os.path.join(DATA, "placebo.csv"), index=False)
    print(f"placebo: {len(p)} rows")


if __name__ == "__main__":
    main()
