#!/usr/bin/env python3
"""MAI determinism-feature -> PIT small-cap basket sim (card
signal-geom-mai-det-basket; follow-up to signal-geom-determinism-screen
/ determinism-screen-2026-12-15.md).

Question: do the MAI index-level signal-geometry features that survived
the determinism screen (RQA det, visibility-graph vg_h/vg_deg, weak pe)
still work when "trade MAI" becomes "hold the PIT small-cap basket"
with realistic per-name costs?

Features: EXACTLY the determinism_screen.py construction — same
window_features() call (ordpy pe dx=3, pyunicorn RQA det/lam/lbar,
VisibilityGraph vg_h/vg_g/vg_deg), windows W in {126,252}, step 5
trading days, on MAI index daily log returns. Adds pe4 (ordpy dx=4)
as the order-4 resolution variant the screen flagged.

Signals: trailing percentile of each feature (rolling window of eval
observations, default 150 ~ 3y, min 60) mapped to basket exposure:
  t3  tercile  -> {flat 0, half 0.5, long 1.0}
  q5  quintile -> {flat, half, long} (bottom/top quintile flat/long)
  fb  flat-when-bottom-tercile -> {0, 1.0}
each in long-high (primary; det ret63 IC was POSITIVE) and sign-flipped
long-low direction, plus a rank-average det+vg_h combined score.
Rebalance horizons H in {5,21,63} trading days = minimum spacing
between exposure decisions (H=5 is the feature cadence ~ weekly;
the screen only samples every 5d so "daily" is not meaningful).

Basket/costs/benchmarks: identical to mai_ordinal_basket.py
(OPS-2562/OPS-2622) — PIT SET100-SET50 EW, BoP month-end membership,
liveness<=45d, turnover>=25M THB/day med252, TR prices, cost-model-v2
panel at 1x/2x (plus gross). simulate() generalized to fractional
exposure E in [0,1]: trades at close of day d set the portfolio for
d+1; month-end rolls charge cohort turnover while invested.

Benchmarks @ same costs: always_long, dual_mom (canonical
set_paper_trade MAI signal -> basket), ord100_flat20 (OPS-2622 best).
Index-level gross MAI reference per variant (mirage check).
IS/OOS: last 30% of sim days held out.

Run (on tony-dell):
  ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python \
    experiments/trading-strategy-eval/mai_det_basket.py \
    --lab ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality \
    --cost-panel ~/CascadeProjects/chaba/data/cost-model-v2 \
    --out docs/reports/edge-exhaust/mai-det-basket-2026-12-19.json
"""
import argparse
import contextlib
import io
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import determinism_screen as ds          # noqa: E402  feature math
import mai_ordinal_basket as mob        # noqa: E402  basket machinery

START = mob.START                        # 2016-01-01 (OPS-2562 window)
WINDOWS = (126, 252)
STEP = 5
HORIZONS = (5, 21, 63)                   # trading-day decision spacing
MAPS = ("t3", "q5", "fb")
DIRS = ("hi", "lo")
COST_SCALES = (0.0, 1.0, 2.0)
FEATS = ("det", "vg_h", "vg_deg", "pe", "pe4", "lam", "lbar")
PCT_WIN = 150        # trailing eval-observation percentile window (~3y)
PCT_MIN = 60         # min history before a percentile is defined
OOS_FRAC = 0.30


# ------------------------------------------------------------ features
def build_eval_panel(px: pd.Series, W: int, step: int) -> pd.DataFrame:
    """determinism_screen.build_panel restricted to feature columns +
    pe4. Identical window_features() call -> identical construction."""
    px = px.astype(float).replace(0, np.nan).dropna().sort_index()
    logp = np.log(px)
    rets = logp.diff()
    n = len(px)
    rows = []
    devnull = io.StringIO()
    with contextlib.redirect_stdout(devnull):   # pyunicorn progress
        for i in range(W, n, step):
            w_ret = rets.iloc[i - W + 1: i + 1].to_numpy(dtype=float)
            w_px = logp.iloc[i - W + 1: i + 1].to_numpy(dtype=float)
            if not (np.isfinite(w_ret).all()
                    and np.isfinite(w_px).all()):
                continue
            row = {"date": px.index[i]}
            row.update(ds.window_features(w_ret, w_px))
            try:
                import ordpy
                row["pe4"] = float(ordpy.permutation_entropy(
                    w_ret, dx=4, dy=1, taux=1, tauy=1, base="e",
                    normalized=True))
            except Exception:
                row["pe4"] = np.nan
            rows.append(row)
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["date"] = pd.to_datetime(df["date"])
    return df.set_index("date").sort_index()


def trailing_pct(s: pd.Series, win: int = PCT_WIN,
                 minp: int = PCT_MIN) -> pd.Series:
    """Mid-rank trailing percentile of s within its own last `win`
    observations (strictly past values only — no lookahead)."""
    x = s.astype(float).to_numpy()
    out = np.full(len(x), np.nan)
    for t in range(len(x)):
        if not np.isfinite(x[t]):
            continue
        hist = x[max(0, t - win):t]
        hist = hist[np.isfinite(hist)]
        if len(hist) < minp:
            continue
        out[t] = (np.count_nonzero(hist < x[t])
                  + 0.5 * np.count_nonzero(hist == x[t])) / len(hist)
    return pd.Series(out, index=s.index)


def map_exposure(q: float, kind: str):
    """Percentile q in [0,1] -> exposure in {0, 0.5, 1}."""
    if not np.isfinite(q):
        return np.nan
    if kind == "t3":
        return 0.0 if q < 1 / 3 else (0.5 if q < 2 / 3 else 1.0)
    if kind == "q5":
        return 0.0 if q < 0.2 else (0.5 if q < 0.8 else 1.0)
    if kind == "fb":
        return 0.0 if q < 1 / 3 else 1.0
    raise ValueError(kind)


def exposure_series(pct: pd.Series, cal: pd.DatetimeIndex, H: int,
                    kind: str) -> np.ndarray:
    """E[d] on the basket calendar. Decisions happen at eval dates
    spaced >= H trading days apart (cal-day distance); a decision at
    eval t maps the CURRENT percentile and earns from the next cal
    day. Between decisions the last exposure is held."""
    eval_dates = pct.index.values
    pct_v = pct.to_numpy(dtype=float)
    cal_v = cal.values
    # cal position (count of cal days <= t) for spacing decisions
    pos = np.searchsorted(cal_v, eval_dates, side="right")
    keep = np.zeros(len(eval_dates), bool)
    last = -10 ** 9
    dec_dates, dec_exp = [], []
    for k in range(len(eval_dates)):
        if not np.isfinite(pct_v[k]):
            continue
        if pos[k] - last >= H:
            keep[k] = True
            last = pos[k]
            dec_dates.append(eval_dates[k])
            dec_exp.append(map_exposure(pct_v[k], kind))
    if not dec_dates:
        return np.zeros(len(cal))
    dec_dates = np.array(dec_dates)
    dec_exp = np.array(dec_exp, dtype=float)
    j = np.searchsorted(dec_dates, cal_v, side="left") - 1
    E = np.where(j >= 0, dec_exp[np.clip(j, 0, None)], 0.0)
    E[j < 0] = 0.0
    return E


# ------------------------------------------------------------------ sim
def simulate(E, basket_ret, cal, elig, month_ends, costs: mob.CostLookup,
             scale: float, start_ts):
    """Daily equity sim for fractional exposure E in [0,1].

    Day di earns E[di]*basket_ret[di]. At close of day di the portfolio
    is re-set to E[di+1] * EW(cohort(di+1)) ONLY when the exposure
    changed or a month-end roll is due while invested — weights drift
    between trades (same convention as mai_ordinal_basket.simulate,
    generalized to fractional E and unified flip+roll into one trade).
    """
    me_list = list(month_ends)
    me_vals = np.array([np.datetime64(m) for m in me_list])
    me_index = np.searchsorted(me_vals, cal.values, side="left") - 1
    me_flag = np.isin(cal.values, me_vals)
    names_by_mi = [elig.get(m, []) for m in me_list]

    E = np.asarray(
        E.reindex(cal).fillna(0.0) if isinstance(E, pd.Series)
        else np.asarray(E, dtype=float), dtype=float)
    br = basket_ret.reindex(cal).fillna(0.0).to_numpy(dtype=float)

    eq = 1.0
    held_w = None            # pd.Series portfolio weights (sum=E)
    held_exp = 0.0
    total_to = 0.0
    cost_paid = 0.0
    eqs, tos, cds = [], [], []
    n = len(cal)
    for di in np.where(cal >= start_ts)[0]:
        eq *= 1.0 + float(E[di]) * float(br[di])
        if di + 1 < n:
            E_t = float(E[di + 1])
            mi_t = int(me_index[di + 1])
            names_t = (names_by_mi[mi_t]
                       if 0 <= mi_t < len(me_list) else [])
            can_invest = E_t > 0 and len(names_t) > 0
            if not can_invest:
                need = held_w is not None
            elif held_w is None:
                need = True
            else:
                need = (abs(E_t - held_exp) > 1e-12) \
                    or bool(me_flag[di])
            if need:
                tgt = (pd.Series(E_t / len(names_t), index=names_t)
                       if can_invest else None)
                if tgt is None:
                    dw = -held_w
                elif held_w is None:
                    dw = tgt
                else:
                    idx = held_w.index.union(tgt.index)
                    dw = (tgt.reindex(idx).fillna(0.0)
                          - held_w.reindex(idx).fillna(0.0))
                    dw = dw[dw.abs() > 1e-15]
                if len(dw):
                    c = costs.turnover_frac(cal[di], dw) * scale
                    eq *= 1.0 - c
                    cost_paid += c
                    total_to += float(dw.abs().sum())
                held_w = tgt
                held_exp = E_t if tgt is not None else 0.0
        eqs.append(eq)
        tos.append(total_to)
        cds.append(cost_paid)
    out = pd.DataFrame(
        {"date": [str(x.date()) for x in cal[cal >= start_ts][:len(eqs)]],
         "eq": eqs, "to_cum": tos, "cost_cum": cds},
        index=cal[cal >= start_ts][:len(eqs)])
    return out


def segment_metrics(led, oos_frac=OOS_FRAC):
    """Full / IS (first 70%) / OOS (last 30%) metrics from a ledger."""
    eq = led["eq"].astype(float)
    n = len(eq)
    split = int(n * (1 - oos_frac))
    res = {}
    for tag, seg in (("full", eq),
                     ("is", eq.iloc[:split + 1]),
                     ("oos", eq.iloc[split:])):
        if len(seg) < 30:
            continue
        seg = seg / seg.iloc[0]
        to = led["to_cum"].astype(float)
        cd = led["cost_cum"].astype(float)
        # OOS returns cover ledger positions split+1..n-1, i.e. trades
        # at closes split..n-2 -> turnover delta vs position split-1.
        b = max(split - 1, 0)
        if tag == "is":
            t_seg = float(to.iloc[b])
            c_seg = float(cd.iloc[b])
        elif tag == "oos":
            t_seg = float(to.iloc[-1] - to.iloc[b])
            c_seg = float(cd.iloc[-1] - cd.iloc[b])
        else:
            t_seg = float(to.iloc[-1])
            c_seg = float(cd.iloc[-1])
        m = mob.metrics(seg, pd.Series([t_seg]), pd.Series([c_seg]),
                        seg.index)
        res[tag] = m
    return res


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lab", default=str(
        Path.home() / "CascadeProjects/chaba/experiments"
        / "gold-thb-usd-causality"))
    ap.add_argument("--cost-panel", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--start", default=START)
    ap.add_argument("--bench", default="set50.csv")
    ap.add_argument("--windows", nargs="+", type=int, default=list(WINDOWS))
    ap.add_argument("--step", type=int, default=STEP)
    ap.add_argument("--horizons", nargs="+", type=int, default=list(HORIZONS))
    ap.add_argument("--pct-window", type=int, default=PCT_WIN)
    ap.add_argument("--pct-min", type=int, default=PCT_MIN)
    ap.add_argument("--screen-panel", default=str(
        HERE.parent.parent / "docs" / "reports" / "edge-exhaust"
        / "determinism-screen-2026-12-15-panel.csv.gz"),
        help="prior screen panel CSV for a construction check")
    ap.add_argument("--cache", default=None,
                    help="optional dir to cache feature panels "
                         "(mai-det-features-W<w>.csv.gz)")
    a = ap.parse_args()

    lab = Path(a.lab)
    data = lab / "data"
    sys.path.insert(0, str(lab / "live"))
    import set_paper_trade as spt  # noqa: E402
    # set_constituents is imported inside mob.build_elig

    start_ts = pd.Timestamp(a.start)

    # ---- MAI index: feature panels + benchmarks' raw ingredients ----
    mai = pd.read_csv(data / "mai.csv", parse_dates=["date"])
    mai = mai.set_index("date")["close"].astype(float).sort_index()
    logc = np.log(mai.values)
    r = pd.Series(np.diff(logc), index=mai.index[1:])

    panels = {}
    for W in a.windows:
        cache_f = None
        if a.cache:
            cdir = Path(a.cache)
            cdir.mkdir(parents=True, exist_ok=True)
            cache_f = cdir / f"mai-det-features-W{W}.csv.gz"
        if cache_f is not None and cache_f.exists():
            panel = pd.read_csv(cache_f, parse_dates=["date"]) \
                .set_index("date").sort_index()
        else:
            panel = build_eval_panel(mai, W, a.step)
            if cache_f is not None:
                panel.to_csv(cache_f, compression="gzip")
        panels[W] = panel
        print(f"W={W}: {len(panel)} eval rows "
              f"({panel.index[0].date()} -> {panel.index[-1].date()})",
              file=sys.stderr)

    # construction check vs the published screen panel
    verify = {}
    sp = Path(a.screen_panel)
    if sp.exists():
        ref = pd.read_csv(sp, parse_dates=["date"])
        ref = ref[ref["asset"] == "mai"]
        for W, panel in panels.items():
            m = ref[ref["window"] == W].merge(
                panel.reset_index(), on="date", suffixes=("_ref", ""))
            cell = {"n_join": int(len(m))}
            for f in ("pe", "det", "lam", "lbar", "vg_h", "vg_deg"):
                if f in m.columns and f"{f}_ref" in m.columns:
                    d = (m[f] - m[f"{f}_ref"]).abs()
                    cell[f"max_abs_diff_{f}"] = float(
                        np.nanmax(d)) if len(d) else None
            verify[str(W)] = cell

    # ---- percentile signals ----
    # pct_signals[(feat_or_comb, W, dir)] = pct Series on eval dates
    pct_signals = {}
    feat_stats = {}
    for W, panel in panels.items():
        for f in FEATS:
            if f not in panel.columns:
                continue
            p = trailing_pct(panel[f], a.pct_window, a.pct_min)
            pct_signals[(f, W, "hi")] = p
            pct_signals[(f, W, "lo")] = 1.0 - p
            fv = panel[f].astype(float)
            feat_stats[f"{f}_W{W}"] = dict(
                n_eval=int(fv.notna().sum()),
                min=float(fv.min()), max=float(fv.max()),
                std=round(float(fv.std()), 5),
                pct_defined=int(p.notna().sum()))
        # rank-average combined det+vg_h score
        if {"det", "vg_h"} <= set(panel.columns):
            pc = (trailing_pct(panel["det"], a.pct_window, a.pct_min)
                  + trailing_pct(panel["vg_h"], a.pct_window,
                                 a.pct_min)) / 2.0
            pct_signals[("comb", W, "hi")] = pc
            pct_signals[("comb", W, "lo")] = 1.0 - pc
            # det~vg_h collinearity on the percentile scale
            pd_ = trailing_pct(panel["det"], a.pct_window, a.pct_min)
            pv_ = trailing_pct(panel["vg_h"], a.pct_window, a.pct_min)
            dd = pd.concat([pd_.rename("a"), pv_.rename("b")],
                           axis=1).dropna()
            feat_stats[f"comb_W{W}"] = dict(
                rho_det_vgh_pct=round(
                    float(dd["a"].corr(dd["b"], method="spearman")), 3)
                if len(dd) > 30 else None)

    # ---- basket machinery (identical to mai_ordinal_basket) ----
    P, bench, L, last_raw = mob.load_tr_panel(data, a.bench)
    P_full = P
    warm = pd.DateOffset(years=1)
    P = P[P.index >= start_ts - warm]
    if L is not None:
        L = L[L.index >= start_ts - warm]
    cal = P.index
    month_ends = P.loc[P.index >= start_ts] \
        .resample("ME").last().index
    elig = mob.build_elig(P, L, last_raw, month_ends)
    sizes = [len(v) for v in elig.values()]
    basket_ret = mob.basket_returns(P_full, elig, month_ends)
    basket_ret = basket_ret.reindex(cal).fillna(0.0)

    # ---- benchmark exposures ----
    let = mob.letters_for(r, 3)
    trig_100, _, _ = mob.trigger_masks(let)
    act100 = mob.exposure_from_triggers(
        cal, r.index[trig_100], 20)
    E_bench = {
        "always_long": pd.Series(1.0, index=cal),
        "ord100_flat20": mob.clip_start(1.0 - act100, start_ts),
    }
    mai_df = spt.load()
    led, trades, eq_idx = spt.run(mai_df, a.start)
    pos = led.set_index(pd.to_datetime(led["date"]))["pos"]
    sig = pos.reindex(cal).ffill().fillna("FLAT")
    E_bench["dual_mom"] = mob.clip_start(
        sig.shift(1).eq("LONG").astype(float), start_ts)

    # ---- cost lookup ----
    cpdir = Path(a.cost_panel) if a.cost_panel else \
        Path(a.lab).parent.parent / "data" / "cost-model-v2"
    panel_c = None
    if (cpdir / "cost_panel.pkl").exists():
        panel_c = pd.read_pickle(cpdir / "cost_panel.pkl")
    costs = mob.CostLookup(panel_c, cal)

    scales = list(COST_SCALES)
    results = {}
    idx_ref = {}
    mai_ret = mai.pct_change().reindex(cal).fillna(0.0)
    sim_days = cal[cal >= start_ts]

    def run_variant(name, E):
        E = pd.Series(np.asarray(E, dtype=float), index=cal) \
            if not isinstance(E, pd.Series) else E
        E = E.reindex(cal).fillna(0.0)
        seg = E[sim_days]
        rr = mai_ret[sim_days]
        eq_i = (1 + seg * rr).cumprod()
        yrs = (seg.index[-1] - seg.index[0]).days / 365.25
        dr = eq_i.pct_change().dropna()
        idx_ref[name] = dict(
            total_ret_pct=round((float(eq_i.iloc[-1]) - 1) * 100, 2),
            sharpe=round(float(dr.mean() / dr.std() * np.sqrt(252)), 2)
            if dr.std() else None,
            maxdd_pct=round(float(
                (eq_i / eq_i.cummax() - 1).min()) * 100, 2))
        cell = {}
        for s in scales:
            led = simulate(E.values, basket_ret, cal, elig, month_ends,
                           costs, s, start_ts)
            m = segment_metrics(led)
            m["full"]["exposure_pct"] = round(
                float(E[sim_days].mean()) * 100, 1)
            cell[f"cost{s:g}"] = m
        results[name] = cell

    # benchmarks first
    for name, e in E_bench.items():
        run_variant(f"bench_{name}", e)

    # signal variants — pct_signals keys already carry the direction
    # ('hi' = long-when-high primary, 'lo' = sign-flipped)
    n_var = 0
    for (feat, W, d), pct in sorted(pct_signals.items(),
                                    key=lambda kv: str(kv[0])):
        for kind in MAPS:
            for H in a.horizons:
                E = exposure_series(pct, cal, H, kind)
                name = f"{feat}_W{W}_{kind}_{d}_h{H}"
                run_variant(name, E)
                n_var += 1

    # ---- verdicts ----
    bench1 = results["bench_always_long"]["cost1"]
    bench1g = results["bench_always_long"]["cost0"]
    bench_ord = results["bench_ord100_flat20"]["cost1"]

    def verdict(cell, iname):
        g = cell["cost0"]["full"]
        c1 = cell["cost1"]["full"]
        c2 = cell["cost2"]["full"]
        ix = idx_ref.get(iname, {})
        idx_edge = (ix.get("total_ret_pct") is not None
                    and ix.get("total_ret_pct", -1e9)
                    > idx_ref["bench_always_long"]["total_ret_pct"])
        basket_gross_edge = (
            g["sharpe"] is not None
            and bench1g["full"]["sharpe"] is not None
            and g["sharpe"] > bench1g["full"]["sharpe"])
        net_edge = (
            c1["sharpe"] is not None
            and bench1["full"]["sharpe"] is not None
            and c1["sharpe"] > bench1["full"]["sharpe"]
            and c1["total_ret_pct"] > bench1["full"]["total_ret_pct"])
        if basket_gross_edge and not net_edge:
            v = "cost-dead"
        elif net_edge:
            v = "survives-basket"
        elif idx_edge and not basket_gross_edge:
            v = "index-only-mirage"
        else:
            v = "no-edge"
        return dict(verdict=v, gross_ret=g["total_ret_pct"],
                    gross_sr=g["sharpe"], net_ret=c1["total_ret_pct"],
                    net_sr=c1["sharpe"], net2x_ret=c2["total_ret_pct"],
                    net2x_sr=c2["sharpe"],
                    oos_net_ret=cell["cost1"]["oos"]["total_ret_pct"],
                    oos_net_sr=cell["cost1"]["oos"]["sharpe"],
                    idx_ret=ix.get("total_ret_pct"),
                    idx_sr=ix.get("sharpe"))

    verdicts = {}
    for name, cell in results.items():
        if name.startswith("bench_"):
            continue
        verdicts[name] = verdict(cell, name)

    out = dict(
        card="signal-geom-mai-det-basket",
        generated=str(pd.Timestamp.now()),
        window=[str(sim_days[0].date()), str(sim_days[-1].date())],
        params=dict(
            windows=a.windows, step=a.step, horizons=a.horizons,
            maps=MAPS, dirs=DIRS, feats=list(FEATS),
            pct_window=a.pct_window, pct_min=a.pct_min,
            oos_frac=OOS_FRAC, cost_scales=scales,
            start=a.start),
        method={
            "features": "determinism_screen.window_features verbatim "
                        "+ ordpy pe dx=4 (pe4); W in {126,252}, step 5d, "
                        "MAI daily log returns/close",
            "signal": "trailing percentile (rolling eval-observation "
                      "window) -> exposure map; decisions spaced >=H "
                      "trading days; sign-flipped variants run",
            "basket": "PIT SET100-SET50 EW, BoP month-end members_on, "
                      "live<=45d, to>=25M THB/d med252, TR prices, "
                      "month-end days earn 0 (OPS-2562/2622)",
            "cost": "cost-model-v2 per-name bps/side panel"
                    if panel_c is not None else
                    f"flat {mob.FLAT_BPS}bps/side fallback",
            "cost_panel": str(cpdir) if panel_c is not None else None,
        },
        construction_check=verify,
        feature_stats=feat_stats,
        universe=dict(
            n_elig_min=int(min(sizes)) if sizes else None,
            n_elig_med=int(np.median(sizes)) if sizes else None,
            n_elig_max=int(max(sizes)) if sizes else None,
            n_months=len(month_ends)),
        benchmarks={k: v for k, v in results.items()
                    if k.startswith("bench_")},
        ord100_ref=dict(net1x=bench_ord["full"]["total_ret_pct"],
                        sr1x=bench_ord["full"]["sharpe"],
                        dd1x=bench_ord["full"]["maxdd_pct"]),
        n_variants=n_var,
        variants=results,
        index_reference=idx_ref,
        verdicts=verdicts,
    )
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, indent=1, default=str))

    # console summary: benchmarks + verdict counts + top variants
    for k in sorted(results):
        if not k.startswith("bench_"):
            continue
        m = results[k]["cost1"]["full"]
        print(f"{k:32s} ret={m['total_ret_pct']:>8} cagr={m['cagr_pct']:>7} "
              f"sr={m['sharpe']} dd={m['maxdd_pct']} "
              f"to/yr={m['turnover_ann']} expo={m['exposure_pct']}%")
    from collections import Counter
    vc = Counter(v["verdict"] for v in verdicts.values())
    print("verdicts:", dict(vc), f"({n_var} variants)")
    surv = sorted(((v["net_sr"], k) for k, v in verdicts.items()
                   if v["verdict"] == "survives-basket"), reverse=True)
    for sr, k in surv[:15]:
        v = verdicts[k]
        print(f"  SURV {k:36s} net_ret={v['net_ret']} sr={v['net_sr']} "
              f"oos={v['oos_net_ret']}")
    print("wrote", a.out)


if __name__ == "__main__":
    main()
