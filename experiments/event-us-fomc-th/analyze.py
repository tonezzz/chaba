#!/usr/bin/env python3
"""Thai EIA/environmental event study — explicit-ticker group CARs (OPS-2696).

Each catalog event names groups of tickers (affected companies and/or sector
read-across baskets). For each group we compute the EW mean daily excess
log-return vs the SET index, then CAR over event windows. Placebo = same
groups on N random trading days (seeded) for significance context.

Run (tony-dell): cd experiments/event-eia-th && python3 analyze.py
"""
import json, os
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
CAT = os.path.join(ROOT, "catalog", "events.jsonl")
DATA = os.path.expanduser(
    "~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data")
WINDOWS = {
    "pre10": (-10, -1), "day0": (0, 0), "m1p1": (-1, 1),
    "m5p1": (-5, 1), "m5p5": (-5, 5), "m5p20": (-5, 20), "m5p60": (-5, 60),
}
SPLIT_SCREEN = 0.6
N_PLACEBO = 400
RNG = np.random.default_rng(2696)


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
    """EW mean excess-vs-index series for a list of ticker return Series.
    Cached by ticker-set signature — sector baskets repeat across events."""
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

    all_syms = sorted({t for e in events for g in e["groups"].values() for t in g})
    rets = load_rets(all_syms)
    missing = set(all_syms) - set(rets)
    if missing:
        print("missing tickers (no PIT file):", sorted(missing))

    rows = []
    for e in events:
        fut = np.where(idx["date"].values >= np.datetime64(e["date"]))[0]
        if len(fut) == 0:
            continue
        t0 = int(fut[0])
        if t0 < 70 or t0 + 61 >= len(idx):
            continue
        for gname, tickers in e["groups"].items():
            series = [rets[t] for t in tickers if t in rets]
            if not series:
                continue
            xs = group_xs(series, idates, iret)
            for w, (lo, hi) in WINDOWS.items():
                rows.append({"event_id": e["id"], "date": e["date"],
                             "type": e["type"], "group": gname,
                             "n_tickers": len(series), "window": w,
                             "car": wsum(xs, t0, lo, hi)})
    df = pd.DataFrame(rows)

    out = os.path.join(ROOT, "data")
    os.makedirs(out, exist_ok=True)
    df.to_csv(os.path.join(out, "group_cars.csv"), index=False)

    # ---- per-event table at key windows ----
    print("=== per-event group CAR (%) ===")
    for w in ["day0", "m5p5", "m5p20", "m5p60"]:
        print(f"\n--- {w} ---")
        p = df[df.window == w].pivot_table(
            index=["event_id", "date", "type"], columns="group", values="car")
        for (eid, dt, ty), r in p.iterrows():
            cells = " ".join(f"{g}={r[g]*100:+.2f}" for g in r.index
                             if pd.notna(r[g]))
            print(f"{eid} {dt} {ty:20s} {cells}")

    # ---- placebo: same groups on random days ----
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
    pdf = pd.DataFrame(prows)
    for w in ["day0", "m5p20"]:
        ev = df[df.window == w]
        print(f"{w}: event mean={ev['car'].mean()*100:+.2f}% "
              f"placebo mean={pdf[pdf.window==w]['car'].mean()*100:+.2f}% "
              f"p90={pdf[pdf.window==w]['car'].quantile(0.9)*100:+.2f}% "
              f"p10={pdf[pdf.window==w]['car'].quantile(0.1)*100:+.2f}% "
              f"(n_placebo={len(pdf[pdf.window==w])})")

    # ---- H-group summaries ----
    print("\n=== hypothesis blocks ===")
    susp = df[(df.type.isin(["permit_suspension", "eia_rejection"])) &
              (df.window == "m5p20")]["car"].dropna()
    appr = df[(df.type == "eia_approval") & (df.window == "m5p20")]["car"].dropna()
    if len(susp):
        print(f"H1 adverse events (suspension/rejection) m5p20: "
              f"mean={susp.mean()*100:+.2f}% n={len(susp)}")
    if len(appr):
        print(f"H2 approval m5p20: mean={appr.mean()*100:+.2f}% n={len(appr)} "
              f"(check m5p60 fade separately)")
    mtp = df[(df.event_id.str.startswith("EIA-000")) &
             (df.event_id.isin(["EIA-0001", "EIA-0002", "EIA-0003",
                                "EIA-0004", "EIA-0005"])) &
             (df.window == "m5p20")]
    aff = mtp[mtp.group == "affected"]["car"].dropna()
    if len(aff):
        print(f"H3 Map Ta Phut cluster affected-basket m5p20: "
              f"mean={aff.mean()*100:+.2f}% n={len(aff)}")

    json.dump({"events": events},
              open(os.path.join(out, "results.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
