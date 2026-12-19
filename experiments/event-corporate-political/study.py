#!/usr/bin/env python3
"""Card-exact event study — lab-corporate-political-events (OPS-2704).

Spec (card + prereg.yml, both committed before scoring):
  CAR windows [-1,+1], [-1,+5], [-1,+21] trading days (m1p1/m1p5/m1p21).
  Market-model CAR identical to event_study.car: est window [-60,-11]
  vs SET bench, >=30 joint obs, OLS with intercept, tr_close panels.
  Placebo A (primary, card spec): same t0, matched names — same-sector
    SMAP basket mates when available else all panel names — excluding
    any name with a catalog event (any class) within +/-21td.
  Placebo B (robustness): anchor-shift random dates on same ticker.
  Political classes: SET index window log-return vs all-days pool.
  Verdicts per prereg.yml (NULL|MONITOR|KILL|PROMOTE).

Why not research/event_pipeline.py: its cells are per-entity panels —
cross-sectional single-stock events (n=1-5 per ticker) can never pool
to min_n, so every corporate cell would read underpowered-NULL. This
script pools events class-wide, which is the card's design.

Run: .venv/bin/python study.py [--classes a,b] [--quick]
"""
import argparse
import bisect
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
EXP = REPO / "experiments"
sys.path.insert(0, str(EXP / "fdi-sector-impact" / "research"))
import scheduled_events_lib as L          # noqa: E402

DATA = ROOT / "data"
CAT = ROOT / "catalog"
SMAP = yaml.safe_load(open(EXP / "fdi-sector-impact" / "sector_map.yml"))
PREREG = yaml.safe_load(open(ROOT / "prereg.yml"))

WINDOWS = {"m1p1": (-1, 1), "m1p5": (-1, 5), "m1p21": (-1, 21)}
EST_LO, EST_HI, MIN_EST = -60, -11, 30
EXCL_TD = 21          # non-event window around real events
PLACEBO_CAP = 80      # matched names sampled per event
B_BOOT = 2000
B_ANCHOR = 300        # anchor-shift candidates per ticker
ALPHA = 0.05
MON_P = 0.20
INDEX_TICKERS = {"SET", "SET50", "SET100", "SETHD", "MAI"}

CORP_CLASSES = ["exec_change", "product_launch", "ma_announcement",
                "buyback", "rights_issue", "dividend_declaration"]
POL_CLASSES = ["no_confidence", "budget_reading"]
# catalog file stem -> store class
CAT_MAP = {"rights_issue_ann": "rights_issue",
           "dividend_decl_ann": "dividend_declaration",
           "product_launch_news": "product_launch"}


# ------------------------------------------------------------------ data
def bench():
    bf = L.bench_frame("SET")
    return bf["date"].values, bf["ret"].values.astype(float)


def load_panels(tickers, cal):
    """ticker -> np.array of tr_close log returns aligned to cal."""
    calidx = pd.DatetimeIndex(cal)
    panels = {}
    for t in tickers:
        s = L.load_px(t, tr=True)
        if s is None or len(s.dropna()) <= 100:
            continue
        sub = s.reindex(calidx).ffill()
        panels[t] = np.log(sub / sub.shift(1)).values.astype(float)
    return panels


def car_at(R, B, t0, windows=WINDOWS):
    """Market-model CAR at bench index t0 — event_study.car math on
    raw arrays. Returns dict window->car or None."""
    n = len(B)
    i0 = t0 + EST_LO                 # t0-60
    i1 = t0 + EST_HI + 1             # exclusive end -> t0-10
    if i0 < 0 or i1 > n:
        return None
    m = B[i0:i1]
    s = R[i0:i1]
    ok = np.isfinite(m) & np.isfinite(s)
    if ok.sum() < MIN_EST:
        return None
    mc, sc = m[ok], s[ok]
    vm = np.var(mc)
    b = float(np.cov(mc, sc, ddof=0)[0, 1] / vm) if vm > 0 else 0.0
    a = float(sc.mean() - b * mc.mean())
    out = {}
    for w, (lo, hi) in windows.items():
        j0, j1 = t0 + lo, t0 + hi + 1
        if j0 < 0 or j1 > n:
            out[w] = np.nan
            continue
        mm = B[j0:j1]
        ss = R[j0:j1]
        ok2 = np.isfinite(mm) & np.isfinite(ss)
        if not ok2.any():
            out[w] = np.nan
            continue
        out[w] = float((ss[ok2] - (a + b * mm[ok2])).sum())
    return out


def window_raw(R, B, t0):
    """Raw window sums (stock, bench) for transparency columns."""
    out = {}
    for w, (lo, hi) in WINDOWS.items():
        j0, j1 = t0 + lo, t0 + hi + 1
        if j0 < 0 or j1 > len(B):
            out[w] = (np.nan, np.nan)
            continue
        ss, mm = R[j0:j1], B[j0:j1]
        ok = np.isfinite(ss) & np.isfinite(mm)
        if not ok.any():
            out[w] = (np.nan, np.nan)
        else:
            out[w] = (float(ss[ok].sum()), float(mm[ok].sum()))
    return out


# ------------------------------------------------------------------ events
def load_corp_events():
    evs = defaultdict(list)
    for fp in sorted(CAT.glob("*.jsonl")):
        cls = CAT_MAP.get(fp.stem, fp.stem)
        if cls not in CORP_CLASSES:
            continue
        for line in open(fp, encoding="utf-8"):
            r = json.loads(line)
            evs[cls].append({
                "id": r["id"], "date": r["ann_date"],
                "ticker": (r.get("entity") or "").upper(),
                "title": r.get("title"), "src": r.get("source"),
                "subtype": r.get("subtype"),
                "meta": r.get("meta") or {}})
    return evs


def load_pol_events():
    evs = {}
    for cls in POL_CLASSES:
        y = yaml.safe_load(open(CAT / f"{cls}.yml"))
        evs[cls] = [{"id": e["id"], "date": e["date"],
                     "ticker": "SET", "title": e.get("label"),
                     "src": "hand-built calendar", "subtype": None,
                     "meta": {"confidence": e.get("confidence"),
                              "note": e.get("note")}}
                    for e in y["events"]]
    return evs


# ------------------------------------------------------------------ placebo
def build_event_t0s(all_events, dates):
    m = defaultdict(list)
    for evs in all_events.values():
        for e in evs:
            i = bisect.bisect_left(dates, np.datetime64(e["date"]))
            if i < len(dates):
                m[e["ticker"]].append(i)
    return {t: sorted(v) for t, v in m.items()}


def has_event_near(evmap, ticker, t0, excl=EXCL_TD):
    v = evmap.get(ticker)
    if not v:
        return False
    i = bisect.bisect_left(v, t0)
    for j in (i - 1, i):
        if 0 <= j < len(v) and abs(v[j] - t0) <= excl:
            return True
    return False


def sector_mates(ticker, all_tickers):
    mates = set()
    for ticks in SMAP["th"].values():
        if ticker in ticks:
            mates.update(t for t in ticks if t != ticker)
    return [t for t in mates if t in all_tickers]


# ------------------------------------------------------------------ stats
def era_halves(dates, vals):
    v = np.asarray(vals, dtype=float)
    d = pd.to_datetime(pd.Series(list(dates)))
    ok = np.isfinite(v)
    v, d = v[ok], d[ok]
    if len(v) < 6:
        return np.array([]), np.array([])
    med = d.median()
    return v[d <= med], v[d > med]


def boot_p(real_mean, pool, n, B=B_BOOT, seed=7):
    pool = np.asarray(pool, dtype=float)
    pool = pool[np.isfinite(pool)]
    if len(pool) < max(10, n) or real_mean is None \
            or not np.isfinite(real_mean):
        return {"p_two": None, "p_greater": None, "p_less": None,
                "n_pool": int(len(pool))}
    rng = np.random.default_rng(seed)
    reps = np.array([pool[rng.integers(0, len(pool), n)].mean()
                     for _ in range(B)])
    return {"p_two": float((1 + np.sum(np.abs(reps) >= abs(real_mean)))
                           / (B + 1)),
            "p_greater": float((1 + np.sum(reps >= real_mean)) / (B + 1)),
            "p_less": float((1 + np.sum(reps <= real_mean)) / (B + 1)),
            "n_pool": int(len(pool)),
            "pool_mean": float(pool.mean()),
            "pool_std": float(pool.std())}


def ols_t(x):
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    n = len(x)
    if n < 3:
        return np.nan, np.nan
    m, s = x.mean(), x.std(ddof=1)
    return float(m), (float(m / (s / np.sqrt(n))) if s > 0 else np.nan)


def verdict_cell(n, mean, t, p_two, e1m, e2m, spec):
    """e1m/e2m = era-half MEANS (floats or None)."""
    min_n = int(spec.get("min_n", 15))
    min_eff = float(spec.get("min_effect", 0.005))
    expect = spec.get("expect")
    if n == 0:
        return "NULL", ["no-observations"]
    if n < min_n:
        if p_two is not None and p_two <= MON_P:
            return "MONITOR", [f"underpowered n={n}<{min_n} "
                               f"p={p_two:.3f}"]
        return "NULL", [f"underpowered n={n}<{min_n}"]
    era_ok = None
    if e1m is not None and e2m is not None and mean is not None:
        s = np.sign(mean)
        era_ok = bool(np.sign(e1m) == s and np.sign(e2m) == s)
    if p_two is not None and p_two <= ALPHA:
        if era_ok is False:
            return "MONITOR", ["survives placebo but era-unstable"]
        if expect and expect != "null" and mean is not None:
            exp_sign = 1 if expect == "bullish" else -1
            if np.sign(mean) == -exp_sign and era_ok:
                return "KILL", [f"reliable opposite effect "
                                f"mean={mean:+.4f} vs {expect}"]
        if abs(mean or 0) >= min_eff:
            return "PROMOTE", [f"p={p_two:.4f} era-stable "
                               f"mean={mean:+.4f}"]
        return "MONITOR", [f"p={p_two:.4f} but |mean| "
                           f"{abs(mean or 0):.4f} < {min_eff}"]
    if p_two is not None and p_two <= MON_P:
        return "MONITOR", [f"nominal p={p_two:.4f}"]
    if expect and expect != "null" and era_ok and mean is not None:
        exp_sign = 1 if expect == "bullish" else -1
        if np.sign(mean) == -exp_sign and t is not None \
                and abs(t) >= 2:
            return "KILL", [f"powered opposite-sign mean={mean:+.4f} "
                            f"t={t:.2f}"]
    return "NULL", [f"p={p_two} > alpha"]


RANK = {"NULL": 0, "KILL": 1, "MONITOR": 2, "PROMOTE": 3}


# ------------------------------------------------------------------ run
def run_corp_class(cls, events, cal, B, panels, evmap_all, rng):
    spec = PREREG["classes"][cls]
    car_cache = {}

    def cars_for(t, i):
        key = (t, i)
        if key not in car_cache:
            car_cache[key] = car_at(panels[t], B, i)
        return car_cache[key]

    rows = []
    pools_a = {w: [] for w in WINDOWS}
    pools_b = {w: [] for w in WINDOWS}
    real_by_ticker = defaultdict(list)
    scored = []
    n_edge = 0
    for e in events:
        t = e["ticker"]
        if t not in panels:
            n_edge += 1
            continue
        i = int(np.searchsorted(cal, np.datetime64(e["date"]),
                                side="left"))
        if i >= len(cal):
            n_edge += 1
            continue
        cars = cars_for(t, i)
        if cars is None:
            n_edge += 1
            continue
        raw = window_raw(panels[t], B, i)
        scored.append((e, i, cars, raw))
        real_by_ticker[t].append(i)

    # ---- placebo A: matched names at same t0 ----
    for e, i, cars, raw in scored:
        t = e["ticker"]
        mates = sector_mates(t, set(panels))
        if len(mates) < 10:
            mates = [x for x in panels if x != t]
        else:
            mates = [x for x in mates if x != t]
        elig = [x for x in mates
                if not has_event_near(evmap_all, x, i)]
        # sector pool too thin after event-exclusion -> market-wide
        # non-event fallback (documented in report)
        if len(elig) < 10:
            elig = [x for x in panels if x != t
                    and not has_event_near(evmap_all, x, i)]
        if len(elig) > PLACEBO_CAP:
            elig = list(rng.choice(elig, PLACEBO_CAP, replace=False))
        for w in WINDOWS:
            vals = []
            for x in elig:
                c = cars_for(x, i)
                if c is not None and np.isfinite(c.get(w, np.nan)):
                    vals.append(c[w])
            pools_a[w].extend(vals)
            rows.append({"class": cls, "event_id": e["id"],
                         "date": e["date"], "ticker": t, "window": w,
                         "car": cars.get(w), "raw": raw[w][0],
                         "bench": raw[w][1],
                         "n_placebo_a": len(vals)})

    # ---- placebo B: anchor-shift same ticker ----
    for t, t0s in real_by_ticker.items():
        if t not in panels:
            continue
        t0s = sorted(set(t0s))
        lo = max(1 - EST_LO, t0s[0] - 120)
        hi = min(len(cal) - 22, t0s[-1] + 120)
        cand = [i for i in range(lo, hi)
                if all(abs(i - r) > EXCL_TD for r in t0s)]
        if len(cand) > B_ANCHOR:
            cand = list(rng.choice(cand, B_ANCHOR, replace=False))
        for i in cand:
            c = cars_for(t, int(i))
            if c is None:
                continue
            for w in WINDOWS:
                if np.isfinite(c.get(w, np.nan)):
                    pools_b[w].append(c[w])

    cells = []
    rdf = pd.DataFrame(rows)
    for w in WINDOWS:
        sub = rdf[rdf["window"] == w].dropna(subset=["car"])
        vals = sub["car"].values
        n = len(vals)
        mean, tstat = ols_t(vals)
        e1, e2 = era_halves(sub["date"].values, vals)
        m1 = float(e1.mean()) if len(e1) else None
        m2 = float(e2.mean()) if len(e2) else None
        pa = boot_p(mean, pools_a[w], n)
        pb = boot_p(mean, pools_b[w], n, seed=11)
        p_use = pa["p_two"] if pa["p_two"] is not None else pb["p_two"]
        vv, reasons = verdict_cell(n, mean, tstat, p_use, m1, m2, spec)
        cells.append({"class": cls, "window": w, "n": n,
                      "mean": mean,
                      "median": float(np.median(vals)) if n else np.nan,
                      "t": tstat, "e1_mean": m1, "e2_mean": m2,
                      "p_a": pa, "p_b": pb, "verdict": vv,
                      "reasons": reasons})
    best = max(cells, key=lambda c: RANK[c["verdict"]]) \
        if cells else {"verdict": "NULL", "reasons": ["no cells"]}
    return {"class": cls, "n_events_store": len(events),
            "n_scored": len(scored), "edge_misses": n_edge,
            "cells": cells, "verdict": best["verdict"],
            "verdict_reasons": best.get("reasons", []),
            "rows": rows}


def run_pol_class(cls, events, cal, B):
    """Market-level: SET index window log-return vs all-days pool."""
    spec = PREREG["classes"][cls]
    n = len(cal)
    pools = {w: [] for w in WINDOWS}
    hi_valid = n - max(hi for _, hi in WINDOWS.values()) - 1
    for i in range(60, hi_valid):
        for w, (lo, hi) in WINDOWS.items():
            seg = B[i + lo:i + hi + 1]
            seg = seg[np.isfinite(seg)]
            if len(seg):
                pools[w].append(float(seg.sum()))
    rows = []
    n_scored = 0
    for e in events:
        i = int(np.searchsorted(cal, np.datetime64(e["date"]),
                                side="left"))
        if i >= n:
            continue
        n_scored += 1
        for w, (lo, hi) in WINDOWS.items():
            j0, j1 = i + lo, i + hi + 1
            seg = B[j0:j1] if 0 <= j0 and j1 <= n else np.array([])
            seg = seg[np.isfinite(seg)]
            v = float(seg.sum()) if len(seg) else np.nan
            rows.append({"class": cls, "event_id": e["id"],
                         "date": e["date"], "ticker": "SET",
                         "window": w, "car": v, "raw": v, "bench": v,
                         "n_placebo_a": len(pools[w])})
    cells = []
    rdf = pd.DataFrame(rows)
    for w in WINDOWS:
        sub = rdf[rdf["window"] == w].dropna(subset=["car"])
        vals = sub["car"].values
        nn = len(vals)
        mean, tstat = ols_t(vals)
        e1, e2 = era_halves(sub["date"].values, vals)
        m1 = float(e1.mean()) if len(e1) else None
        m2 = float(e2.mean()) if len(e2) else None
        pa = boot_p(mean, pools[w], nn)
        vv, reasons = verdict_cell(nn, mean, tstat, pa["p_two"],
                                   m1, m2, spec)
        cells.append({"class": cls, "window": w, "n": nn,
                      "mean": mean,
                      "median": float(np.median(vals)) if nn else np.nan,
                      "t": tstat, "e1_mean": m1, "e2_mean": m2,
                      "p_a": pa, "p_b": {"p_two": None},
                      "verdict": vv, "reasons": reasons})
    best = max(cells, key=lambda c: RANK[c["verdict"]]) \
        if cells else {"verdict": "NULL", "reasons": ["no cells"]}
    return {"class": cls, "n_events_store": len(events),
            "n_scored": n_scored, "cells": cells,
            "verdict": best["verdict"],
            "verdict_reasons": best.get("reasons", []),
            "rows": rows}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--classes",
                    default=",".join(CORP_CLASSES + POL_CLASSES))
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()
    global B_BOOT, B_ANCHOR, PLACEBO_CAP
    if args.quick:
        B_BOOT, B_ANCHOR, PLACEBO_CAP = 200, 60, 30

    cal, B = bench()
    print(f"bench: {len(cal)} days "
          f"{pd.Timestamp(cal[0]).date()}..{pd.Timestamp(cal[-1]).date()}",
          flush=True)

    # all panel tickers once (placebo universe + event names)
    pit_dir = Path(L.PIT_TR)
    all_have = sorted(p.stem.upper() for p in pit_dir.glob("*.csv")
                      if p.stem.upper() not in INDEX_TICKERS)
    print(f"loading {len(all_have)} pit panels...", flush=True)
    panels = load_panels(all_have, cal)
    print(f"loaded {len(panels)} panels", flush=True)

    corp = load_corp_events()
    pol = load_pol_events()
    all_events = {**corp, **pol}
    evmap_all = build_event_t0s(all_events, cal)
    rng = np.random.default_rng(7)

    wanted = [c.strip() for c in args.classes.split(",") if c.strip()]
    DATA.mkdir(exist_ok=True)
    for cls in wanted:
        if cls in POL_CLASSES:
            res = run_pol_class(cls, pol[cls], cal, B)
        else:
            res = run_corp_class(cls, corp.get(cls, []), cal, B,
                                 panels, evmap_all, rng)
        rows = res.pop("rows")
        pd.DataFrame(rows).to_csv(DATA / f"study_{cls}.csv",
                                  index=False)
        json.dump(res, open(DATA / f"study_{cls}.json", "w"),
                  indent=1, default=str)
        print(f"[{cls}] events={res['n_events_store']} "
              f"scored={res['n_scored']} edge={res.get('edge_misses', 0)} "
              f"VERDICT={res['verdict']}", flush=True)
        for c in res["cells"]:
            pa = c["p_a"]
            pstr = f"{pa['p_two']:.3f}" if pa.get("p_two") is not None \
                else "-"
            mn = c["mean"]
            print(f"   {c['window']:6s} n={c['n']:4d} "
                  f"mean={mn * 100:+.2f}% " if mn is not None else
                  f"   {c['window']:6s} n={c['n']:4d} mean=nan ",
                  end="")
            print(f"t={c['t']} pA={pstr} -> {c['verdict']}", flush=True)


if __name__ == "__main__":
    main()
