#!/usr/bin/env python3
"""Thai political-protest event study — index + sector-basket CARs (OPS-2699).

Reads the gold-thb-usd-causality PIT store (set.csv index, set_pit_stocks/,
set_pit_sectors.csv) and catalog/events.jsonl.

Outputs:
  data/index_cars.csv      one row per (event, window) — index raw log-return sums
  data/sector_cars.csv     one row per (event, sector_group, window) — EW excess vs index
  data/placebo.json        bootstrap placebo distribution of window means
  data/results.json        aggregates for HYPOTHESES.md tests

Run (on tony-dell):
  cd ~/CascadeProjects/chaba/experiments/thai-protest-events
  python3 analyze.py [--data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data]
"""
import argparse, json, os, sys
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
CAT = os.path.join(ROOT, "catalog", "events.jsonl")
WINDOWS = {
    "pre10": (-10, -1), "day0": (0, 0), "m1p1": (-1, 1),
    "m5p1": (-5, 1), "m5p5": (-5, 5), "m5p20": (-5, 20), "m5p60": (-5, 60),
}
SPLIT_SCREEN = 0.6   # |daily log ret| above this = split artifact (PIT unadjusted)
PLACEBO_EXCL = 60    # placebo days must be >= this far from any event anchor
NBOOT = 10000
rng = np.random.default_rng(7)

# sector groups of interest for protest transmission (PIT sector codes)
SECTOR_GROUPS = {
    "fin":      {"FIN", "BANK", "INSUR"},
    "tour_trans": {"TOURISM", "TRANS"},
    "prop_cons":  {"PROP", "CONMAT", "CONS"},
    "energy":     {"ENERG", "PETRO"},
    "comm_ict":   {"COMM", "MEDIA", "ICT"},
}


def load_index(data):
    df = pd.read_csv(os.path.join(data, "set.csv"), parse_dates=["date"])
    df = df.dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
    df["ret"] = np.log(df["close"] / df["close"].shift(1))
    return df


def load_sectors(data):
    p = os.path.join(data, "set_pit_sectors.csv")
    df = pd.read_csv(p)
    out = {}
    for _, r in df.iterrows():
        sec = str(r.get("sector", "")).strip().upper()
        for g, codes in SECTOR_GROUPS.items():
            if sec in codes:
                out.setdefault(g, []).append(r["symbol"])
    return out


def load_stock_returns(data, symbols):
    """symbol -> pd.Series of daily log returns (split-screened)."""
    rets = {}
    pdir = os.path.join(data, "set_pit_stocks")
    for t in symbols:
        p = os.path.join(pdir, t + ".csv")
        if not os.path.exists(p):
            continue
        df = pd.read_csv(p, parse_dates=["date"]).dropna(subset=["close"])
        df = df.sort_values("date")
        r = np.log(df["close"] / df["close"].shift(1))
        r = r.where(r.abs() <= SPLIT_SCREEN)  # NaN out split artifacts
        s = pd.Series(r.values, index=df["date"].values)
        rets[t] = s
    return rets


def window_sum(rets, i0, lo, hi):
    """Sum of log returns over [i0+lo, i0+hi]; NaN if window incomplete."""
    a, b = i0 + lo, i0 + hi
    if a < 0 or b >= len(rets):
        return np.nan
    seg = rets.iloc[a:b + 1]
    if seg.isna().any():
        return np.nan
    return float(seg.sum())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.path.expanduser(
        "~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data"))
    a = ap.parse_args()

    events = [json.loads(l) for l in open(CAT) if l.strip()]
    idx = load_index(a.data)
    dates = idx["date"].values
    dmap = {d: i for i, d in enumerate(dates)}
    iret = idx["ret"]

    # anchor each event to first trading day >= event date
    anchors = []
    for e in events:
        fut = idx.index[idx["date"] >= pd.Timestamp(e["date"])]
        if len(fut) == 0:
            continue
        i0 = int(fut[0])
        anchors.append({"id": e["id"], "date": e["date"], "title": e["title"],
                        "severity": e["severity"], "sectors": e.get("sectors", []),
                        "note": e.get("note", ""), "t0_idx": i0,
                        "t0_date": str(idx.loc[i0, "date"].date())})
    print(f"events anchored: {len(anchors)}")

    # ---- index CARs ----
    irows = []
    for ev in anchors:
        i0 = ev["t0_idx"]
        for w, (lo, hi) in WINDOWS.items():
            irows.append({"event_id": ev["id"], "date": ev["date"], "severity": ev["severity"],
                          "window": w, "car": window_sum(iret, i0, lo, hi)})
    idf = pd.DataFrame(irows)

    # ---- placebo: days >= PLACEBO_EXCL from every anchor ----
    ev_idx = np.array([ev["t0_idx"] for ev in anchors])
    mask = np.ones(len(idx), dtype=bool)
    for i0 in ev_idx:
        mask[max(0, i0 - PLACEBO_EXCL):min(len(idx), i0 + PLACEBO_EXCL + 1)] = False
    placebo_idx = np.where(mask)[0]
    placebo_idx = placebo_idx[(placebo_idx > 70) & (placebo_idx < len(idx) - 66)]
    print(f"placebo days: {len(placebo_idx)}")

    # bootstrap: resample n_events placebo days, mean window sum, per window
    placebo = {}
    n_ev = len(anchors)
    for w, (lo, hi) in WINDOWS.items():
        vals = np.array([window_sum(iret, int(i), lo, hi) for i in placebo_idx])
        vals = vals[~np.isnan(vals)]
        boots = np.array([vals[rng.integers(0, len(vals), n_ev)].mean() for _ in range(NBOOT)])
        placebo[w] = {"n_pool": int(len(vals)), "mean": float(vals.mean()),
                      "std": float(vals.std()), "boot": boots.tolist()}
    # percentile of observed event-mean within bootstrap dist
    summ = {}
    for w in WINDOWS:
        obs = idf[idf.window == w]["car"].dropna()
        b = np.array(placebo[w]["boot"])
        pct = float((b <= obs.mean()).mean()) if len(obs) else np.nan
        summ[w] = {"n": int(len(obs)), "event_mean": float(obs.mean()),
                   "event_median": float(obs.median()), "placebo_mean": placebo[w]["mean"],
                   "placebo_std": placebo[w]["std"], "pct_le": pct}

    # ---- sector baskets: EW daily excess log-ret vs index ----
    sec_map = load_sectors(a.data)
    all_syms = sorted({s for v in sec_map.values() for s in v})
    print(f"sector groups: " + ", ".join(f"{g}={len(v)}" for g, v in sec_map.items()) +
          f" | unique symbols {len(all_syms)}")
    srets = load_stock_returns(a.data, all_syms)

    # build per-group daily EW excess series on index calendar
    idx_dates = pd.DatetimeIndex(idx["date"])
    group_xs = {}
    for g, syms in sec_map.items():
        members = [srets[s] for s in syms if s in srets]
        if not members:
            continue
        M = pd.DataFrame(members)
        M.index = pd.DatetimeIndex(M.index)
        M = M.reindex(idx_dates)              # align to index calendar
        ew = M.mean(axis=1, skipna=True)      # EW mean log-ret (NaN-skipped)
        xs = ew - iret.values
        xs[ew.isna()] = np.nan
        group_xs[g] = pd.Series(xs.values, index=idx["date"].values)

    srows = []
    for g, xs in group_xs.items():
        xs = xs.reset_index(drop=True)
        for ev in anchors:
            # sector-relevant events: tagged sector match, or all for broad groups
            relevant = ("broad" in ev["sectors"]) or any(
                sg in ev["sectors"] for sg in
                {"fin": {"financials"}, "tour_trans": {"tourism", "transport", "aviation"},
                 "prop_cons": {"property", "consumer"}, "energy": {"energy"},
                 "comm_ict": {"media", "telecom"}}.get(g, set()))
            if not relevant:
                continue
            i0 = ev["t0_idx"]
            for w, (lo, hi) in WINDOWS.items():
                srows.append({"event_id": ev["id"], "sector_group": g,
                              "window": w, "car": window_sum(xs, i0, lo, hi)})
    sdf = pd.DataFrame(srows)

    # ---- save ----
    out = os.path.join(ROOT, "data")
    os.makedirs(out, exist_ok=True)
    idf.to_csv(os.path.join(out, "index_cars.csv"), index=False)
    sdf.to_csv(os.path.join(out, "sector_cars.csv"), index=False)
    json.dump({"events": anchors, "placebo": {k: {kk: vv for kk, vv in v.items() if kk != "boot"}
               for k, v in placebo.items()}, "index_summary": summ},
              open(os.path.join(out, "results.json"), "w"), indent=1)

    # ---- print report ----
    print("\n=== INDEX CAR (% log-ret sums), event mean vs placebo ===")
    print(f"{'window':7s} {'n':>3s} {'event_mean':>11s} {'placebo':>8s} {'pct_le':>7s}")
    for w in WINDOWS:
        s = summ[w]
        print(f"{w:7s} {s['n']:3d} {s['event_mean']*100:+10.2f}% {s['placebo_mean']*100:+7.2f}% {s['pct_le']:6.0%}")

    print("\n=== per-event day0 + m5p20 ===")
    piv = idf.pivot_table(index=["event_id", "date", "severity"], columns="window",
                          values="car")
    for (eid, dt, sev), r in piv.iterrows():
        print(f"{eid} {dt} sev{sev}  day0={r.get('day0', np.nan)*100:+6.2f}%  "
              f"m5p20={r.get('m5p20', np.nan)*100:+6.2f}%  m5p60={r.get('m5p60', np.nan)*100:+6.2f}%")

    if len(sdf):
        print("\n=== SECTOR excess CAR, event mean by group/window ===")
        for g in sorted(sdf.sector_group.unique()):
            sub = sdf[sdf.sector_group == g]
            line = f"{g:11s} n_ev={sub.event_id.nunique():2d} "
            for w in ["day0", "m5p1", "m5p20"]:
                s = sub[sub.window == w]["car"].dropna()
                line += f"{w}={s.mean()*100:+6.2f}% "
            print(line)

    # severity split on day0/m5p20
    print("\n=== severity split (index) ===")
    sev = idf.merge(pd.DataFrame(anchors)[["id", "severity"]].rename(columns={"id": "event_id"}),
                    on="event_id")
    for s_, grp in sev.groupby("severity"):
        for w in ["day0", "m5p20", "m5p60"]:
            v = grp[grp.window == w]["car"].dropna()
            if len(v):
                print(f"sev{s_} {w:6s} n={len(v):2d} mean={v.mean()*100:+6.2f}%")


if __name__ == "__main__":
    main()
