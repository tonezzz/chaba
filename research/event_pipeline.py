#!/usr/bin/env python3
"""Reusable event-class pipeline — card ops-event-research-framework
(OPS-2705; Tony-approved design chat 2026-12-19).

One tool for every event class. A class is a CONFIG ROW in
research/event_pipeline.classes.yml + a prereg file
research/prereg/<class>.yml + a store shard — never new code.

Stages (pre-registered order):
  1. prereg     load + hash research/prereg/<class>.yml — the spec is
                committed BEFORE scoring; pipeline refuses to score
                without it (unless --no-prereg for smoke tests).
  2. slice      read the class shard from experiments/event-store/
                (store.query) — READ-mostly; harvesters are the only
                writers.
  3. CAR        market-model CARs via the EXISTING engines —
                event_study.car() for basket/panel assets,
                scheduled_events_lib loaders for pit_th stock panels,
                window-sum excess for series assets (XAUUSD, USDTHB).
                Nothing is forked: this module imports their functions.
  4. era-split  median-date halves per cell (anomaly_sweep.era_halves).
  5. placebo    anchor_shift — same CAR stat at era-matched random
                anchors excluding +-exclusion_td around real events
                (OPS-0077 / anomaly_sweep convention).
  6. verdict    {NULL, MONITOR, KILL, PROMOTE} per cell, aggregated
                to the class verdict (best cell wins; KILL only when
                nothing better survives).

Asset-agnostic: asset presets fdi_th|fdi_us|pit_th|series — same
machinery runs SET stocks, XAUUSD, USDTHB, sector baskets. Parameterize
via asset_args, never hardcode an asset.

PIT rule: `anchor:` in config chooses ann_date OR effective_date
explicitly — the two are never conflated (MOC 25d-stale / NVDR
latest-day-only lessons).

Run:
  python3 research/event_pipeline.py --class macro_moc_trade [--quick]
  python3 research/event_pipeline.py --class X --no-prereg --quick
Outputs (gitignored): experiments/fdi-sector-impact/data/
  event_pipeline_<class>.csv + event_pipeline_<class>.json
"""
import argparse
import hashlib
import json
import math
import os
import sys

import numpy as np
import pandas as pd
import yaml

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXP = os.path.join(REPO, "experiments", "fdi-sector-impact")
EXP_RESEARCH = os.path.join(EXP, "research")
STORE_DIR = os.path.join(REPO, "experiments", "event-store")
OUT = os.path.join(EXP, "data")

for p in (EXP, EXP_RESEARCH, STORE_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

import event_study as es            # noqa: E402  CAR engine + fdi panels
import news_event_study as nes      # noqa: E402  single-ticker augment
import scheduled_events_lib as L    # noqa: E402  pit loaders + helpers
import anomaly_sweep as ASW         # noqa: E402  era_halves/pval/ols_t
import store as ESTORE              # noqa: E402  canonical event store

CLASSES_YML = os.path.join(REPO, "research", "event_pipeline.classes.yml")
PREREG_DIR = os.path.join(REPO, "research", "prereg")

WINDOWS = dict(es.WINDOWS)          # m5_0 d0 p5 p20 p63 m5p20 m5p63 m5p126
EST_LO, EST_HI, MIN_EST = es.EST_LO, es.EST_HI, es.MIN_EST


# ------------------------------------------------------------------ config
def load_classes(path=CLASSES_YML):
    return (yaml.safe_load(open(path)) or {}).get("classes") or {}


def prereg_path(cls):
    return os.path.join(PREREG_DIR, f"{cls}.yml")


def load_prereg(cls, required=True):
    p = prereg_path(cls)
    if not os.path.exists(p):
        if required:
            raise SystemExit(
                f"no prereg file {p} — write the spec BEFORE scoring "
                f"(see docs/kb/event-research-framework.md); "
                f"--no-prereg overrides for smoke tests only")
        return None, None
    sha = hashlib.sha256(open(p, "rb").read()).hexdigest()[:16]
    return yaml.safe_load(open(p)), sha


# ------------------------------------------------------------------ events
def class_events(cfg):
    """Store records for the class, mapped to {id, date, entities,
    record}. `date` = the configured anchor (ann|effective)."""
    store_cls = cfg.get("store_class") or cfg["_class"]
    anchor = cfg.get("anchor", "ann_date")
    recs = ESTORE.query(cls=store_cls)
    out = []
    for r in recs:
        d = r.get(anchor)
        if not d:
            continue                      # PIT: wrong-side date = skip
        out.append({"id": r.get("id"), "date": d, "record": r,
                    "entities": raw_entities(r, cfg)})
    out.sort(key=lambda e: e["date"])
    return out


def raw_entities(rec, cfg):
    """Ordered unique raw entity names for one store record."""
    res = cfg.get("resolver") or "baskets_field"
    meta = rec.get("meta") or {}
    names = []
    if res == "entity_field":
        names = [rec.get(cfg.get("entity_field") or "entity")]
    elif res == "entities_field":
        names = list(rec.get("entities") or [])
    elif res == "self_asset":
        names = [cfg.get("entity") or rec.get("entity")]
    else:  # baskets_field
        names = list(meta.get("baskets") or rec.get("entities") or [])
        # sector_tags expansion for fdi-style records
        for tg in (meta.get("sector_tags") or []):
            names.append(tg)
    out = []
    for n in names:
        if n and n not in out:
            out.append(n)
    return out


# ------------------------------------------------------------------ assets
class Asset:
    """Price-panel context: bench calendar + entity return panels,
    all positionally aligned on bench dates."""

    def __init__(self, kind, bench_ret, bench_dates, panels, extra=None):
        self.kind = kind
        self.bench_ret = bench_ret          # positional Series
        self.bench_dates = bench_dates      # np.datetime64 array
        self.panels = panels                # name -> positional Series
        self.extra = extra or {}

    def t0(self, date_str):
        """First bench index >= date_str, or None."""
        i = int(np.searchsorted(self.bench_dates,
                                np.datetime64(date_str), side="left"))
        return i if i < len(self.bench_dates) else None


def _positional(ret_series, n):
    """Return a plain length-n Series of float returns (NaN-padded)."""
    arr = np.asarray(ret_series.values
                     if hasattr(ret_series, "values") else ret_series,
                     dtype=float)
    if len(arr) < n:
        arr = np.concatenate([arr, np.full(n - len(arr), np.nan)])
    return pd.Series(arr[:n].astype(float))


def build_asset(cfg, needed_names):
    kind = cfg.get("asset")
    args = cfg.get("asset_args") or {}
    if kind in ("fdi_th", "fdi_us"):
        mkt = "th" if kind == "fdi_th" else "us"
        bench, panels = es.build_panels(mkt)
        bench = bench.reset_index(drop=True)
        tag2 = es.TAG2BASKET if mkt == "th" else es.US_TAG2ETF
        # only non-panel, non-tag names can be single tickers worth
        # augmenting (SET50, USDTHB, GLD...) — SMAP names and sector
        # tags resolve without a file lookup
        cand = [n_ for n_ in needed_names
                if n_ not in panels and n_ not in tag2
                and n_ not in es.SMAP[mkt]]
        panels = nes.augment_panels(mkt, bench, panels, cand)
        n = len(bench)
        panels = {k: _positional(v, n) for k, v in panels.items()}
        return Asset(kind, bench["ret"].reset_index(drop=True),
                     bench["date"].values, panels,
                     {"market": mkt, "smap": es.SMAP[mkt],
                      "tag2basket": tag2})
    if kind == "pit_th":
        bf = L.bench_frame("SET")
        cal = bf["date"].values
        n = len(bf)
        bench_ret = bf["ret"].reset_index(drop=True)
        panels = {}
        cache = {}

        def panel_for(t):
            t = str(t).upper()
            if t in panels:
                return t
            if t in ("SET", "SET50", "SET100", "SETHD", "MAI"):
                # index series as its own panel (bench-relative CAR ~0
                # for SET itself; kept for completeness)
                s = L.load_px(t, tr=False)
            else:
                s = L.load_px(t, tr=True)
            if s is None or len(s.dropna()) <= 100:
                return None
            sub = s.reindex(pd.DatetimeIndex(cal)).ffill()
            r = np.log(sub / sub.shift(1))
            panels[t] = _positional(r, n)
            return t

        # pre-build needed panels
        misses = []
        for name in needed_names:
            if panel_for(name) is None:
                misses.append(name)
        return Asset(kind, bench_ret, cal, panels,
                     {"misses": misses, "loader": "set_pit_stocks_tr"})
    if kind == "series":
        return _build_series_asset(cfg, args)
    raise ValueError(f"unknown asset kind {kind!r}")


def _build_series_asset(cfg, args):
    """Single-instrument asset (XAUUSD, USDTHB...). price_csv resolved
    under data_dir (default: gold-thb-usd-causality/data in $DATA_DIR
    or the worktree). Returns bench=identity: CAR degenerates to
    window log-return; excess vs unconditional handled in stats."""
    data_dir = args.get("data_dir") or "gold-thb-usd-causality/data"
    tier = os.environ.get("DATA_DIR")
    cands = []
    if tier:
        cands.append(os.path.join(tier, data_dir))
    cands.append(os.path.join(REPO, "experiments", *data_dir.split("/")))
    base = next((c for c in cands if os.path.isdir(c)), cands[-1])
    p = os.path.join(base, args["price_csv"])
    df = pd.read_csv(p, parse_dates=["date"]).sort_values("date") \
        .drop_duplicates("date")
    px = df.set_index("date")[args.get("price_col", "close")] \
        .astype(float)
    px = px[~px.index.duplicated()]
    ret = np.log(px / px.shift(1))
    dates = px.index.values
    entity = cfg.get("entity") or "ASSET"
    # series panel keyed by entity name; bench = zero series so any
    # market-model math degenerates to raw window sum
    n = len(ret)
    panel = _positional(ret, n)
    zero = pd.Series(np.zeros(n))
    return Asset("series", zero, dates, {entity: panel},
                 {"price_csv": p, "note": "no market model — window "
                  "log-return vs unconditional mean (h11 convention)"})


def resolve_panel_names(rec_entities, cfg, asset):
    """Raw entity names -> panel keys present in asset.panels.
    Resolution order: exact panel name -> tag map (TAG2BASKET /
    US_TAG2ETF) -> single ticker (already augmented for fdi)."""
    out, misses = [], []
    tag2 = (asset.extra or {}).get("tag2basket") or {}
    panels = asset.panels
    for name in rec_entities:
        if name in panels:
            key = name
        elif name in tag2:
            # expand tag -> basket list, keep those present
            expanded = False
            for b in tag2[name]:
                if b in panels and b not in out:
                    out.append(b)
                    expanded = True
            if expanded:
                continue
            misses.append(name)
            continue
        else:
            misses.append(name)
            continue
        if key not in out:
            out.append(key)
    return out, misses


# ------------------------------------------------------------------ CAR
def event_cars(asset, panel_key, t0i):
    """es.car computes the full engine WINDOWS dict; callers filter to
    the config subset."""
    return es.car(asset.panels[panel_key], asset.bench_ret, t0i)


def series_window_stats(asset, panel_key, dates_idx, windows):
    """Series asset: per-event window log-return (unconditional-mean
    subtraction happens at cell-stat level — h11 convention)."""
    ret = asset.panels[panel_key].values.astype(float)
    n = len(ret)
    cs = np.concatenate([[0.0], np.cumsum(np.nan_to_num(ret))])
    out = {}
    for w, (lo, hi) in windows.items():
        i0, i1 = dates_idx + lo, dates_idx + hi
        if i0 < 0 or i1 >= n:
            out[w] = np.nan
            continue
        out[w] = float(cs[i1 + 1] - cs[i0])
    return out


# ------------------------------------------------------------------ stats
def cell_stats(vals, dates):
    """vals/dates: aligned lists (may contain nan)."""
    raw = np.asarray(vals, dtype=float)
    mask = np.isfinite(raw)
    v = raw[mask]
    d = pd.to_datetime(pd.Series(list(dates))[mask]) \
        if len(dates) == len(raw) else pd.Series(dtype="datetime64[ns]")
    n = len(v)
    if n == 0:
        return {"n": 0}
    mean, t, _ = L.ols_t(v)
    e1, e2, _ = ASW.era_halves(d.values, v) if n >= 6 \
        else (np.array([]), np.array([]), None)
    return {"n": n, "mean": mean, "median": float(np.median(v)),
            "t": t,
            "e1_mean": float(np.mean(e1)) if len(e1) else None,
            "e2_mean": float(np.mean(e2)) if len(e2) else None,
            "e1_n": int(len(e1)), "e2_n": int(len(e2))}


def placebo_anchor_cars(asset, panel_key, anchors):
    """CAR at each candidate anchor index -> {window: array}."""
    out = {w: [] for w in WINDOWS}
    for i in anchors:
        cars = event_cars(asset, panel_key, int(i))
        if cars is None:
            continue
        for w in WINDOWS:
            out[w].append(cars.get(w, np.nan))
    return {w: np.asarray(v, dtype=float) for w, v in out.items()}


def placebo_series(asset, panel_key, anchors, windows):
    ret = asset.panels[panel_key].values.astype(float)
    n = len(ret)
    cs = np.concatenate([[0.0], np.cumsum(np.nan_to_num(ret))])
    out = {w: [] for w in windows}
    for i in anchors:
        for w, (lo, hi) in windows.items():
            i0, i1 = int(i) + lo, int(i) + hi
            out[w].append(cs[i1 + 1] - cs[i0]
                          if 0 <= i0 and i1 < n else np.nan)
    return {w: np.asarray(v, dtype=float) for w, v in out.items()}


def run_placebo(asset, panel_key, real_t0s, windows, spec):
    """Placebo pool for ONE panel covering ALL its scored windows at
    once (one anchor pass, not per cell).

    spec.kind:
      anchor_shift  era-matched random anchors, +-exclusion_td around
                    real events excluded (sparse classes)
      all_days      every valid trading day as candidate (dense
                    scheduled classes — monthly/quarterly events leave
                    no clean pool under exclusion; event-adjacent
                    contamination biases toward NULL = conservative,
                    same convention as research/event_calendar.py)

    Returns ({window: {"pool": ndarray, "n_cand": int}}, B, rng).
    """
    B = int(spec.get("B", 200))
    excl = int(spec.get("exclusion_td", 60))
    pad = int(spec.get("span_pad_td", 60))
    pool_cap = int(spec.get("pool_cap", 400))
    kind = spec.get("kind", "anchor_shift")
    seed = int(spec.get("seed", 7))
    n = len(asset.bench_dates)
    real = np.asarray(sorted(real_t0s), dtype=int)
    rng = np.random.default_rng(seed)

    def _empty():
        return ({w: {"pool": np.array([]), "n_cand": 0}
                 for w in windows}, B, rng)

    max_hi = max(hi for _, hi in windows.values())
    lo_valid = -EST_LO + 1
    hi_valid = n - max_hi - 1
    if kind == "all_days":
        cand = [i for i in range(lo_valid, hi_valid)
                if i + EST_LO >= 0 and i + max_hi < n]
    else:
        if len(real) == 0:
            return _empty()
        lo = max(lo_valid, int(real.min()) - pad)
        hi = min(hi_valid, int(real.max()) + pad)
        if lo >= hi:
            return _empty()
        excl_mask = np.zeros(n, dtype=bool)
        for t in real:
            excl_mask[max(0, t - excl):min(n, t + excl + 1)] = True
        cand = [i for i in range(lo, hi)
                if not excl_mask[i]
                and i + EST_LO >= 0 and i + max_hi < n]
    if not cand:
        return _empty()
    # viability filter: keep only anchors where the panel can actually
    # produce a CAR — mirrors es.car's est-window rule (>=MIN_EST
    # finite joint obs in [i+EST_LO, i+EST_HI]). Without this, sparse
    # panels (basket history starts late) yield tiny placebo pools.
    panel_ret = asset.panels.get(panel_key)
    if panel_ret is not None:
        pv_ = np.asarray(panel_ret.values, dtype=float)
        if asset.kind == "series":
            jf = np.isfinite(pv_).astype(int)
            # series: anchor day itself must have a return
            vi = np.asarray(cand)
            cand = [int(i) for i in vi[jf[np.clip(vi, 0, n - 1)] > 0]]
        else:
            bv_ = np.asarray(asset.bench_ret.values, dtype=float)
            jf = (np.isfinite(pv_) & np.isfinite(bv_)).astype(int)
            cs = np.concatenate([[0], np.cumsum(jf)])
            vi = np.asarray(cand)
            a, b = vi + EST_LO, vi + EST_HI + 1
            ok = (a >= 0) & (b <= n)
            cnt = np.where(ok, cs[np.clip(b, 0, n)]
                           - cs[np.clip(a, 0, n)], 0)
            cand = [int(i) for i in vi[ok & (cnt >= MIN_EST)]]
    if not cand:
        return _empty()
    if len(cand) > pool_cap:
        cand = np.sort(rng.choice(cand, size=pool_cap, replace=False))
    if asset.kind == "series":
        plac = placebo_series(asset, panel_key, cand, windows)
    else:
        plac = placebo_anchor_cars(asset, panel_key, cand)
    out = {}
    for w in windows:
        pv = plac.get(w, np.array([]))
        pv = pv[np.isfinite(pv)]
        out[w] = {"pool": pv, "n_cand": int(len(pv))}
    return out, B, rng


def cell_placebo_p(real_mean, n_real, plac_result, B, rng):
    """Resample n_real placebo draws per rep -> p-values vs real mean."""
    if plac_result is None or "pool" not in plac_result:
        return {"p_greater": None, "p_less": None, "p_two": None,
                "n_cand": (plac_result or {}).get("n_cand", 0)}
    pv = plac_result["pool"]
    if len(pv) < max(10, n_real) or real_mean is None \
            or not np.isfinite(real_mean):
        return {"p_greater": None, "p_less": None, "p_two": None,
                "n_cand": int(len(pv))}
    reps = np.array([pv[rng.integers(0, len(pv), n_real)].mean()
                     for _ in range(B)])
    p = pvals_for(real_mean, reps)
    p["plac_mean"] = float(np.mean(reps))
    p["n_cand"] = int(len(pv))
    return p


def pvals_for(real_mean, reps):
    reps = np.asarray(reps, dtype=float)
    reps = reps[np.isfinite(reps)]
    if len(reps) == 0 or real_mean is None or not np.isfinite(real_mean):
        return {"p_greater": None, "p_less": None, "p_two": None}
    return {"p_greater": float((1 + np.sum(reps >= real_mean))
                               / (len(reps) + 1)),
            "p_less": float((1 + np.sum(reps <= real_mean))
                            / (len(reps) + 1)),
            "p_two": float((1 + np.sum(np.abs(reps) >= abs(real_mean)))
                           / (len(reps) + 1))}


# ------------------------------------------------------------------ verdict
def cell_verdict(stats, p, cfg_v, expect=None):
    """One cell -> (verdict, reasons)."""
    reasons = []
    n = stats.get("n", 0)
    min_n = int(cfg_v.get("min_n", 15))
    alpha = float(cfg_v.get("alpha", 0.05))
    mon_p = float(cfg_v.get("monitor_p", 0.20))
    min_eff = float(cfg_v.get("min_effect", 0.005))
    side = cfg_v.get("side", "two")
    if n == 0:
        return "NULL", ["no-observations"]
    if n < min_n:
        pv = p.get("p_two") if side == "two" else \
            (p.get("p_greater") if side == "greater" else p.get("p_less"))
        if pv is not None and pv <= mon_p:
            return "MONITOR", [f"underpowered n={n}<{min_n} but "
                               f"p={pv:.3f}<=monitor_p"]
        return "NULL", [f"underpowered n={n}<{min_n}"]
    key = {"two": "p_two", "greater": "p_greater",
           "less": "p_less"}.get(side, "p_two")
    pv = p.get(key)
    if pv is None:
        return "MONITOR", ["placebo-unavailable"]
    mean = stats.get("mean")
    e1, e2 = stats.get("e1_mean"), stats.get("e2_mean")
    era_ok = None
    if e1 is not None and e2 is not None and mean is not None:
        s = np.sign(mean)
        era_ok = (np.sign(e1) == s and np.sign(e2) == s)
    survivor = pv <= alpha
    if survivor and era_ok is False:
        return "MONITOR", [f"survives placebo p={pv:.4f} but era-split "
                           f"unstable (e1={e1}, e2={e2})"]
    if survivor and era_ok is not False:
        # direction check for KILL
        if expect and mean is not None:
            exp_sign = 1 if expect == "bullish" else -1
            if np.sign(mean) == -exp_sign and era_ok:
                return "KILL", [f"reliable OPPOSITE effect "
                                f"mean={mean:+.4f} vs expect={expect}"]
        if abs(mean or 0) >= min_eff:
            return "PROMOTE", [f"p={pv:.4f} era-stable "
                               f"mean={mean:+.4f} >= {min_eff}"]
        return "MONITOR", [f"survives placebo p={pv:.4f} but "
                           f"|mean|={abs(mean or 0):.4f} < cost "
                           f"bar {min_eff}"]
    if pv <= mon_p:
        return "MONITOR", [f"nominal p={pv:.4f} <= monitor_p "
                           f"(under {alpha})"]
    # powered null — KILL only on explicit opposite-direction evidence
    if expect and era_ok and mean is not None:
        exp_sign = 1 if expect == "bullish" else -1
        if np.sign(mean) == -exp_sign:
            t = stats.get("t")
            if t is not None and abs(t) >= 2:
                return "KILL", [f"powered opposite-sign effect "
                                f"mean={mean:+.4f} t={t:.2f}"]
    return "NULL", [f"p={pv:.4f} > alpha, no survivor"]


VERDICT_RANK = {"NULL": 0, "KILL": 1, "MONITOR": 2, "PROMOTE": 3}


def aggregate_verdicts(cell_vs):
    """Class verdict = best cell by rank (PROMOTE > MONITOR > KILL >
    NULL). KILL surfaces only when no cell reaches MONITOR/PROMOTE —
    a single reliable opposite-sign cell doesn't sink a class that
    also has a live candidate elsewhere."""
    if not cell_vs:
        return "NULL", ["no cells"]
    best = max(cell_vs, key=lambda c: VERDICT_RANK[c[0]])
    return best


# ------------------------------------------------------------------ run
def asset_jobs(cfg):
    """Asset specs to score for one class. Primary `asset:` plus any
    `extra_assets:` rows — an event class can span universes (e.g. MOC
    trade prints hit Thai sector baskets AND USDTHB). Each job may
    override asset/asset_args/entity/resolver."""
    keys = ("asset", "asset_args", "entity", "resolver",
            "entity_field", "entities_field", "store_class",
            "anchor", "_class", "label")
    jobs = [{k: cfg.get(k) for k in keys if k in cfg}]
    jobs[0]["label"] = cfg.get("asset")
    for i, xa in enumerate(cfg.get("extra_assets") or []):
        j = {k: v for k, v in jobs[0].items()}
        j.update({k: v for k, v in xa.items() if k in keys})
        j["label"] = xa.get("label") or f"{xa.get('asset', '?')}#{i + 1}"
        jobs.append(j)
    return jobs


def _score_asset_job(cls, cfg, job, windows):
    """Score one asset job -> (rows, cell_events, diag). Placebo +
    verdicts happen in run_class so cells aggregate across assets."""
    events = class_events(job)
    label = job.get("label") or job.get("asset")
    if not events:
        return [], {}, {"asset": None, "cell_t0s": {},
                        "ent_misses": {}, "edge_miss": 0,
                        "panel_windows": {}, "n_events": 0,
                        "label": label}

    # collect raw entity names to know which panels to build
    needed = []
    for e in events:
        for n in e["entities"]:
            if n not in needed:
                needed.append(n)
    if job.get("resolver") == "self_asset" and job.get("entity"):
        needed = [job["entity"]]

    asset = build_asset(job, needed)

    rows = []
    cell_events = {}   # (label, panel, window) -> obs
    cell_t0s = {}      # (label, panel) -> real t0 idx list
    ent_misses = {}
    edge_miss = 0
    for e in events:
        t0i = asset.t0(e["date"])
        if t0i is None:
            edge_miss += 1
            continue
        panels, misses = resolve_panel_names(e["entities"], job, asset)
        for m in misses:
            ent_misses[m] = ent_misses.get(m, 0) + 1
        for pk in panels:
            cell_t0s.setdefault((label, pk), []).append(t0i)
            if asset.kind == "series":
                cars = series_window_stats(asset, pk, t0i, windows)
            else:
                cars = event_cars(asset, pk, t0i)
                if cars is None:
                    continue
            for w, v in cars.items():
                if w not in windows:
                    continue
                rows.append({"asset": label, "event_id": e["id"],
                             "date": e["date"], "entity": pk,
                             "window": w, "car": v,
                             "subtype": e["record"].get("subtype"),
                             "direction": e["record"].get("direction"),
                             "title": e["record"].get("title")})
                cell_events.setdefault((label, pk, w), []).append(
                    (v, e["date"], t0i))

    # window set per panel for the placebo pass (run in run_class)
    panel_windows = {}
    for (lab, pk, w) in cell_events:
        panel_windows.setdefault((lab, pk), {})[w] = windows[w]
    return rows, cell_events, {"asset": asset, "cell_t0s": cell_t0s,
                               "ent_misses": ent_misses,
                               "edge_miss": edge_miss,
                               "panel_windows": panel_windows,
                               "n_events": len(events),
                               "label": label}


def run_class(cls, cfg_all, args):
    cfg = dict(cfg_all[cls])
    cfg["_class"] = cls
    prereg, sha = load_prereg(cls, required=not args.no_prereg)
    windows = {w: WINDOWS[w] for w in
               (cfg.get("windows") or list(WINDOWS)) if w in WINDOWS}
    unknown_w = [w for w in (cfg.get("windows") or []) if w not in WINDOWS]
    if unknown_w:
        print(f"[{cls}] WARN unknown windows ignored: {unknown_w}")
    cfg_v = cfg.get("verdict") or {}
    plac_spec = cfg.get("placebo") or {"kind": "none"}

    all_rows, all_cells, diags = [], [], []
    n_store_events = 0
    for job in asset_jobs(cfg):
        rows, cell_events, diag = _score_asset_job(
            cls, cfg, job, windows)
        asset = diag["asset"]
        label = diag["label"]
        cell_t0s = diag["cell_t0s"]

        # placebo once per PANEL (all its windows share the anchor pass)
        panel_windows = diag["panel_windows"]
        placebo_cache = {}
        if plac_spec.get("kind") in ("anchor_shift", "all_days"):
            for (lab, pk), ws in panel_windows.items():
                if len(cell_t0s.get((lab, pk), [])) >= 3:
                    pr, B, rng = run_placebo(asset, pk, cell_t0s[(lab, pk)],
                                             ws, plac_spec)
                    placebo_cache[(lab, pk)] = (pr, B, rng)

        for (lab, pk, w), obs in sorted(cell_events.items()):
            vals = [o[0] for o in obs]
            dates = [o[1] for o in obs]
            st = cell_stats(vals, dates)
            p = {"p_greater": None, "p_less": None, "p_two": None}
            if (lab, pk) in placebo_cache:
                pr, B, rng = placebo_cache[(lab, pk)]
                p = cell_placebo_p(st.get("mean"), st.get("n", 0),
                                   pr.get(w), B, rng)
            vv, reasons = cell_verdict(st, p, cfg_v,
                                       expect=cfg_v.get("expect"))
            all_cells.append({"asset": lab, "entity": pk, "window": w,
                              **st, "p_placebo": p, "verdict": vv,
                              "reasons": reasons})

        all_rows.extend(rows)
        n_store_events = max(n_store_events, diag["n_events"])
        diags.append(diag)

    res = pd.DataFrame(all_rows)
    os.makedirs(OUT, exist_ok=True)
    csv_path = os.path.join(OUT, f"event_pipeline_{cls}.csv")
    res.to_csv(csv_path, index=False)

    cell_vs = [(c["verdict"], c["reasons"]) for c in all_cells]
    cls_verdict, cls_reasons = aggregate_verdicts(cell_vs)

    ent_misses = {}
    edge_miss = 0
    for d in diags:
        for k, v in d["ent_misses"].items():
            ent_misses[k] = ent_misses.get(k, 0) + v
        edge_miss += d["edge_miss"]

    summary = {
        "class": cls, "asset": cfg.get("asset"),
        "assets": [d["label"] for d in diags],
        "anchor": cfg.get("anchor"),
        "n_store_events": n_store_events,
        "n_scored_events": n_store_events - edge_miss,
        "edge_misses": edge_miss,
        "entity_misses": ent_misses,
        "prereg": {"file": prereg_path(cls), "sha256": sha,
                   "registered_at": (prereg or {}).get("registered_at")},
        "n_obs": int(len(res)),
        "cells": all_cells,
        "verdict": cls_verdict, "verdict_reasons": cls_reasons,
        "generated_at": pd.Timestamp.now().isoformat(timespec="seconds"),
    }
    json_path = os.path.join(OUT, f"event_pipeline_{cls}.json")
    json.dump(summary, open(json_path, "w"), indent=1, default=str)

    # console table
    print(f"[{cls}] asset={cfg.get('asset')} anchor={cfg.get('anchor')} "
          f"events={n_store_events} obs={len(res)} "
          f"edge_miss={edge_miss} ent_miss={len(ent_misses)}")
    if ent_misses:
        top = sorted(ent_misses.items(), key=lambda x: -x[1])[:5]
        print(f"  unresolved entities: {top}")
    focus = cfg.get("primary") or {}
    for c in all_cells:
        if focus and (focus.get("entity") and c["entity"] != focus["entity"]
                      or focus.get("window") and c["window"] != focus["window"]):
            continue
        p = c["p_placebo"]
        pstr = f"p2={p.get('p_two')}" if p.get("p_two") is not None else "p=-"
        print(f"  {c['asset']:>10s} {c['entity']:12s} {c['window']:7s} "
              f"n={c.get('n',0):3d} "
              f"mean={c.get('mean',0)*100 if c.get('mean') is not None else 0:+.2f}% "
              f"t={c.get('t')} {pstr} -> {c['verdict']} "
              f"({'; '.join(c['reasons'][:1])})")
    print(f"  VERDICT: {cls_verdict}  ({'; '.join(cls_reasons[:2])})")
    print(f"  out: {csv_path}\n       {json_path}")
    return summary


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--class", dest="cls", required=True)
    ap.add_argument("--config", default=CLASSES_YML)
    ap.add_argument("--no-prereg", action="store_true")
    ap.add_argument("--quick", action="store_true",
                    help="shrink placebo B/pool for smoke tests")
    args = ap.parse_args()
    cfg_all = load_classes(args.config)
    if args.cls not in cfg_all:
        raise SystemExit(f"class {args.cls!r} not in {args.config} — "
                         f"add a config row (runbook: docs/kb/"
                         f"event-research-framework.md)")
    if args.quick:
        for c in cfg_all.values():
            pl = c.get("placebo") or {}
            pl["B"] = min(int(pl.get("B", 200)), 50)
            pl["pool_cap"] = min(int(pl.get("pool_cap", 400)), 120)
    run_class(args.cls, cfg_all, args)


if __name__ == "__main__":
    main()
