#!/usr/bin/env python3
"""regime_overlay_eval.py — card signal-geom-regime-overlay (OPS-1716),
program edge-exhaust-signal-geometry.

Integration pass: every surviving signal-geometry feature candidate
(spectral band energy, det/vg vol legs, ordinal rv20 vocabulary,
transfer-entropy global->Thai channel, mtf_score benchmark) evaluated
as a CONDITIONING OVERLAY on the program's existing books:

  sector-mom12   fine-sector mom12 top-tercile EW, monthly, PIT BoP
                 panel (set_sector_pit_audit.group_panel lag=1 — the
                 survivorship-honest book, +362.7%/SR0.56 per
                 sector-mom12-pit); EoP lag=0 run as robustness.
                 regime6m gate slot — replace or AND-augment.
  mai-dual-mom   canonical live dual-mom (mom6m>0 & thb6m<0, exit
                 px<sma200, 0.15%/side) — daily ledger scaling.
  gold           live/paper_trade.py strategy (xau_thb_bg, cost_rt
                 0.0012) — ext_flat re-sim for gates, return scaling
                 for sizing.
  vi-paper       quarterly PIT book — post-hoc gate on the committed
                 costv2 JSON quarters (harness admits no surgery;
                 18 obs -> descriptive only).

Overlay types per feature x book:
  gate     flat/excluded when the feature sits in its IS-worst
           tercile (tercile edges + worst-tercile pick fitted on the
           book's IS exposed-period underlying returns only).
  volsize  w = clip(median_rv21_IS / rv_hat_tercile, 0.25, 1.5),
           rv_hat = IS mean forward-21d realized vol of the asset per
           feature tercile; w scales exposure, overlay cost =
           per-side rate x |dw| x invested.
  te_tilt  w = 1 + clip(b_IS*z/rw_IS, -0.25, +0.25) — lagged global
           return tilted by its IS slope on next-day asset returns
           (causality_screen convention: src ret t-1 -> tgt ret t).

IS/OOS: first 60% of each book's decision timeline fits ALL overlay
parameters; last 40% is untouched evaluation. Metrics per cell:
total return, CAGR, Sharpe, maxDD, turnover/cost drag, IS/OOS split,
Newey-West t on the overlay-minus-base return diff, IS/OOS sign
consistency. Verdicts: improves / neutral / hurts + recommended slot
(regime gate vs sizing overlay vs reject).

Usage (on tony-dell):
  <lab-venv>/bin/python experiments/trading-strategy-eval/\
      regime_overlay_eval.py \
      --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
      --features docs/reports/edge-exhaust/regime-overlay-features-2026-12-19.csv.gz \
      --vi-json docs/reports/edge-exhaust/vi-th-pit-book-costv2-2026-12-15.json \
      --out docs/reports/edge-exhaust/regime-overlay-2026-12-19.json \
      --md docs/reports/edge-exhaust/regime-overlay-2026-12-19.md
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
GOLD = ROOT / "experiments" / "gold-thb-usd-causality"
sys.path.insert(0, str(GOLD / "live"))
sys.path.insert(0, str(GOLD / "research"))
sys.path.insert(0, str(HERE))

import regime_overlay_features as rof          # noqa: E402
import set_sector_rotation as sr               # noqa: E402
import set_sector_paper as ssp                 # noqa: E402
import set_sector_pit_audit as audit           # noqa: E402
import mai_dual_mom_edge_exhaust as mme        # noqa: E402
import paper_trade as pt                       # noqa: E402
import mtf as mtf_mod                          # noqa: E402

COST_SECTOR = sr.COST          # 0.0015 per unit |dw|, monthly
MAI_COST = 0.0015               # per side, canonical
GOLD_COST_SIDE = 0.0012 / 2.0   # cost_rt charged half per side
IS_FRAC = 0.6
W_LO, W_HI = 0.25, 1.5          # volsize clip
TE_CAP = 0.25                   # te_tilt clip
MIN_MEMBERS = audit.MIN_MEMBERS


# ------------------------------------------------------------------ stats --

def perf_stats(rets, freq):
    """rets: periodic simple returns. freq = periods/year."""
    r = pd.Series(rets).astype(float).dropna()
    if len(r) < 3:
        return {"n": int(len(r))}
    eq = (1 + r).cumprod()
    yrs = len(r) / freq
    total = float(eq.iloc[-1] - 1)
    cagr = float(eq.iloc[-1] ** (1 / yrs) - 1) if yrs > 0 else np.nan
    sd = float(r.std())
    sharpe = float(r.mean() / sd * np.sqrt(freq)) if sd > 0 else np.nan
    maxdd = float((eq / eq.cummax() - 1).min())
    return {"n": int(len(r)), "total_ret": round(total, 4),
            "cagr": round(cagr, 4) if np.isfinite(cagr) else None,
            "sharpe": round(sharpe, 3) if np.isfinite(sharpe) else None,
            "maxdd": round(maxdd, 4),
            "mean_ret": round(float(r.mean()), 6)}


def nw_t(x, lag):
    """Newey-West t for mean(x); NaN dropped."""
    v = pd.Series(x).astype(float).dropna().to_numpy()
    n = len(v)
    if n < 8:
        return {"t": None, "n": int(n), "mean": None}
    m = float(v.mean())
    u = v - m
    s2 = float(np.dot(u, u)) / n
    for l in range(1, min(lag, n - 1) + 1):
        w = 1.0 - l / (lag + 1.0)
        s2 += 2.0 * w * float(np.dot(u[l:], u[:-l])) / n
    if s2 <= 0:
        return {"t": 0.0 if m == 0 else None, "n": int(n),
                "mean": round(m, 8)}
    return {"t": round(float(m / np.sqrt(s2 / n)), 2), "n": int(n),
            "mean": round(m, 8)}


def nw_lag(freq):
    return int(max(2, min(10, freq // 25)))


def is_oos_slices(idx, frac=IS_FRAC):
    """(is_mask, oos_mask) numpy bool arrays over sorted decisions."""
    n = len(idx)
    cut = int(n * frac)
    is_m = np.zeros(n, dtype=bool)
    is_m[:cut] = True
    return is_m, ~is_m


# ------------------------------------------------------- feature helpers --

def feat_series(panel, asset, col, cal):
    """Feature column for `asset` reindexed+ffilled onto `cal`."""
    s = panel.loc[panel["asset"] == asset].set_index("date")[col] \
        .sort_index()
    return s.reindex(cal).ffill()


def ord_rv_map(px, pid, is_mask, shrink_k=30):
    """Fit ord_pid -> mean forward-rv20 on IS days (shrunk to grand
    mean). rv20 per ordinal_grammar.py: std of the next 20 daily log
    returns after the pattern's last day (ddof=0 vs pandas ddof=1 —
    scale-only difference, terciles unaffected)."""
    logc = np.log(px.astype(float))
    r = logc.diff()
    # std(r[t+1..t+20]) at position t  ==  roll20(r.shift(-1)).shift(-19)
    rv20 = r.shift(-1).rolling(20).std().shift(-19)
    d = pd.DataFrame({"pid": pid, "rv": rv20}).dropna()
    d = d[d["pid"] >= 0]
    d_is = d[is_mask.reindex(d.index).fillna(False)]
    grand = float(d_is["rv"].mean()) if len(d_is) else np.nan
    if not np.isfinite(grand):
        return {}, np.nan
    g = d_is.groupby("pid")["rv"].agg(["mean", "count"])
    rv_map = {int(p): float((row["mean"] * row["count"]
                             + grand * shrink_k)
                            / (row["count"] + shrink_k))
              for p, row in g.iterrows()}
    return rv_map, grand


def te_lagged(src_px, cal):
    """Source daily LOG return lagged one book-day: value at cal date t
    = source log return into the previous cal date (known at t-1
    close) — causality_screen [0,1]-cell convention (src_t-1 -> tgt_t).
    """
    r = np.log(src_px.astype(float)).diff()
    rf = r.reindex(cal).ffill()
    return rf.shift(1)


def tercile_fit(f_is, y_is, min_n=30):
    """IS tercile edges of f + mean y per tercile + worst-tercile idx.
    f_is, y_is: aligned Series. Returns dict or None."""
    d = pd.concat([f_is.rename("f"), y_is.rename("y")], axis=1) \
        .dropna()
    if len(d) < min_n or d["f"].nunique() < 3:
        return None
    q1, q2 = d["f"].quantile([1 / 3, 2 / 3])
    if not (q1 < q2):
        return None
    t = pd.cut(d["f"], bins=[-np.inf, q1, q2, np.inf],
               labels=[0, 1, 2]).astype(int)
    means = d.groupby(t)["y"].mean()
    if means.isna().all():
        return None
    worst = int(means.idxmin())
    return {"edges": (float(q1), float(q2)),
            "means": {int(k): float(v) for k, v in means.items()},
            "worst": worst, "n": int(len(d))}


def tercile_of(f, edges):
    q1, q2 = edges
    return pd.cut(f, bins=[-np.inf, q1, q2, np.inf],
                  labels=[0, 1, 2]).astype(float)


def _rv_fwd(px, h):
    """Forward realized vol: std of next h daily log returns (ddof=1)."""
    r = np.log(px.astype(float)).diff()
    return r.shift(-1).rolling(h).std().shift(-(h - 1))


def te_tilt_w(f, idx, is_m, asset_ret):
    """w = 1 + clip(b_IS*z/rw_IS, +-TE_CAP). z = IS-standardized lagged
    source return; b = IS OLS slope of next-day asset ret on z; rw =
    IS daily asset ret std (vol units)."""
    f = f.reindex(idx).ffill()
    is_s = pd.Series(is_m, index=idx)
    mu, sd = f[idx[is_m]].mean(), f[idx[is_m]].std()
    if not np.isfinite(sd) or sd == 0:
        return None, None
    z = (f - mu) / sd
    y = asset_ret.reindex(idx)
    d = pd.concat([z.rename("z"), y.rename("y")], axis=1).dropna()
    dis = d[is_s.reindex(d.index).fillna(False)]
    if len(dis) < 60 or dis["z"].std() == 0:
        return None, None
    b = float(np.polyfit(dis["z"], dis["y"], 1)[0])
    rw = float(dis["y"].std())
    w = 1 + np.clip(b * z / max(rw, 1e-9), -TE_CAP, TE_CAP)
    return w.fillna(1.0).clip(0.0, 1.5), {"b": b, "rw": rw,
                                       "z_mu": float(mu), "z_sd": float(sd)}


def volsize_w(f, idx, is_m, px):
    """w = clip(median_rv21_IS / rv_hat_tercile, W_LO, W_HI)."""
    f = f.reindex(idx).ffill()
    is_s = pd.Series(is_m, index=idx)
    rv21 = _rv_fwd(px.dropna().sort_index(), 21)
    rv_d = rv21.reindex(idx).ffill()
    fitv = tercile_fit(f[idx[is_m]], rv_d[idx[is_m]])
    if fitv is None:
        return None, None
    t = tercile_of(f, fitv["edges"])
    rv_map = {i: fitv["means"].get(i, np.nan) for i in (0, 1, 2)}
    med = float(np.nanmedian(rv_d[idx[is_m]].dropna()))
    if not np.isfinite(med):
        return None, None
    wmap = {i: (float(np.clip(med / rv_map[i], W_LO, W_HI))
                if np.isfinite(rv_map.get(i, np.nan))
                and rv_map[i] > 0 else 1.0)
            for i in (0, 1, 2)}
    w = t.map(wmap).fillna(1.0)
    return w, fitv


# ============================================================ BOOK: SECTOR ==

def sector_panels(data):
    """P,L,bench,cal,me,R,uni,sectors + G/eop,G/bop,ew/bop for the
    fine-sector mom12 book (set_sector_pit_audit convention)."""
    sectors = {}
    for _, r in pd.read_csv(data / "set_pit_sectors.csv").iterrows():
        sectors[r["symbol"]] = {"sector": r["sector"],
                                "industry": r["industry"]}
    uni = sr.load_symbols(data, "set_pit_stocks")
    want = set(uni) | set(sectors)
    P, L, bench, cal = sr.load_prices(data, "set_pit_stocks", want)
    me = sr.month_ends(cal)
    me = me[me >= pd.Timestamp("2005-01-01")]
    R = audit.stock_monthly_returns(P, L, me)
    G_bop, cnt_b, _ = audit.group_panel(R, uni, sectors, "sector", me,
                                      MIN_MEMBERS, lag=1)
    ew_bop = audit.ew_panel(R, uni, me, lag=1)
    G_eop, cnt_e, _ = audit.group_panel(R, uni, sectors, "sector", me,
                                      MIN_MEMBERS, lag=0)
    ew_eop = audit.ew_panel(R, uni, me, lag=0)
    return dict(P=P, L=L, bench=bench, cal=cal, me=me, R=R, uni=uni,
                sectors=sectors, G_bop=G_bop, ew_bop=ew_bop,
                G_eop=G_eop, ew_eop=ew_eop)


def sector_book(G, bench, me, start="2007-01-01", end=None,
                score_lookback=12):
    """Per-month book primitives shared by all gate variants:
    decision date d=me[k], earn month (d, dn]=me[k+1]; top groups,
    gross next-month EW return, regime_up — identical math to
    ssp.run's invest/port_r (pre-cost)."""
    mkt_me = pd.Series(
        [float(bench.loc[d] / bench.loc[me[i - 1]] - 1)
         if i > 0 else np.nan for i, d in enumerate(me)], index=me)
    mkt_mom6 = (1 + mkt_me.fillna(0)).rolling(6).apply(
        np.prod, raw=True) - 1
    end = pd.Timestamp(end) if end else me[-1]
    rows = []
    for k in range(len(me) - 1):
        d, dn = me[k], me[k + 1]
        if d < pd.Timestamp(start) or d > end:
            continue
        sig = sr.momentum(G, d, score_lookback)
        top = ssp.tercile_top(sig) if sig is not None else []
        regime_up = bool(mkt_mom6.get(d, np.nan) > 0)
        nxt = G.loc[dn]
        vals = [nxt[g] for g in top
                if np.isfinite(nxt.get(g, np.nan))]
        gross = float(np.mean(vals)) if vals else 0.0
        rows.append(dict(date=d, earn=dn, top=top, gross=gross,
                         regime_up=regime_up))
    return pd.DataFrame(rows).set_index("date")


def sector_run(book, invest_fn, size_fn=None, cost=COST_SECTOR):
    """Monthly net-return series for one exposure rule. invest_fn(row)
    -> bool; size_fn(row) -> w in [0,1.5] applied to gross. Costs on
    weighted |dw| exactly like ssp.run (w={g:w/n})."""
    rows = []
    prev_w, eq = {}, 1.0
    for _, r in book.iterrows():
        inv = bool(invest_fn(r))
        w = float(size_fn(r)) if (size_fn and inv) else \
            (1.0 if inv else 0.0)
        w = min(max(w, 0.0), 1.5)
        n = len(r["top"])
        wt = {g: w / n for g in r["top"]} if (inv and n and w > 0) else {}
        to = sum(abs(wt.get(g, 0.0) - prev_w.get(g, 0.0))
                 for g in set(wt) | set(prev_w))
        costf = cost * to
        eq *= 1 - costf
        gw = w * float(r["gross"])
        net = (1 - costf) * (1 + gw) - 1
        eq *= 1 + gw
        prev_w = wt
        rows.append((net, to, eq, gw, costf))
    out = pd.DataFrame(rows, index=book.index,
                       columns=["ret", "turnover", "eq", "gross",
                                "costf"])
    return out


def eval_sector_cells(book, panel, feature_cols, bench, tag):
    """All overlay cells for one sector book variant (bop/eop)."""
    cells = []
    idx = book.index
    is_m, _ = is_oos_slices(idx)
    base_invest = lambda r: bool(r["top"]) and r["regime_up"]
    ungated = lambda r: bool(r["top"])

    def run_and_collect(name, overlay, invest_fn, size_fn=None,
                        extra=None):
        led = sector_run(book, invest_fn, size_fn=size_fn)
        cells.append(dict(book=tag, feature=name, overlay=overlay,
                          ret=led["ret"], turnover=float(
                              led["turnover"].mean()),
                          gross=led["gross"], cost=led["costf"],
                          fit=extra))

    run_and_collect("-", "base_regime6m", base_invest)
    run_and_collect("-", "base_ungated", ungated)

    set_px = rof.load_close(DATA_DIR, "set")
    rv21 = _rv_fwd(set_px, 21)

    for col in feature_cols:
        if col == "ord_rv":
            pid = feat_series(panel, "set", "ord_pid", idx)
            rv_map, grand = ord_rv_map(
                set_px, pid, pd.Series(is_m, index=idx))
            f = pid.map(rv_map).fillna(grand)
        else:
            f = feat_series(panel, "set", col, idx)
        f = f.reindex(idx).ffill()
        # ---- gate: replace regime6m / AND on top ----
        for slot in ("replace", "and"):
            if slot == "replace":
                exposed = pd.Series(
                    [bool(t) for t in book["top"]], index=idx)
            else:
                exposed = pd.Series(
                    [bool(t) and bool(ru) for t, ru in
                     zip(book["top"], book["regime_up"])], index=idx)
            fit_mask = exposed & pd.Series(is_m, index=idx)
            fit = tercile_fit(f[fit_mask], book["gross"][fit_mask])
            if fit is None:
                continue
            t = tercile_of(f, fit["edges"])
            ok = (t != fit["worst"]).fillna(True)

            if slot == "replace":
                inv_fn = lambda r, ok=ok: bool(r["top"]) and \
                    bool(ok.get(r.name, True))
            else:
                inv_fn = lambda r, ok=ok: bool(r["top"]) and \
                    r["regime_up"] and bool(ok.get(r.name, True))
            led = sector_run(book, inv_fn)
            cells.append(dict(book=tag, feature=col,
                              overlay=f"gate_{slot}", ret=led["ret"],
                              turnover=float(led["turnover"].mean()),
                              gross=led["gross"], cost=led["costf"],
                              fit=fit))
        # ---- volsize on regime6m base ----
        w, fitv = volsize_w(f, idx, is_m, set_px)
        if w is not None:
            led = sector_run(book, base_invest, size_fn=lambda r: float(
                w.get(r.name, 1.0)))
            cells.append(dict(book=tag, feature=col, overlay="volsize",
                              ret=led["ret"],
                              turnover=float(led["turnover"].mean()),
                              gross=led["gross"], cost=led["costf"],
                              fit=fitv))
    return cells


DATA_DIR = None  # set in main for rof.load_close


# ============================================================= BOOK: MAI ====

# Features already lagged to "known at close t-1" need no shift;
# close-t features (spectral/det/vg/ordinal) are shifted one day so a
# daily book's day-t return (earned t-1 -> t, position set at close
# t-1) is only ever conditioned on information available at t-1.
DECISION_LAG = {"specE": 1, "det_252": 1, "vg_h_252": 1,
                "vg_deg_252": 1, "ord_rv": 1,
                "mtf_score": 0, "te_dxy": 0, "te_xau": 0}


def decision_feature(f, col):
    return f.shift(DECISION_LAG.get(col, 1))


def eval_mai(panel, feature_cols, data):
    mme.LAB = Path(data)
    df = mme.load()
    I = mme.add_indicators(df)
    led, trades, eq = mme.simulate(I, mme.START, **mme.CANON)
    led["d"] = pd.to_datetime(led["date"])
    led = led.set_index("d").sort_index()
    px = I["px"]
    base_ret = led["eq"].astype(float).pct_change().fillna(0.0)
    # pos[t] is the position held t -> t+1; day-t return (t-1 -> t)
    # was earned under pos[t-1]
    invested_day = (led["pos"] == "LONG").astype(float).shift(1) \
        .fillna(0.0)
    asset_ret = px.pct_change()
    idx = led.index
    is_m, _ = is_oos_slices(idx)
    cells = []
    for col in feature_cols + ["te_dxy"]:
        if col == "te_dxy":
            f = te_lagged(rof.load_close(data, "dxy"), idx)
        elif col == "ord_rv":
            pid = feat_series(panel, "mai", "ord_pid", idx)
            rv_map, grand = ord_rv_map(
                px, pid, pd.Series(is_m, index=idx))
            f = pid.map(rv_map).fillna(grand)
        else:
            f = feat_series(panel, "mai", col, idx)
        f = decision_feature(f, col)
        # gate: bad tercile fitted on IS invested-day asset returns
        exp_ret = asset_ret.where(invested_day > 0)
        fit = tercile_fit(f[idx[is_m]], exp_ret[idx[is_m]])
        if fit is not None:
            t = tercile_of(f, fit["edges"])
            w = (~(t == fit["worst"])).astype(float).where(
                f.notna(), 1.0)
            cells.append(dict(book="mai-dual-mom", feature=col,
                              overlay="gate", w=w, fit=fit))
        # sizing
        if col.startswith("te_"):
            w, fit2 = te_tilt_w(f, idx, is_m, asset_ret)
            if w is not None:
                cells.append(dict(book="mai-dual-mom", feature=col,
                                  overlay="te_tilt", w=w, fit=fit2))
        else:
            w, fit2 = volsize_w(f, idx, is_m, px)
            if w is not None:
                cells.append(dict(book="mai-dual-mom", feature=col,
                                  overlay="volsize", w=w, fit=fit2))
    return dict(book="mai-dual-mom", base_ret=base_ret,
                invested=invested_day, asset_ret=asset_ret, cells=cells,
                is_mask=is_m, idx=idx)


def apply_daily_w(base_ret, invested, w, cost_rate):
    """ret' = w*base_ret - cost_rate*|dw|*invested.
    Returns (net, gross, cost). dw fillna(0): constant w -> no overlay
    cost; strategy's own entry/exit costs stay inside base_ret."""
    w = w.reindex(base_ret.index).fillna(1.0)
    inv = invested.reindex(base_ret.index).fillna(0.0)
    gross = w * base_ret
    dw = w.diff().abs().fillna(0.0)
    cost = cost_rate * dw * inv
    return gross - cost, gross, cost


# ============================================================ BOOK: GOLD ====

def gold_wealth(led):
    """regime_map.py convention: realized on CONVERT rows + open mtm."""
    led = led.copy()
    led["date"] = pd.to_datetime(led["date"])
    led = led.set_index("date").sort_index()
    conv = led["action"].astype(str).str.startswith("CONVERT")
    led["realized_step"] = np.where(conv, pd.to_numeric(
        led["mtm_thb"], errors="coerce"), 0.0)
    led["realized_cum"] = led["realized_step"].cumsum()
    in_pos = led["pos"].isin(["LONG", "USD_LEG"])
    led["open_mtm"] = np.where(in_pos, pd.to_numeric(
        led["mtm_thb"], errors="coerce"), 0.0)
    led["wealth"] = led["realized_cum"] + led["open_mtm"]
    return led, in_pos


def eval_gold(panel, feature_cols, data):
    pt.LAB = Path(data)
    df = pt.load()
    df = df.join(mtf_mod.mtf_features(df))
    led, trades = pt.run(df, "2015-06-01", cost_rt=0.0012)
    led, in_pos = gold_wealth(led)
    idx = led.index
    bg = df["xau_thb_bg"].reindex(idx)
    # return space: 1-bar notional marked at prior close —
    # ret_t = d_wealth_t / px_bg_{t-1} (0 while FLAT since d_wealth=0)
    d_w = led["wealth"].diff().fillna(0.0)
    base_ret = (d_w / bg.shift(1)).fillna(0.0)
    asset_ret = bg.pct_change()
    # in_pos[t] is exposure during t -> t+1; day-t return (t-1 -> t)
    # was earned under pos[t-1]
    in_pos_day = in_pos.astype(float).shift(1).fillna(0.0)
    is_m, _ = is_oos_slices(idx)
    cells = []
    px_xau_thb = rof.load_close(data, "xau_thb")
    for col in feature_cols + ["te_dxy", "te_xau"]:
        if col == "te_dxy":
            f = te_lagged(rof.load_close(data, "dxy"), idx)
        elif col == "te_xau":
            f = te_lagged(rof.load_close(data, "xau_usd"), idx)
        elif col == "ord_rv":
            pid = feat_series(panel, "xau_thb", "ord_pid", idx)
            rv_map, grand = ord_rv_map(
                px_xau_thb, pid, pd.Series(is_m, index=idx))
            f = pid.map(rv_map).fillna(grand)
        else:
            asset = "xauthb" if col == "specE" else "xau_thb"
            f = feat_series(panel, asset, col, idx)
        f = decision_feature(f, col)
        # uniform frame: f_dec[t] = info known at close t-1, which
        # conditions the day-t return (t-1 -> t) earned under pos[t-1].
        # Gate fit: worst-tercile of f_dec vs IS asset returns on
        # invested days (in_pos_day = pos[t-1]).
        exp_ret = asset_ret.where(in_pos_day > 0)
        fit = tercile_fit(f[idx[is_m]], exp_ret[idx[is_m]])
        if fit is not None:
            t = tercile_of(f, fit["edges"])
            # ef[d] must carry info known at close d = f_dec[d+1]
            bad = pd.Series(
                ((t == fit["worst"]).shift(-1)).fillna(False).values,
                index=idx)
            led2, _tr2 = pt.run(df, "2015-06-01", cost_rt=0.0012,
                                ext_flat=bad)
            led2, _ip2 = gold_wealth(led2)
            bg2 = df["xau_thb_bg"].reindex(led2.index)
            d_w2 = led2["wealth"].diff().fillna(0.0)
            ret2 = (d_w2 / bg2.shift(1)).reindex(idx).fillna(0.0)
            cells.append(dict(book="gold-overlay", feature=col,
                              overlay="gate", ret=ret2, fit=fit))
        # sizing
        if col.startswith("te_"):
            w, fit2 = te_tilt_w(f, idx, is_m, asset_ret)
            ov = "te_tilt"
        else:
            w, fit2 = volsize_w(f, idx, is_m, px_xau_thb)
            ov = "volsize"
        if w is not None:
            cells.append(dict(book="gold-overlay", feature=col,
                              overlay=ov, w=w, fit=fit2))
    return dict(book="gold-overlay", base_ret=base_ret,
                in_pos=in_pos_day, cells=cells,
                is_mask=is_m, idx=idx)


# ------------------------------------------------------------------ VI ----

def eval_vi(panel, feature_cols, vi_json):
    d = json.load(open(vi_json))
    cells = []
    set_px = rof.load_close(DATA_DIR, "set")
    for leg in ("pit:v1abs", "pit:rank"):
        sim = d["sims"].get(leg)
        if not sim or "quarters" not in sim:
            continue
        q = pd.DataFrame(sim["quarters"])
        q["from"] = pd.to_datetime(q["from"])
        q = q.sort_values("from").reset_index(drop=True)
        qidx = pd.DatetimeIndex(q["from"])
        is_m, _ = is_oos_slices(qidx)
        is_s = pd.Series(is_m, index=qidx)
        cells.append(dict(book=f"vi-paper:{leg}", feature="-",
                          overlay="base",
                          ret=pd.Series(q["book"].values, index=qidx),
                          fit=None))
        for col in feature_cols:
            if col == "ord_rv":
                pid = feat_series(panel, "set", "ord_pid", qidx)
                rv_map, grand = ord_rv_map(
                    set_px, pid, is_s)
                f = pid.map(rv_map).fillna(grand)
            else:
                f = feat_series(panel, "set", col, qidx)
            fq = pd.Series(f.values, index=qidx)
            fit = tercile_fit(fq[is_s],
                              pd.Series(q["book"].values,
                                        index=qidx)[is_s], min_n=8)
            if fit is None:
                continue
            t = tercile_of(fq, fit["edges"])
            bad = (t == fit["worst"]).fillna(False).values
            ret = np.where(bad, 0.0, q["book"].values)
            cells.append(dict(book=f"vi-paper:{leg}", feature=col,
                              overlay="gate",
                              ret=pd.Series(ret, index=qidx),
                              base_ret=pd.Series(q["book"].values,
                                                 index=qidx),
                              fit=fit, n_q=len(q)))
    return cells


# ----------------------------------------------------------------- main ---

def verdict_of(cell):
    """improves / neutral / hurts from OOS diff + consistency."""
    t = cell["diff_oos"].get("t")
    cons = cell["consistency"]
    if cons == "insufficient":
        return "descriptive"
    if t is None:
        return "neutral"
    if t >= 1.0 and cons == "consistent":
        return "improves"
    if t <= -1.0 and cons == "consistent":
        return "hurts"
    return "neutral"


def slot_of(cell, verdict):
    if verdict == "descriptive":
        return "n/a"
    if verdict != "improves":
        return "reject"
    ov = cell["overlay"]
    if ov.startswith("gate"):
        return "regime gate"
    return "sizing overlay"


def main() -> int:
    global DATA_DIR
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", required=True)
    ap.add_argument("--features", required=True)
    ap.add_argument("--vi-json", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--md", default=None)
    ap.add_argument("--books", nargs="+",
                    default=["sector", "mai", "gold", "vi"])
    a = ap.parse_args()
    DATA_DIR = Path(a.data).expanduser()
    data = DATA_DIR

    panel = pd.read_csv(a.features, parse_dates=["date"])
    panel = panel.drop_duplicates(["asset", "date"], keep="last")

    feature_cols = ["specE", "det_252", "vg_h_252", "vg_deg_252",
                    "ord_rv", "mtf_score"]

    all_cells = []   # dicts: book, feature, overlay, ret[,w,fit,...]
    book_meta = {}

    if "sector" in a.books:
        print("sector: building PIT panels...", file=sys.stderr,
              flush=True)
        sp = sector_panels(data)
        bench = sp["bench"]
        for tag, G, ew in (("sector-mom12-bop", sp["G_bop"],
                            sp["ew_bop"]),
                           ("sector-mom12-eop", sp["G_eop"],
                            sp["ew_eop"])):
            book = sector_book(G, bench, sp["me"])
            book["bench_mo"] = [
                float(bench.loc[r["earn"]] / bench.loc[r.name] - 1)
                for _, r in book.iterrows()]
            cells = eval_sector_cells(book, panel, feature_cols,
                                      bench, tag)
            # attach bench returns for reference metrics
            for c in cells:
                c["bench_ret"] = pd.Series(book["bench_mo"].values,
                                           index=book.index)
            all_cells.extend(cells)
            book_meta[tag] = {
                "n_months": int(len(book)), "freq": 12,
                "is_mask": is_oos_slices(book.index)[0].tolist(),
                "book_index": [str(d.date()) for d in book.index],
            }
            print(f"{tag}: {len(book)} months, "
                  f"{len(cells)} cells", file=sys.stderr)

    if "mai" in a.books:
        print("mai: simulating...", file=sys.stderr, flush=True)
        mai = eval_mai(panel, feature_cols, data)
        book_meta["mai-dual-mom"] = {
            "n_days": int(len(mai["base_ret"])), "freq": 252,
            "is_mask": mai["is_mask"].tolist(),
            "book_index": [str(d.date()) for d in mai["idx"]],
            "base": perf_stats(mai["base_ret"], 252)}
        all_cells.append(dict(book="mai-dual-mom", feature="-",
                              overlay="base", ret=mai["base_ret"]))
        for c in mai["cells"]:
            if "ret" in c:
                all_cells.append(c)
            else:
                net, gross, cost = apply_daily_w(
                    mai["base_ret"], mai["invested"], c["w"],
                    MAI_COST)
                all_cells.append(dict(book="mai-dual-mom",
                                      feature=c["feature"],
                                      overlay=c["overlay"], ret=net,
                                      gross=gross, cost=cost,
                                      turnover=float(
                                          (c["w"].diff().abs()
                                           * mai["invested"]).mean()),
                                      fit=c["fit"]))
        print(f"mai: {len(mai['cells'])} cells", file=sys.stderr)

    if "gold" in a.books:
        print("gold: replaying...", file=sys.stderr, flush=True)
        gold = eval_gold(panel, feature_cols, data)
        book_meta["gold-overlay"] = {
            "n_days": int(len(gold["base_ret"])), "freq": 252,
            "is_mask": gold["is_mask"].tolist(),
            "book_index": [str(d.date()) for d in gold["idx"]],
            "base": perf_stats(gold["base_ret"], 252)}
        all_cells.append(dict(book="gold-overlay", feature="-",
                              overlay="base", ret=gold["base_ret"]))
        for c in gold["cells"]:
            if "ret" in c:
                all_cells.append(c)
            else:
                w = c["w"].reindex(gold["base_ret"].index) \
                    .fillna(1.0)
                inv = gold["in_pos"]
                gross = w * gold["base_ret"]
                # cost_rt is proportional to 1-bar notional -> already
                # in return units; charge per-side half on |dw| while
                # a position exists
                cost = GOLD_COST_SIDE * w.diff().abs().fillna(0.0) \
                    * inv
                net = gross - cost
                all_cells.append(dict(book="gold-overlay",
                                      feature=c["feature"],
                                      overlay=c["overlay"], ret=net,
                                      gross=gross, cost=cost,
                                      turnover=float(
                                          (w.diff().abs()
                                           * inv).mean()),
                                      fit=c["fit"]))
        print(f"gold: {len(gold['cells'])} cells", file=sys.stderr)

    if "vi" in a.books and a.vi_json:
        print("vi: quarterly gates...", file=sys.stderr, flush=True)
        vi_cells = eval_vi(panel, feature_cols, a.vi_json)
        vi_meta = {}
        for c in vi_cells:
            if c["feature"] != "-":
                continue
            bk = c["book"]
            vi_meta[bk] = {
                "n_quarters": int(c.get("n_q", len(c["ret"]))),
                "freq": 4, "descriptive": True,
                "book_index": [str(d.date()) for d in c["ret"].index],
                "base": perf_stats(c["ret"], 4)}
        for c in vi_cells:
            all_cells.append(c)
        book_meta.update(vi_meta)

    # ------------------------------------------------------- score cells --
    from collections import defaultdict
    by_book = defaultdict(list)
    for c in all_cells:
        by_book[c["book"]].append(c)

    results = {"generated": str(pd.Timestamp.now()),
               "card": "signal-geom-regime-overlay",
               "params": {"is_frac": IS_FRAC,
                          "w_clip": [W_LO, W_HI], "te_cap": TE_CAP,
                          "features": feature_cols,
                          "nw_lag": "max(2,min(10,freq//25))"},
               "books": {}, "cells": []}

    for bk, meta in book_meta.items():
        results["books"][bk] = {k: v for k, v in meta.items()}

    for bk, cells in by_book.items():
        if bk.startswith("vi-paper"):
            freq = 4
        else:
            freq = book_meta.get(bk, {}).get("freq", 252)
        lag = nw_lag(freq)
        # canonical base: overlay == 'base', else base_regime6m, else
        # first base_*
        base = next((c for c in cells if c["overlay"] == "base"),
                    next((c for c in cells
                          if c["overlay"].startswith("base")), None))
        if base is None:
            continue
        base_ret = base["ret"]
        if bk in results["books"]:
            results["books"][bk]["base"] = perf_stats(base_ret, freq)
        # IS mask for this book
        if bk in book_meta and "book_index" in book_meta[bk]:
            bidx = pd.DatetimeIndex(book_meta[bk]["book_index"])
            n = len(bidx)
            ism_full = np.zeros(n, dtype=bool)
            ism_full[: int(n * IS_FRAC)] = True
            is_s = pd.Series(ism_full, index=bidx)
        else:
            is_s = None
        alt_base = next((c for c in cells
                         if c["overlay"] == "base_ungated"), None)
        for c in cells:
            if c is base:
                continue
            r = c["ret"]
            aligned = pd.concat(
                [pd.Series(r).rename("v"),
                 pd.Series(base_ret).rename("b")], axis=1).dropna()
            if len(aligned) < 10:
                continue
            if is_s is not None:
                ism = is_s.reindex(aligned.index).fillna(False) \
                    .values
            else:
                ism = np.zeros(len(aligned), dtype=bool)
                ism[: int(len(aligned) * IS_FRAC)] = True
            diff = aligned["v"] - aligned["b"]
            cell = {
                "book": bk, "feature": c["feature"],
                "overlay": c["overlay"],
                "full": perf_stats(aligned["v"], freq),
                "base_full": perf_stats(aligned["b"], freq),
                "is": perf_stats(aligned["v"][ism], freq),
                "oos": perf_stats(aligned["v"][~ism], freq),
                "diff": nw_t(diff, lag),
                "diff_is": nw_t(diff[ism], lag),
                "diff_oos": nw_t(diff[~ism], lag),
                "consistency": _consistency(diff, ism),
                "fit": c.get("fit"),
                "verdict": None,
            }
            if alt_base is not None and c["overlay"] == "gate_replace":
                ab = pd.concat(
                    [pd.Series(r).rename("v"),
                     pd.Series(alt_base["ret"]).rename("b")],
                    axis=1).dropna()
                cell["diff_vs_ungated"] = nw_t(ab["v"] - ab["b"], lag)
            if "cost" in c and c.get("cost") is not None:
                cell["cost_drag_bps_period"] = round(float(
                    c["cost"].abs().mean()) * 1e4, 3)
                if "gross" in c:
                    cell["cost2x_total"] = round(float(
                        (1 + c["gross"] - 2 * c["cost"]).prod() - 1), 4)
            cell["verdict"] = verdict_of(cell)
            cell["slot"] = slot_of(cell, cell["verdict"])
            if book_meta.get(bk, {}).get("descriptive"):
                cell["verdict"] = "descriptive"
                cell["slot"] = "n/a"
            results["cells"].append(cell)

    Path(a.out).write_text(json.dumps(results, indent=1, default=str))
    print(f"wrote {a.out} cells={len(results['cells'])}")
    if a.md:
        write_md(results, Path(a.md))
    return 0


def _consistency(diff, is_mask):
    d_is = pd.Series(diff)[is_mask].dropna()
    d_oos = pd.Series(diff)[~is_mask].dropna()
    if len(d_is) < 5 or len(d_oos) < 5:
        return "insufficient"
    si, so = np.sign(d_is.mean()), np.sign(d_oos.mean())
    if si == 0 or so == 0:
        return "flat"
    return "consistent" if si == so else "flip"


def write_md(res, path):
    L = ["# Regime-overlay integration — edge-exhaust-signal-geometry "
         "(2026-12-19)\n",
         "Card `signal-geom-regime-overlay` (OPS-1716). Machine-readable "
         "artifact: `regime-overlay-2026-12-19.json` (same dir).\n",
         "## Books\n"]
    for bk, meta in res["books"].items():
        L.append(f"### {bk}")
        keep = {k: v for k, v in meta.items()
                if k not in ("book_index", "is_mask")}
        L.append("```json")
        L.append(json.dumps(keep, indent=1, default=str)[:2000])
        L.append("```\n")
    L.append("## Cells (overlay vs canonical base)\n")
    L.append("| book | feature | overlay | verdict | slot | "
             "full_ret | base_ret | oos_ret | diff_t_oos | consist |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for c in res["cells"]:
        f_, b_ = c["full"], c["base_full"]
        L.append(
            f"| {c['book']} | {c['feature']} | {c['overlay']} | "
            f"{c['verdict']} | {c['slot']} | "
            f"{f_.get('total_ret','?')} | {b_.get('total_ret','?')} | "
            f"{c['oos'].get('total_ret','?')} | "
            f"{c['diff_oos'].get('t','?')} | {c['consistency']} |")

    # ---- findings ----
    from collections import Counter, defaultdict
    L.append("\n## Findings\n")
    cnt = defaultdict(Counter)
    for c in res["cells"]:
        cnt[c["book"]][c["verdict"]] += 1
    L.append("| book | improves | neutral | hurts | descriptive |")
    L.append("|---|---|---|---|---|")
    for bk in res["books"]:
        v = cnt.get(bk, Counter())
        L.append(f"| {bk} | {v['improves']} | {v['neutral']} | "
                 f"{v['hurts']} | {v['descriptive']} |")
    L.append("")
    non = [c for c in res["cells"]
           if c["verdict"] in ("improves", "hurts")]
    if non:
        L.append("Non-neutral cells:")
        for c in non:
            L.append(f"- `{c['book']}` / {c['feature']} / "
                     f"{c['overlay']}: **{c['verdict']}** "
                     f"(slot={c['slot']}, OOS diff-t="
                     f"{c['diff_oos'].get('t')}, "
                     f"consistency={c['consistency']})")
        L.append("")
    L.append(
        "Notes: all overlay parameters (tercile edges, IS-worst-tercile "
        "pick, rv21 vol maps, TE tilt slopes) are fitted on the first "
        "60% of each book's decision timeline and frozen; the last 40% "
        "is untouched OOS. Daily-book features are decision-aligned "
        "(close-t features shifted one day; mtf_score/TE already lagged) "
        "so no overlay conditions a return on same-close information. "
        "vi-paper legs are quarterly (n=18) and descriptive only. "
        "Verdicts use NW-t on the overlay-minus-base daily/monthly "
        "return diff plus IS/OOS sign consistency; |t|>=1 & consistent "
        "=> improves/hurts.")
    path.write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
