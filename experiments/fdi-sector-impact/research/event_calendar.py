#!/usr/bin/env python3
"""Event-calendar analysis: timing regularity + anticipation drift.

Card lab-event-calendar-analysis (follow-on to OPS-2596/OPS-2607/OPS-2616).
Tony's question: "some events are always on time or drift a little — plan
advance monitoring, catch the opportunity when it arrives; prove it with
history data."

Per event class (research/event_classes.yml):

  1. TIMING REGULARITY — month-of-year + ISO-week histograms of past
     event dates with chi-square vs uniform; successive-interval stats
     (mean/std/CV) to size the monitoring window; interval-trend and
     month-profile-shift tests for the "drifting" verdict.

  2. ANTICIPATION DRIFT — market-model CAR over extended pre-windows
     m20_0/m60_0 (plus pure-pre m20_1/m60_1 and m5_0 reference) vs
     PLACEBO dates. Design: one CAR grid per (market, basket) computed
     at EVERY valid trading day — the all-days column IS the placebo
     distribution, plus a month-matched subset (same month-of-year,
     class-year range +-1) that controls seasonal 'always up in
     December'. Dense scheduled classes (FOMC ~6wk spacing, BOT MPC)
     leave no clean random-date pool under a +-60d exclusion — the
     all-days null is the honest control there, with ~3% event-day
     contamination disclosed as conservative. Sparse classes keep full
     month-matched power. Tests are on MEANS via bootstrap (the
     KNOWN_PITFALLS lesson: |CAR|>2% fires ~88% of the time at random
     dates on volatile names — never test |CAR| thresholds).

  3. OUTPUT — per-class timing verdict {scheduled|drifting|irregular|
     insufficient} + recommended watch-window; classes with surviving
     anticipation signal get car_signal=true for the idea-register
     hypothesis step.

CAR engine: event_study.car() with WINDOWS extended (m20_0/m60_0/
m20_1/m60_1). Baskets: explicit class list, or es.event_baskets()
sector_tags expansion for catalog classes; single-ticker panels
(SET50, GLD, ...) augmented like news_event_study.

Run: .venv/bin/python research/event_calendar.py [--classes a,b]
     [--boot 4000] [--seed 7]
Outputs (data/, gitignored): event_calendar_{classes,car_cells,
events}.csv + event_calendar_summary.json
"""
import json
import math
import os
import sys
from datetime import date, timedelta

import numpy as np
import pandas as pd
import yaml
from scipy import stats as sstats

ROOT = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(ROOT)                      # experiments/fdi-sector-impact
sys.path.insert(0, EXP)
import event_study as es                        # noqa: E402
import news_event_study as nes                  # noqa: E402

CATDIR = os.path.join(EXP, "catalog")
OUT = os.path.join(EXP, "data")
CLASSES_YML = os.path.join(ROOT, "event_classes.yml")

# extended pre-windows for anticipation drift (spec: m20_0/m60_0)
es.WINDOWS.update({
    "m20_0": (-20, 0), "m60_0": (-60, 0),
    "m20_1": (-20, -1), "m60_1": (-60, -1),
})
FOCUS_WINDOWS = ["m5_0", "m20_1", "m20_0", "m60_1", "m60_0"]
MIN_UNIQUE_FOR_TIMING = 6


# ---------------------------------------------------------------- classes

def _match_where(rec, spec):
    for f, want in (spec.get("where") or {}).items():
        v = rec.get(f)
        if isinstance(want, list):
            if v not in want:
                return False
        elif v != want:
            return False
    return True


def _match_contains(rec, specs):
    for spec in specs or []:
        v = str(rec.get(spec["field"]) or "")
        if spec["contains"].lower() in v.lower():
            return True
    return False


def load_catalog_events(mkt):
    """All catalog event dicts for a market: FDI catalog + news_events."""
    out = []
    for fn in (f"events_{mkt}.jsonl", f"news_events_{mkt}.jsonl"):
        p = os.path.join(CATDIR, fn)
        if not os.path.exists(p):
            continue
        for line in open(p):
            line = line.strip()
            if line:
                e = json.loads(line)
                e["_catalog_file"] = fn
                out.append(e)
    return out


def class_events(cls, mkt):
    """Return list of event dicts {date, kind, approx, note, rec}.

    `rec` is the raw catalog record (needed for basket expansion) or None
    for curated archive dates.
    """
    evs = []
    for d in cls.get("dates") or []:
        evs.append({"date": d["date"], "kind": d.get("kind", "scheduled"),
                    "approx": bool(d.get("approx")),
                    "note": d.get("note"), "rec": None})
    # dates_csv: data/<file> CSV with pub_date (or date) + optional
    # data_month — for collector-driven classes (e.g. moc_trade_monthly)
    csvf = cls.get("dates_csv")
    if csvf:
        import csv as _csv
        p = os.path.join(EXP, "data", csvf)
        if os.path.exists(p):
            for row in _csv.DictReader(open(p)):
                d = row.get("pub_date") or row.get("date")
                if not d:
                    continue
                evs.append({"date": d, "kind": "scheduled",
                            "approx": False,
                            "note": ("release for data month "
                                     + row.get("data_month", "")),
                            "rec": None})
        else:
            print(f"  !! dates_csv {csvf} missing for {cls['id']} "
                  "(run the collector first)", flush=True)
    cat = cls.get("catalog")
    if cat:
        for e in load_catalog_events(mkt):
            if os.path.basename(cat["file"]) != e["_catalog_file"]:
                continue
            ok = True
            if cat.get("where"):
                ok = ok and _match_where(e, cat)
            if cat.get("where_contains"):
                ok = ok and _match_contains(e, cat["where_contains"])
            if not ok:
                continue
            evs.append({"date": e["date"],
                        "kind": e.get("kind", "scheduled"),
                        "approx": bool(e.get("approx")),
                        "note": e.get("note") or e.get("headline"),
                        "rec": e})
    # news_events merge: event_type == class id joins the class (the
    # 'as it grows' hook — e.g. motor_show results-day items)
    for e in load_catalog_events(mkt):
        if e["_catalog_file"] != f"news_events_{mkt}.jsonl":
            continue
        if e.get("event_type") != cls["id"]:
            continue
        if any(x["date"] == e["date"] and x.get("rec") is e for x in evs):
            continue
        if cat and _match_where(e, cat):
            continue  # already pulled via catalog spec
        evs.append({"date": e["date"], "kind": "scheduled",
                    "approx": False, "note": e.get("headline"),
                    "rec": e, "_news_merge": True})
    # dedupe identical (date, rec-id) keeping order
    seen, out = set(), []
    for e in evs:
        key = (e["date"], id(e["rec"]))
        if key in seen:
            continue
        seen.add(key)
        out.append(e)
    return out


def class_baskets(cls, ev):
    """Basket list for one event of this class."""
    if cls.get("baskets"):
        return list(cls["baskets"])
    rec = ev.get("rec")
    if rec is None:
        return []
    if "event_type" in rec:      # news_events schema
        return nes.news_baskets(rec, ev["_mkt"])
    return es.event_baskets(rec, ev["_mkt"])


def expected_sign(ev, basket):
    rec = ev.get("rec")
    if rec is not None and "event_type" in rec:
        return nes.expected_sign(rec, basket)
    # FDI catalog `direction` is inbound/outbound (flow direction), not a
    # market sign — the class-level expected_dir carries the expectation.
    return {"bullish": 1, "bearish": -1}.get(
        ev.get("_class_dir") or "", 0)


# ---------------------------------------------------------------- timing

def timing_stats(datestrs):
    """datestrs: sorted unique ISO dates (scheduled-kind only)."""
    ds = [date.fromisoformat(d) for d in datestrs]
    n = len(ds)
    out = {"n_unique_dates": n}
    if n == 0:
        return out
    months = np.array([d.month for d in ds])
    weeks = np.array([d.isocalendar()[1] for d in ds])
    doy = np.array([d.timetuple().tm_yday for d in ds])
    yrs = np.array([d.year for d in ds])

    mc = np.bincount(months, minlength=13)[1:]
    out["month_hist"] = {str(m): int(c) for m, c in enumerate(mc, 1) if c}
    if n >= 12:
        chi = sstats.chisquare(mc)
        out["month_chi2"] = float(chi.statistic)
        out["month_chi2_p"] = float(chi.pvalue)
    else:
        out["month_chi2_p"] = None
        out["month_chi2_note"] = "underpowered (n<12)"
    out["modal_month"] = int(mc.argmax() + 1)
    out["modal_month_share"] = float(mc.max() / n)

    # ISO-week concentration: mean resultant length on circular weeks
    ang = 2 * np.pi * (weeks - 1) / 52.0
    R = float(np.hypot(np.cos(ang).mean(), np.sin(ang).mean()))
    out["week_R"] = R
    wc = pd.Series(weeks).value_counts().sort_values(ascending=False)
    out["top_weeks"] = {int(w): int(c) for w, c in wc.head(4).items()}

    iv = np.diff([d.toordinal() for d in ds])
    if len(iv):
        out["interval_days"] = {
            "n": int(len(iv)), "mean": float(iv.mean()),
            "std": float(iv.std(ddof=1)) if len(iv) > 1 else 0.0,
            "cv": float(iv.std(ddof=1) / iv.mean())
            if len(iv) > 1 and iv.mean() else None,
            "min": int(iv.min()), "max": int(iv.max())}
    else:
        out["interval_days"] = None

    # drift detectors
    if len(iv) >= 4:
        slope, intercept, r, p, _ = sstats.linregress(
            np.arange(len(iv)), iv)
        out["interval_trend"] = {"slope_days_per_interval": float(slope),
                                 "p": float(p)}
    # month-profile shift: early vs late half of the sample
    mid = ds[n // 2]
    early = [d.month for d in ds if d <= mid]
    late = [d.month for d in ds if d > mid]
    if len(early) >= 4 and len(late) >= 4:
        tab = np.zeros((2, 12), dtype=int)
        for m in early:
            tab[0, m - 1] += 1
        for m in late:
            tab[1, m - 1] += 1
        try:
            chi2, p, _, _ = sstats.chi2_contingency(tab)
            out["month_shift_p"] = float(p)
        except ValueError:
            out["month_shift_p"] = None
    # day-of-year drift for single-season (annual) classes
    if len(set(yrs)) >= 3 and np.ptp(doy) < 60:
        sl, _, _, p, _ = sstats.linregress(yrs, doy)
        out["doy_trend"] = {"slope_days_per_year": float(sl), "p": float(p)}
    return out


def timing_verdict(cls, ts):
    n = ts.get("n_unique_dates", 0)
    if n < MIN_UNIQUE_FOR_TIMING:
        return "insufficient"
    iv = ts.get("interval_days") or {}
    cv = iv.get("cv")
    cv = cv if cv is not None else 9.9
    cal = bool(cls.get("calendar_known"))
    month_sig = (ts.get("month_chi2_p") is not None
                 and ts["month_chi2_p"] < 0.05
                 and ts.get("modal_month_share", 0) >= 0.4)
    if cal and cv <= 0.45:
        return "scheduled"
    if cal:
        return "drifting"          # published calendar but realized
    #                                # dates wander — quasi-regular at best
    if cv <= 0.6 or month_sig:
        return "drifting"
    return "irregular"


def watch_window(cls, ts, car_signal):
    """Recommended advance-monitoring window."""
    v = timing_verdict(cls, ts)
    if v == "insufficient":
        return {"type": "none", "basis": "too few dated events"}
    if v == "irregular":
        return {"type": "none",
                "basis": "no calendar regularity — react to headlines"}
    iv = ts.get("interval_days") or {}
    med_iv = iv.get("mean") or 365.0
    sd_iv = iv.get("std") or med_iv * 0.1
    # next predicted date: last observed + median interval (curated
    # classes may carry announced future dates — use them if present)
    fut = [d["date"] for d in (cls.get("dates") or [])
           if d["date"] > str(date.today())]
    if fut:
        nxt = min(fut)
        basis = "announced schedule"
    else:
        last = max(ts.get("_dates", [])) if ts.get("_dates") else None
        if last is None:
            return {"type": "none", "basis": "no dates"}
        nxt = (date.fromisoformat(last)
               + timedelta(days=med_iv)).isoformat()
        basis = f"last+median interval ({med_iv:.0f}d)"
    # pre-drift classes get a longer lead-in watch
    lead = 25 if car_signal else 5
    hw = max(3.0, 2.0 * sd_iv) if car_signal else max(2.0, sd_iv)
    w0 = (date.fromisoformat(nxt) - timedelta(days=lead + hw)).isoformat()
    w1 = (date.fromisoformat(nxt) + timedelta(days=hw)).isoformat()
    return {"type": "window", "next_date": nxt, "window_start": w0,
            "window_end": w1, "basis": basis,
            "car_signal": bool(car_signal)}


# ---------------------------------------------------------------- CAR/placebo

def t0_index(bench_dates, datestr):
    ed = np.datetime64(pd.Timestamp(datestr))
    fut = bench_dates[bench_dates >= ed]
    if len(fut) == 0:
        return None
    return int(np.where(bench_dates == fut[0])[0][0])


# restrict the CAR engine to the focus windows — car() iterates the
# global WINDOWS dict; the study only needs the pre-window family
es.WINDOWS = {w: es.WINDOWS[w] for w in FOCUS_WINDOWS}


def car_at(panel_ret, bench_ret, t0i):
    try:
        return es.car(panel_ret, bench_ret, t0i)
    except Exception:
        return None


def basket_car_grid(panel_ret, bench_ret, n):
    """CARs at EVERY valid t0 -> DataFrame indexed by t0i, columns =
    FOCUS_WINDOWS. This is the all-days placebo distribution AND the
    lookup table for real events — computed once per basket and shared
    by every class (dense scheduled classes like FOMC leave no clean
    random-date pool; the all-days null is the honest control, with the
    ~3% event-day contamination disclosed as conservative)."""
    rows = {}
    panel = panel_ret.reset_index(drop=True)
    for i in range(-es.EST_LO, n - 1):
        cars = car_at(panel, bench_ret, i)
        if cars is None:
            continue
        rows[i] = {w: cars.get(w, np.nan) for w in FOCUS_WINDOWS}
    return pd.DataFrame.from_dict(rows, orient="index")


def bootstrap_p(real_vals, plac_vals, B, rng, abs_mode=False):
    """Two-sided bootstrap p: is mean(real) extreme vs resampled plac
    means? Returns (p, real_mean, plac_mean)."""
    rv = np.asarray([v for v in real_vals if v is not None
                     and not (isinstance(v, float) and np.isnan(v))])
    pv = np.asarray([v for v in plac_vals if v is not None
                     and not (isinstance(v, float) and np.isnan(v))])
    if abs_mode:
        rv, pv = np.abs(rv), np.abs(pv)
    if len(rv) < 2 or len(pv) < 10:
        return None, (float(rv.mean()) if len(rv) else None), \
            (float(pv.mean()) if len(pv) else None)
    real_mean = float(rv.mean())
    plac_mean = float(pv.mean())
    idx = rng.integers(0, len(pv), size=(B, len(rv)))
    means = pv[idx].mean(axis=1)
    p = float(min((means >= real_mean).mean(),
                  (means <= real_mean).mean()) * 2)
    p = min(1.0, p)
    return p, real_mean, plac_mean


def run_class_car(cls, mkt, bench, panels, bench_ret, bench_dates,
                  grids, rng, B):
    """Compute real + placebo CARs for one class using the shared
    per-basket CAR grids. Returns (cells, events, real_rows)."""
    evs = class_events(cls, mkt)
    for e in evs:
        e["_mkt"] = mkt
        e["_class_dir"] = cls.get("expected_dir")
    # gather (event, basket) pairs — augment panels BEFORE filtering so
    # single-ticker baskets (SET50, GLD, ...) resolve
    pairs = []
    for e in evs:
        t0i = t0_index(bench_dates, e["date"])
        if t0i is None or t0i < -es.EST_LO:   # est window needs t0i>=60
            continue
        for b in class_baskets(cls, e):
            pairs.append({"ev": e, "basket": b, "t0i": t0i})
    if not pairs:
        return [], evs, []
    needed = {p["basket"] for p in pairs}
    panels = nes.augment_panels(mkt, bench, panels, needed)
    obs = [p for p in pairs if p["basket"] in panels]
    if not obs:
        return [], evs, []
    for b in needed:
        if b in panels and (mkt, b) not in grids:
            print(f"  [grid] {mkt}/{b} ...", flush=True)
            grids[(mkt, b)] = basket_car_grid(
                panels[b], bench_ret, len(bench))

    real_rows = []
    cell_real = {}     # (basket, window) -> [car]
    for o in obs:
        g = grids.get((mkt, o["basket"]))
        if g is None or o["t0i"] not in g.index:
            continue
        row = g.loc[o["t0i"]]
        exp = expected_sign(o["ev"], o["basket"])
        for w in FOCUS_WINDOWS:
            v = row.get(w, np.nan)
            if v is None or (isinstance(v, float) and np.isnan(v)):
                continue
            real_rows.append({
                "class": cls["id"], "date": o["ev"]["date"],
                "basket": o["basket"], "window": w, "car": float(v),
                "expected_sign": exp,
                "sign_hit": int(np.sign(v) == exp) if exp else "",
                "kind": o["ev"]["kind"]})
            cell_real.setdefault((o["basket"], w), []).append(float(v))

    # placebo pools per basket: all-days + month-matched
    cells = []
    di = pd.DatetimeIndex(bench_dates)
    for b in sorted({o["basket"] for o in obs}):
        g = grids.get((mkt, b))
        if g is None:
            continue
        bdates = sorted({o["ev"]["date"] for o in obs
                         if o["basket"] == b})
        months = {pd.Timestamp(d).month for d in bdates}
        yrs = [pd.Timestamp(d).year for d in bdates]
        y0, y1 = min(yrs) - 1, max(yrs) + 1
        month_mask = np.array([
            (di[i].month in months) and (y0 <= di[i].year <= y1)
            for i in g.index])
        pools = {"all": g.index.values,
                 "month": g.index.values[month_mask]}
        for pk, pidx in pools.items():
            if len(pidx) < 30:
                continue
            sub = g.loc[pidx]
            for w in FOCUS_WINDOWS:
                rv = cell_real.get((b, w), [])
                pv = sub[w].dropna().values
                if len(rv) < 2 or len(pv) < 30:
                    continue
                p_abs, rm, pm = bootstrap_p(rv, pv, B, rng, abs_mode=True)
                p_mean, _, _ = bootstrap_p(rv, pv, B, rng,
                                          abs_mode=False)
                cells.append({
                    "class": cls["id"], "basket": b, "window": w,
                    "placebo": pk, "n_real": len(rv), "n_plac": int(len(pv)),
                    "real_mean": rm, "plac_mean": pm,
                    "real_absmean": float(np.mean(np.abs(rv))),
                    "plac_absmean": float(np.mean(np.abs(pv))),
                    "p_abs": p_abs, "p_mean": p_mean})
    return cells, evs, real_rows


# ---------------------------------------------------------------- main

def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--classes", default=None,
                    help="comma-separated class ids")
    ap.add_argument("--boot", type=int, default=4000)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)

    spec = yaml.safe_load(open(CLASSES_YML))
    classes = spec["classes"]
    if args.classes:
        want = set(args.classes.split(","))
        classes = [c for c in classes if c["id"] in want]

    benches, panels = {}, {}
    for mkt in {c["market"] for c in classes}:
        b, p = es.build_panels(mkt)
        benches[mkt] = b.reset_index(drop=True)
        panels[mkt] = p
        print(f"[{mkt}] bench rows={len(b)} panels={len(p)}",
              flush=True)

    grids = {}   # (mkt, basket) -> CAR grid DataFrame (shared)
    all_cells, all_events, all_real = [], [], []
    class_rows = []
    for cls in classes:
        mkt = cls["market"]
        bench = benches[mkt]
        bench_ret = bench["ret"]
        bench_dates = bench["date"].values
        cells, evs, real_rows = run_class_car(
            cls, mkt, bench, panels[mkt], bench_ret, bench_dates,
            grids, rng, args.boot)
        all_cells += cells
        all_real += real_rows

        # timing stats on scheduled-kind unique PAST dates (announced
        # future dates feed watch_window via cls.dates, not the histogram)
        today = str(date.today())
        sched = sorted({e["date"] for e in evs
                        if e["kind"] == "scheduled" and e["date"] <= today})
        ts = timing_stats(sched)
        ts["_dates"] = sched
        tv = timing_verdict(cls, ts)

        # CAR signal: best (min) p_abs across cells — month-matched
        # placebo is the seasonality-robust headline; Bonferroni-ish
        # disclosure uses baskets x windows x 2 placebo kinds as n_cells
        scored = [c for c in cells if c["p_abs"] is not None]
        n_cells = len({(c["basket"], c["window"]) for c in cells}) * 2
        best = None
        if scored:
            b = min(scored, key=lambda c: c["p_abs"])
            best = (b["p_abs"], b["basket"], b["window"], b["placebo"],
                    b["real_absmean"], b["plac_absmean"], b["n_real"])
        car_signal = (best is not None
                      and best[0] < 0.05 / max(1, n_cells))
        ww = watch_window(cls, ts, car_signal)
        class_rows.append({
            "class": cls["id"], "market": mkt, "label": cls["label"],
            "n_events": len(evs), "n_scheduled": len(sched),
            "timing_verdict": tv,
            "car_signal": car_signal,
            "car_best": (json.dumps(best) if best else None),
            "watch": json.dumps(ww),
            **{k: v for k, v in ts.items() if k != "_dates"}})
        print(f"[{cls['id']:>18s}] n={len(sched):3d} verdict={tv:12s} "
              f"car_signal={car_signal} best={best}", flush=True)

    # ---- outputs ----
    os.makedirs(OUT, exist_ok=True)
    pd.DataFrame(class_rows).to_csv(
        os.path.join(OUT, "event_calendar_classes.csv"), index=False)
    pd.DataFrame(all_cells).to_csv(
        os.path.join(OUT, "event_calendar_car_cells.csv"), index=False)
    pd.DataFrame(all_real).to_csv(
        os.path.join(OUT, "event_calendar_events.csv"), index=False)
    summ = {"generated": str(pd.Timestamp.now()),
            "classes": class_rows,
            "cells": all_cells}
    json.dump(summ, open(os.path.join(OUT, "event_calendar_summary.json"),
                         "w"), indent=1, default=str)
    print(f"wrote {OUT}/event_calendar_* "
          f"({len(class_rows)} classes, {len(all_cells)} cells, "
          f"{len(all_real)} real obs)")


if __name__ == "__main__":
    main()
