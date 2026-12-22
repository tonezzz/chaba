#!/usr/bin/env python3
"""SET50 review ANNOUNCEMENT-date event study (v2) — the runup leg.

Same group-CAR machinery as analyze.py (EW excess vs SET index) but
events anchor at the roster `published` date (~2wk before effective).
Adds a per-event `runup` window = announcement trading day through the
day BEFORE the effective trading day — the index-inclusion premium
window the v1 RESULTS hypothesized.

Run on tony-dell: python3 analyze_ann.py
"""
import json, os
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
CAT = os.path.join(ROOT, "catalog", "events_ann.jsonl")
DATA = os.path.expanduser(
    "~/CascadeProjects/chaba-data/gold-thb-usd-causality/data")
if not os.path.isdir(os.path.join(DATA, "set_pit_stocks")):
    DATA = os.path.expanduser(
        "~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data")
WINDOWS = {
    "pre10": (-10, -1), "day0": (0, 0), "m5p5": (-5, 5), "m5p10": (-5, 10),
    "m5p20": (-5, 20), "m5p60": (-5, 60),
}
SPLIT_SCREEN = 0.6
N_PLACEBO = 400
RNG = np.random.default_rng(5050)


def load_index():
    df = pd.read_csv(os.path.join(DATA, "set.csv"), parse_dates=["date"])
    df = df.dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
    df["ret"] = np.log(df["close"] / df["close"].shift(1))
    return df


def load_rets(symbols):
    rets = {}
    pdir = os.path.join(DATA, "set_pit_stocks")
    for t in symbols:
        p = os.path.join(pdir, t + ".csv")
        if not os.path.exists(p):
            continue
        df = pd.read_csv(p, parse_dates=["date"]).dropna(subset=["close"])
        df = df.sort_values("date")
        r = np.log(df["close"] / df["close"].shift(1))
        r = r.where(r.abs() <= SPLIT_SCREEN)
        rets[t] = pd.Series(r.values, index=df["date"].values)
    return rets


def wsum(s, i0, lo, hi):
    a, b = i0 + lo, i0 + hi
    if a < 0 or b >= len(s):
        return np.nan
    seg = s.iloc[a:b + 1]
    return float(seg.sum()) if not seg.isna().any() else np.nan


_XS_CACHE = {}


def group_xs(series_list, idates, iret):
    key = tuple(sorted(id(s) for s in series_list))
    if key in _XS_CACHE:
        return _XS_CACHE[key]
    M = pd.DataFrame({i: s for i, s in enumerate(series_list)})
    M.index = pd.DatetimeIndex(M.index)
    M = M.reindex(idates)
    ew = M.mean(axis=1, skipna=True)
    xs = ew - iret.values
    xs[ew.isna()] = np.nan
    out = pd.Series(xs.values, index=idates).reset_index(drop=True)
    _XS_CACHE[key] = out
    return out


def main():
    events = [json.loads(l) for l in open(CAT) if l.strip()]
    idx = load_index()
    idates = pd.DatetimeIndex(idx["date"])
    iret = idx["ret"].reset_index(drop=True)
    idate_pos = {d: i for i, d in enumerate(idx["date"].values)}

    all_syms = sorted({t for e in events
                       for g in e["groups"].values() for t in g})
    rets = load_rets(all_syms)
    missing = set(all_syms) - set(rets)
    if missing:
        print("missing tickers (no PIT file):", sorted(missing))

    rows = []
    for e in events:
        # announcement anchor
        fut = np.where(idx["date"].values >= np.datetime64(e["date"]))[0]
        if len(fut) == 0:
            continue
        ta = int(fut[0])
        # effective anchor (first trading day >= eff_date)
        fe = np.where(idx["date"].values >= np.datetime64(e["eff_date"]))[0]
        te = int(fe[0]) if len(fe) else None
        if ta < 70 or ta + 61 >= len(idx):
            continue
        runup_hi = (te - ta - 1) if te is not None else None
        for gname, tickers in e["groups"].items():
            series = [rets[t] for t in tickers if t in rets]
            if not series:
                continue
            xs = group_xs(series, idates, iret)
            for w, (lo, hi) in WINDOWS.items():
                rows.append({"event_id": e["id"], "date": e["date"],
                             "eff_date": e["eff_date"], "group": gname,
                             "n_tickers": len(series), "window": w,
                             "car": wsum(xs, ta, lo, hi)})
            if runup_hi is not None and runup_hi >= 0:
                rows.append({"event_id": e["id"], "date": e["date"],
                             "eff_date": e["eff_date"], "group": gname,
                             "n_tickers": len(series), "window": "runup",
                             "car": wsum(xs, ta, 0, runup_hi)})
    df = pd.DataFrame(rows)

    out = os.path.join(ROOT, "data")
    os.makedirs(out, exist_ok=True)
    df.to_csv(os.path.join(out, "ann_group_cars.csv"), index=False)

    print("=== per-event group CAR (%) — announcement anchor ===")
    for w in ["day0", "m5p5", "runup", "m5p20", "m5p60"]:
        print(f"\n--- {w} ---")
        p = df[df.window == w].pivot_table(
            index=["event_id", "date", "eff_date"], columns="group",
            values="car")
        for (eid, dt, ef), r in p.iterrows():
            cells = " ".join(f"{g}={r[g]*100:+.2f}" for g in r.index
                             if pd.notna(r[g]))
            print(f"{eid} ann={dt} eff={ef} {cells}")

    print("\n=== window summaries (all events) ===")
    for w in ["day0", "m5p5", "runup", "m5p10", "m5p20", "m5p60"]:
        sub = df[df.window == w]
        for g in ["added", "dropped"]:
            s = sub[sub.group == g]["car"].dropna()
            if len(s):
                print(f"{w:6s} {g:8s} mean={s.mean()*100:+.2f}% "
                      f"med={s.median()*100:+.2f}% hit={100*(s>0).mean():.0f}% "
                      f"n={len(s)}")

    # paired added - dropped on runup + drift windows
    print("\n=== paired added - dropped ===")
    pv = df.pivot_table(index=["event_id", "date"], columns=["window", "group"],
                        values="car")
    for w in ["day0", "runup", "m5p10", "m5p20", "m5p60"]:
        diffs = []
        for idx_, r in pv.iterrows():
            try:
                a, d = r[(w, "added")], r[(w, "dropped")]
            except KeyError:
                continue
            if pd.notna(a) and pd.notna(d):
                diffs.append(a - d)
        if diffs:
            s = pd.Series(diffs)
            print(f"{w:6s} mean={s.mean()*100:+.2f}% med={s.median()*100:+.2f}% "
                  f"hit={100*(s>0).mean():.0f}% n={len(s)}")

    # placebo on announcement-anchored groups
    print("\n=== placebo (random days, same groups) ===")
    valid = [t for t in range(70, len(idx) - 61)]
    place = RNG.choice(valid, size=N_PLACEBO, replace=False)
    prows = []
    for e in events:
        for gname, tickers in e["groups"].items():
            series = [rets[t] for t in tickers if t in rets]
            if not series:
                continue
            xs = group_xs(series, idates, iret)
            for t0 in place:
                for w, (lo, hi) in [("day0", (0, 0)), ("m5p20", (-5, 20))]:
                    prows.append({"event_id": e["id"], "group": gname,
                                  "window": w, "car": wsum(xs, int(t0), lo, hi)})
    pl = pd.DataFrame(prows)
    for w in ["day0", "m5p20"]:
        sub = pl[pl.window == w]
        ev = df[df.window == w]
        print(f"{w}: event mean={ev['car'].mean()*100:+.2f}% "
              f"placebo mean={sub['car'].mean()*100:+.2f}% "
              f"p90={sub['car'].quantile(0.9)*100:+.2f}% "
              f"p10={sub['car'].quantile(0.1)*100:+.2f}%")


if __name__ == "__main__":
    main()
