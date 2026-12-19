#!/usr/bin/env python3
"""Contract-win / BOI / license event study — announcer + peer CARs (OPS-2697).

Market-model CAR per company vs ^SET index, same windows as
geopolitical-risk-events/event_study.py. PIT prices are unadjusted —
daily log returns with |r|>0.6 screened as split artifacts.

Reads: catalog/events.jsonl + gold-thb-usd-causality PIT store
(set.csv index, set_pit_stocks/, set_pit_sectors.csv).

Outputs data/: cars.csv (event x ticker x window), results.json,
printed hypothesis blocks H1-H4.

Run (tony-dell):
  cd ~/CascadeProjects/chaba/experiments/event-contracts-th
  python3 analyze.py
"""
import json, os, sys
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
EST_LO, EST_HI, MIN_EST = -60, -11, 30
SPLIT_SCREEN = 0.6
rng = np.random.default_rng(11)
NBOOT = 4000


def load_index():
    df = pd.read_csv(os.path.join(DATA, "set.csv"), parse_dates=["date"])
    df = df.dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
    df["ret"] = np.log(df["close"] / df["close"].shift(1))
    return df


def load_stock(t):
    p = os.path.join(DATA, "set_pit_stocks", t + ".csv")
    if not os.path.exists(p):
        return None
    df = pd.read_csv(p, parse_dates=["date"]).dropna(subset=["close"])
    df = df.sort_values("date").reset_index(drop=True)
    df["ret"] = np.log(df["close"] / df["close"].shift(1))
    df.loc[df["ret"].abs() > SPLIT_SCREEN, "ret"] = np.nan
    return df


def car_at(df, mret, t0):
    """Market-model CARs for stock df aligned so that index-position t0
    corresponds to df position t0 (both on index calendar via reindex)."""
    est = df.iloc[t0 + EST_LO:t0 + EST_HI + 1][["ret"]].join(
        mret.iloc[t0 + EST_LO:t0 + EST_HI + 1].rename("m"), how="inner").dropna()
    if len(est) < MIN_EST:
        return None
    b, a = np.polyfit(est["m"].values, est["ret"].values, 1)
    out = {}
    for w, (lo, hi) in WINDOWS.items():
        seg = df.iloc[t0 + lo:t0 + hi + 1][["ret"]].join(
            mret.iloc[t0 + lo:t0 + hi + 1].rename("m"), how="inner").dropna()
        if len(seg) == 0:
            out[w] = np.nan
            continue
        ar = seg["ret"].values - (a + b * seg["m"].values)
        out[w] = float(np.sum(ar))
    return out


def main():
    events = [json.loads(l) for l in open(CAT) if l.strip()]
    idx = load_index()
    mret = idx["ret"]
    dates = idx["date"].values
    idates = pd.DatetimeIndex(dates)

    # sector map for peer spillover
    import csv
    sec = {}
    sp = os.path.join(DATA, "set_pit_sectors.csv")
    sec_rows = list(csv.DictReader(open(sp))) if os.path.exists(sp) else []
    for r in sec_rows:
        sec[r["symbol"]] = r.get("sector", "?")

    # cache stock frames aligned to index calendar
    cache = {}

    def aligned(t):
        if t in cache:
            return cache[t]
        df = load_stock(t)
        if df is None:
            cache[t] = None
            return None
        sub = df.set_index("date")["ret"].reindex(idates)
        cache[t] = sub
        return sub

    rows = []
    misses = []
    for e in events:
        t = e["ticker"]
        fut = np.where(dates >= np.datetime64(e["date"]))[0]
        if len(fut) == 0:
            misses.append((e["id"], t, "no-future")); continue
        t0 = int(fut[0])
        if t0 < 70 or t0 + 61 >= len(idx):
            misses.append((e["id"], t, "window-edge")); continue
        sr = aligned(t)
        if sr is None or sr.iloc[max(0, t0 - 300):t0 + 80].isna().mean() > 0.5:
            misses.append((e["id"], t, "no-data/sparse")); continue
        # build a df-like with ret column for car_at
        sdf = pd.DataFrame({"ret": sr.values})
        cars = car_at(sdf, mret.reset_index(drop=True), t0)
        if cars is None:
            misses.append((e["id"], t, "est-fail")); continue
        for w, v in cars.items():
            rows.append({"event_id": e["id"], "date": e["date"], "ticker": t,
                         "event_type": e["event_type"], "sector": e.get("sector", "?"),
                         "window": w, "car": v, "role": "announcer"})

        # peer spillover: same-sector PIT stocks (exclude announcer), equal-weight CAR
        peers = [s for s, sg in sec.items()
                 if sg == e.get("sector") and s != t]
        peer_cars = {w: [] for w in WINDOWS}
        n_peer = 0
        for p in peers[:12]:  # cap for speed
            pr = aligned(p)
            if pr is None:
                continue
            ps = pd.DataFrame({"ret": pr.values})
            pc = car_at(ps, mret.reset_index(drop=True), t0)
            if pc is None:
                continue
            n_peer += 1
            for w in WINDOWS:
                if not np.isnan(pc[w]):
                    peer_cars[w].append(pc[w])
        for w in WINDOWS:
            if peer_cars[w]:
                rows.append({"event_id": e["id"], "date": e["date"], "ticker": "PEERS",
                             "event_type": e["event_type"], "sector": e.get("sector", "?"),
                             "window": w, "car": float(np.mean(peer_cars[w])),
                             "role": "peer", "n_peers": n_peer})

    res = pd.DataFrame(rows)
    out = os.path.join(ROOT, "data")
    os.makedirs(out, exist_ok=True)
    res.to_csv(os.path.join(out, "cars.csv"), index=False)

    # ---- hypothesis blocks ----
    rep = {"n_events": len(events), "n_obs": len(res), "misses": misses}
    ann = res[res.role == "announcer"]
    foc = ["pre10", "day0", "m1p1", "m5p1", "m5p5", "m5p20", "m5p60"]

    # placebo: announcer CARs on random non-event days per ticker (day0+m5p5+m5p20)
    placebo = {w: [] for w in ["day0", "m5p1", "m5p5", "m5p20", "m5p60"]}
    event_days = set()
    for e in events:
        fut = np.where(dates >= np.datetime64(e["date"]))[0]
        if len(fut):
            event_days.add(int(fut[0]))
    # per-ticker placebo: sample 200 random valid t0 per event ticker
    for e in events:
        t = e["ticker"]
        sr = aligned(t)
        if sr is None:
            continue
        sdf = pd.DataFrame({"ret": sr.values})
        valid = [i for i in range(70, len(idx) - 66)
                 if all(abs(i - d) > 30 for d in event_days)]
        for _ in range(min(60, len(valid))):
            t0 = int(rng.choice(valid))
            pc = car_at(sdf, mret.reset_index(drop=True), t0)
            if pc:
                for w in placebo:
                    placebo[w].append(pc[w])
    rep["placebo"] = {w: {"n": len(v), "mean": float(np.nanmean(v)),
                          "std": float(np.nanstd(v))} for w, v in placebo.items()}

    # H1: announcer day0/m5p5 positive, fading by m5p20?
    def stat(df, w):
        s = df[df.window == w]["car"].dropna()
        return {"n": len(s), "mean": float(s.mean()), "median": float(s.median()),
                "hit_pos": float((s > 0).mean())} if len(s) else {"n": 0}
    rep["announcer_by_window"] = {w: stat(ann, w) for w in WINDOWS}
    rep["announcer_by_type"] = {}
    for et, g in ann.groupby("event_type"):
        rep["announcer_by_type"][et] = {w: stat(g, w) for w in ["day0", "m5p5", "m5p20", "m5p60"]}

    # H2: peer spillover — peer CAR minus announcer CAR at m5p5/m5p20
    peers = res[res.role == "peer"]
    merged = ann.merge(peers, on=["event_id", "window"], suffixes=("_a", "_p"))
    spill = {}
    for w in ["day0", "m5p5", "m5p20", "m5p60"]:
        d = merged[merged.window == w]
        spill[w] = {"n": len(d), "peer_mean": float(d.car_p.mean()),
                    "ann_mean": float(d.car_a.mean()),
                    "diff": float((d.car_p - d.car_a).mean())} if len(d) else {"n": 0}
    rep["peer_spillover"] = spill

    # H3: BOI vs contract types — durable CAR compare (m5p20/m5p60 means)
    rep["type_compare"] = {}
    for et in sorted(ann.event_type.unique()):
        g = ann[ann.event_type == et]
        rep["type_compare"][et] = {w: stat(g, w) for w in ["day0", "m5p5", "m5p20", "m5p60"]}

    json.dump(rep, open(os.path.join(out, "results.json"), "w"), indent=1)

    # ---- print ----
    print(f"events={len(events)} obs={len(res)} misses={len(misses)}")
    print("\n=== ANNOUNCER CAR (% log) ===")
    for w in WINDOWS:
        s = rep["announcer_by_window"][w]
        p = rep["placebo"].get(w, {})
        print(f"{w:7s} n={s.get('n',0):3d} mean={s.get('mean',0)*100:+6.2f}% "
              f"med={s.get('median',0)*100:+6.2f}% hit={s.get('hit_pos',0):.0%}"
              + (f"  placebo={p.get('mean',0)*100:+.2f}%" if p else ""))
    print("\n=== by event_type (day0/m5p5/m5p20/m5p60 mean %) ===")
    for et, d in rep["announcer_by_type"].items():
        line = f"{et:14s}"
        for w in ["day0", "m5p5", "m5p20", "m5p60"]:
            s = d.get(w, {})
            line += f" {w}={s.get('mean',0)*100:+5.2f}%(n{s.get('n',0)})"
        print(line)
    print("\n=== PEER SPILLOVER (peer - announcer) ===")
    for w, s in spill.items():
        if s.get("n"):
            print(f"{w:7s} n={s['n']:3d} peer={s['peer_mean']*100:+5.2f}% "
                  f"ann={s['ann_mean']*100:+5.2f}% diff={s['diff']*100:+5.2f}%")


if __name__ == "__main__":
    main()
