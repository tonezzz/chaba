#!/usr/bin/env python3
"""BOI approval sector-basket event study — catalog v2 (OPS-2697).

Group-format CARs identical to experiments/event-eia-th/analyze.py:
EW mean daily log-return of each group minus the SET index log-return,
summed over event windows. Groups per event: beneficiary (mapped sector
baskets), control (all other watch-basket tickers), affected (named
ticker where present). Placebo = same groups on seeded random days.

H3 test: does a BOI project approval produce positive beneficiary-basket
excess CAR (and beneficiary-minus-control paired diff)?

Run on tony-dell: cd experiments/event-contracts-th && python3 analyze_boi.py
"""
import json, os
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
CAT = os.path.join(ROOT, "catalog", "boi_v2.jsonl")
DATA = os.path.expanduser(
    "~/CascadeProjects/chaba-data/gold-thb-usd-causality/data")
if not os.path.isdir(os.path.join(DATA, "set_pit_stocks")):
    DATA = os.path.expanduser(
        "~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data")
WINDOWS = {
    "pre10": (-10, -1), "day0": (0, 0), "m1p1": (-1, 1),
    "m5p1": (-5, 1), "m5p5": (-5, 5), "m5p20": (-5, 20), "m5p60": (-5, 60),
}
SPLIT_SCREEN = 0.6
N_PLACEBO = 400
RNG = np.random.default_rng(2697)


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

    all_syms = sorted({t for e in events for g in e.get("groups", {}).values()
                       for t in g})
    rets = load_rets(all_syms)
    missing = set(all_syms) - set(rets)
    if missing:
        print("missing tickers (no PIT file):", sorted(missing))

    rows = []
    for e in events:
        groups = e.get("groups") or {}
        if not groups:
            continue
        fut = np.where(idx["date"].values >= np.datetime64(e["date"]))[0]
        if len(fut) == 0:
            continue
        t0 = int(fut[0])
        if t0 < 70 or t0 + 61 >= len(idx):
            continue
        for gname, tickers in groups.items():
            series = [rets[t] for t in tickers if t in rets]
            if not series:
                continue
            xs = group_xs(series, idates, iret)
            for w, (lo, hi) in WINDOWS.items():
                rows.append({"event_id": e["id"], "date": e["date"],
                             "type": e["type"], "group": gname,
                             "baskets": ",".join(e.get("baskets", [])),
                             "n_tickers": len(series), "window": w,
                             "car": wsum(xs, t0, lo, hi)})
    df = pd.DataFrame(rows)

    out = os.path.join(ROOT, "data")
    os.makedirs(out, exist_ok=True)
    df.to_csv(os.path.join(out, "boi_group_cars.csv"), index=False)

    print("=== per-event group CAR (%) ===")
    for w in ["day0", "m5p5", "m5p20", "m5p60"]:
        print(f"\n--- {w} ---")
        p = df[df.window == w].pivot_table(
            index=["event_id", "date"], columns="group", values="car")
        for (eid, dt), r in p.iterrows():
            cells = " ".join(f"{g}={r[g]*100:+.2f}" for g in r.index
                             if pd.notna(r[g]))
            print(f"{eid} {dt} {cells}")

    # paired beneficiary - control per event
    print("\n=== paired beneficiary - control CAR (%) ===")
    paired = []
    for (eid, dt), r in df[df.window.isin(["day0", "m5p20", "m5p60"])]\
            .pivot_table(index=["event_id", "date"], columns=["window", "group"],
                         values="car").iterrows():
        for w in ["day0", "m5p20", "m5p60"]:
            b = r.get((w, "beneficiary"), np.nan)
            c = r.get((w, "control"), np.nan)
            if pd.notna(b) and pd.notna(c):
                paired.append({"event_id": eid, "date": dt, "window": w,
                               "diff": b - c, "ben": b, "ctl": c})
    pdf2 = pd.DataFrame(paired)
    if len(pdf2):
        for w, g in pdf2.groupby("window"):
            print(f"{w}: paired diff mean={g['diff'].mean()*100:+.2f}% "
                  f"median={g['diff'].median()*100:+.2f}% n={len(g)} "
                  f"hit={100*(g['diff']>0).mean():.0f}%")
        pdf2.to_csv(os.path.join(out, "boi_paired.csv"), index=False)

    # placebo
    print("\n=== placebo (random days, same groups) ===")
    valid = [t for t in range(70, len(idx) - 61)]
    place = RNG.choice(valid, size=N_PLACEBO, replace=False)
    prows = []
    for e in events:
        for gname, tickers in (e.get("groups") or {}).items():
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

    # headline: beneficiary CAR by window
    print("\n=== beneficiary group CAR summary ===")
    ben = df[df.group == "beneficiary"]
    for w in WINDOWS:
        s = ben[ben.window == w]["car"].dropna()
        if len(s):
            print(f"{w}: mean={s.mean()*100:+.2f}% median={s.median()*100:+.2f}% "
                  f"hit={100*(s>0).mean():.0f}% n={len(s)}")


if __name__ == "__main__":
    main()
