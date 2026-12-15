#!/usr/bin/env python3
"""Phase B-lite — feature-model magnitude sweep (OPS-2437), v2.

v1 (jh_phaseB.py) was killed: monthly-protocol HGB cells cost ~1-2h
each on the loaded dell -> ~4 days for 288 cells. v2 keeps scientific
coverage with a defensible cost split:

  LR  : FULL grid, production-exact monthly walk-forward
        legs{usd,thb} x sets{A,B,AB,ABV} x thr{0.5,1.0,1.5%}
        x dir{up,dn,abs} x h{1,5}  = 144 cells (~1-3min each)
  HGB : reduced grid, quarterly-refit walk-forward (screening cadence;
        monthly-protocol confirmation deferred to winners)
        legs x sets{AB,ABV} x thr{1.0,1.5%} x dir x h{5} = 48 cells
  emp : empirical-CDF on thr{0.5,1.0,1.5,2.5%} x dir x h x legs = 48
        score series, era splits on every cell.

Era splits: e_91_05 / e_06_15 / e_16p. Incremental JSONL checkpoint
per cell -> /tmp/jh_phaseB2_cells.jsonl; score arrays ->
/tmp/jh_phaseB2_scores/{key}.npy
"""
import os as _os
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS",
           "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    _os.environ.setdefault(_v, "2")
del _os, _v

import sys, os, json, time, importlib.util, traceback
from pathlib import Path
import numpy as np
import pandas as pd
import multiprocessing as mp

JH_PATH = os.path.expanduser(
    "~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/"
    "research/jump_hazard.py")
spec = importlib.util.spec_from_file_location("jh", JH_PATH)
jh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(jh)

DATA = Path(os.path.expanduser(
    "~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data"))
CELLS_JSONL = Path("/tmp/jh_phaseB2_cells.jsonl")
SCORE_DIR = Path("/tmp/jh_phaseB2_scores")
SCORE_DIR.mkdir(exist_ok=True)
LOG = Path("/tmp/jh_phaseB2.log")

THRS = [0.005, 0.01, 0.015]
THRS_HGB = [0.01, 0.015]
THRS_EMP = [0.005, 0.01, 0.015, 0.025]
DIRS = ("up", "dn", "abs")
HORIZONS = (1, 5)
ERAS = [("e_91_05", None, pd.Timestamp("2005-12-31")),
        ("e_06_15", pd.Timestamp("2006-01-01"),
         pd.Timestamp("2015-12-31")),
        ("e_16p", pd.Timestamp("2016-01-01"), None)]
HGB_SETS = ("AB", "ABV")

LEGS = {}
RET = {}
SETS = {}


def log(msg):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def load_vol_ratio(data, index):
    p = data / "gc_f_daily_ohlcv.csv"
    if not p.exists():
        return pd.Series(np.nan, index=index)
    v = pd.read_csv(p)
    v["date"] = pd.to_datetime(v["date"]).dt.tz_localize(None) \
        .dt.normalize()
    v = v.sort_values("date").drop_duplicates("date")
    vol = v.set_index("date")["volume"].astype(float)
    vol = vol.where(vol >= 1000)
    med = vol.rolling(60, min_periods=30).median()
    return (vol / med).reindex(index)


def tier_labels(df, ret_col):
    r = df[ret_col]
    out = pd.DataFrame(index=df.index)
    for thr in THRS:
        tag = f"t{int(round(thr * 1000)):03d}"
        for h in HORIZONS:
            fwd = r.shift(-1)[::-1].rolling(h).max()[::-1]
            fdn = (-r).shift(-1)[::-1].rolling(h).max()[::-1]
            fab = r.abs().shift(-1)[::-1].rolling(h).max()[::-1]
            out[f"y_{tag}_up_h{h}"] = (fwd > thr).astype(float)
            out[f"y_{tag}_dn_h{h}"] = (fdn > thr).astype(float)
            out[f"y_{tag}_abs_h{h}"] = (fab > thr).astype(float)
    for h in HORIZONS:
        cols = [c for c in out.columns if c.endswith(f"_h{h}")]
        out.loc[out.index[-h:], cols] = np.nan
    return out


def build_leg(leg):
    log(f"[build] leg={leg}")
    if leg == "usd":
        df = jh.load_xau_returns(DATA)
        df["thb_ret"] = jh.load_thb_returns(DATA, df.index)
        ret_col = "xau_ret"
        akey, abkey = "A_gold_local", "AB_combined"
    else:
        df = jh.load_thb_leg(DATA)
        ret_col = "xaut_ret"
        akey, abkey = "A_thb_local", "AB_thb_combined"
    df = df.join(jh.load_cot_pctile(DATA, df.index))
    df = df.join(jh.load_sentiment(DATA, df.index))
    df = df.join(jh.load_gld_basis(DATA, df.index))

    r = df["xau_ret"]
    df["xau_rv5"] = r.rolling(5).std()
    df["xau_rv20"] = r.rolling(20).std()
    df["xau_rv60"] = r.rolling(60).std()
    df["xau_vov"] = df["xau_rv20"].rolling(60).std()
    df["xau_rv_ratio"] = df["xau_rv5"] / df["xau_rv60"]
    df["xau_mom5"] = r.rolling(5).sum()
    df["xau_mom20"] = r.rolling(20).sum()
    t = df["thb_ret"]
    df["thb_rv20"] = t.rolling(20, min_periods=15).std()
    df["thb_rv60"] = t.rolling(60, min_periods=45).std()
    df["thb_mom5"] = t.rolling(5, min_periods=3).sum()

    if leg == "thb":
        rt = df["xaut_ret"]
        df["xaut_rv5"] = rt.rolling(5).std()
        df["xaut_rv20"] = rt.rolling(20).std()
        df["xaut_rv60"] = rt.rolling(60).std()
        df["xaut_vov"] = df["xaut_rv20"].rolling(60).std()
        df["xaut_rv_ratio"] = df["xaut_rv5"] / df["xaut_rv60"]
        df["xaut_mom5"] = rt.rolling(5).sum()
        df["xaut_mom20"] = rt.rolling(20).sum()
        df["thb_rv5"] = t.rolling(5, min_periods=4).std()
        df["thb_rv_ratio"] = df["thb_rv5"] / df["thb_rv60"]
        df["thb_mom20"] = t.rolling(20, min_periods=15).sum()
        df["thb_dd52"] = (df["thb_px"]
                          / df["thb_px"].rolling(
                              252, min_periods=126).max() - 1.0)

    volr = load_vol_ratio(DATA, df.index)
    df["vol_ratio_d"] = volr
    df["vol_ratio_d5"] = volr - volr.shift(5)

    fred_df = jh.load_fred_features(DATA, df.index, refresh=False)
    df = df.join(fred_df)

    months_all = pd.Series(df.index).dt.to_period("M").unique()
    knn_pair = ("thb_ret", "xau_ret") if leg == "usd" \
        else ("thb_ret", "xaut_ret")
    df["knn_dist_pct"] = jh.knn_dist_percentile(df, months_all,
                                              pair=knn_pair)

    df = df.join(tier_labels(df, ret_col))

    fs = jh.FEATURE_SETS[leg]
    ab = list(fs[abkey])
    SETS[leg] = {
        "A": list(fs[akey]),
        "B": list(fs["B_credit_fred"]),
        "AB": ab,
        "ABV": ab + ["vol_ratio_d", "vol_ratio_d5"],
    }
    LEGS[leg] = df
    RET[leg] = df[ret_col]
    log(f"[build] leg={leg} rows={len(df)} "
        f"{df.index.min().date()}..{df.index.max().date()} "
        f"knn_cov={df['knn_dist_pct'].notna().mean():.2f}")


# ------------------------------------------------- quarterly-refit HGB
def fit_hgb(train_X, train_y):
    m = jh.HistGradientBoostingClassifier(
        max_iter=200, learning_rate=0.05, max_leaf_nodes=15,
        min_samples_leaf=40, l2_regularization=1.0,
        early_stopping=False)
    m.fit(train_X, train_y)
    return m


def walk_forward_q(df, feature_cols, label_col, refit_every=3):
    """HGB walk-forward with quarterly refits (screening cadence).

    Same PIT discipline as jh.walk_forward (trailing TRAIN_DAYS, strict
    pre-month train) but the fitted model is reused for refit_every-1
    intervening months -> ~3x cheaper. Used ONLY for the Phase-B
    screening grid; production/winner confirmation stays monthly.
    """
    months = pd.Series(df.index).dt.to_period("M").unique()
    preds = pd.Series(np.nan, index=df.index, dtype=float)
    pos = df.index
    pos_period = pd.Series(pos).dt.to_period("M").values
    model, keep_cols = None, None
    since_fit = refit_every
    for month in months:
        month_mask = pos_period == month
        if not month_mask.any():
            continue
        test_idx = np.where(month_mask)[0]
        if since_fit >= refit_every or model is None:
            first_test = test_idx[0]
            train_idx = np.arange(
                max(0, first_test - jh.TRAIN_DAYS),
                first_test)[-jh.TRAIN_DAYS:]
            fitted = False
            if len(train_idx) >= jh.MIN_TRAIN_DAYS:
                ytr = df[label_col].iloc[train_idx].values
                ok = ~np.isnan(ytr)
                if (ok.sum() >= jh.MIN_TRAIN_DAYS
                        and np.nansum(ytr) >= jh.MIN_POS):
                    Xtr_df = df[feature_cols].iloc[train_idx][ok]
                    keep = Xtr_df.columns[Xtr_df.notna().any()]
                    if len(keep) >= 3:
                        try:
                            model = fit_hgb(Xtr_df[keep].values,
                                            ytr[ok])
                            keep_cols = list(keep)
                            since_fit = 0
                            fitted = True
                        except Exception:
                            pass
            if not fitted and model is not None:
                since_fit = 0  # retry next month, keep old model
        if model is None:
            continue
        Xte = df[keep_cols].iloc[test_idx]
        try:
            preds.iloc[test_idx] = model.predict_proba(
                Xte.values)[:, 1]
        except Exception:
            continue
        since_fit += 1
    return preds


# ------------------------------------------------------------------ emp
def run_emp(task):
    leg, direction = task
    df = LEGS[leg]
    index = df.index
    ret = RET[leg]
    rv20 = ret.rolling(20).std()
    if direction == "abs":
        e = ret.abs() / (rv20 + 1e-9)
    elif direction == "dn":
        e = -ret / (rv20 + 1e-9)
    else:
        e = ret / (rv20 + 1e-9)
    e_arr, rv_arr = e.values, rv20.values
    TRAIN_DAYS, MIN_TRAIN = jh.TRAIN_DAYS, jh.MIN_TRAIN_DAYS
    EVT_MIN_OBS = jh.EVT_MIN_OBS
    months = pd.Series(index).dt.to_period("M").unique()
    pos = index
    pday = {thr: pd.Series(np.nan, index=index) for thr in THRS_EMP}
    for m in months:
        mm = (pd.Series(pos).dt.to_period("M") == m).values
        ti = np.where(mm)[0]
        if not len(ti):
            continue
        tr = np.arange(max(0, ti[0] - TRAIN_DAYS), ti[0])[-TRAIN_DAYS:]
        if len(tr) < MIN_TRAIN:
            continue
        et = e_arr[tr]
        et = et[np.isfinite(et)]
        if len(et) < EVT_MIN_OBS:
            continue
        ets = np.sort(et)
        n = len(ets)
        for thr in THRS_EMP:
            ct = thr / (rv_arr[ti] + 1e-9)
            cnt = n - np.searchsorted(ets, ct, side="right")
            p = (cnt + 1.0) / (n + 2.0)
            pday[thr].iloc[ti] = np.where(np.isfinite(ct), p, np.nan)
    out = {}
    for thr in THRS_EMP:
        for h in HORIZONS:
            p = pday[thr]
            key = (f"emp|{leg}|t{int(round(thr*1000)):03d}"
                   f"|{direction}|h{h}")
            out[key] = (1.0 - (1.0 - p) ** h).values
    return out


# ---------------------------------------------------------------- cells
def run_cell(task):
    """task = (leg, setname, model, thr, direction, h)."""
    leg, sname, model, thr, direction, h = task
    tag = f"t{int(round(thr * 1000)):03d}"
    ycol = f"y_{tag}_{direction}_h{h}"
    key = f"{model}|{leg}|{sname}|{tag}|{direction}|h{h}"
    try:
        df = LEGS[leg]
        fcols = [c for c in SETS[leg][sname] if c in df.columns]
        if model == "lr":
            p, _ = jh.walk_forward(df, fcols, h, "lr", ycol)
            arr = p.values.astype(np.float64)
        else:
            arr = walk_forward_q(df, fcols, ycol).values \
                .astype(np.float64)
        return key, arr, None
    except Exception:
        return key, None, traceback.format_exc()


def generic_label(leg, direction, thr, h):
    ret = RET[leg]
    s = ret.abs() if direction == "abs" else (
        -ret if direction == "dn" else ret)
    fwd = s.shift(-1)[::-1].rolling(h).max()[::-1]
    y = (fwd > thr).astype(float)
    y.iloc[-h:] = np.nan
    return y


def cell_metrics(p, y, index):
    d = pd.DataFrame({"p": p, "y": y.values}, index=index).dropna()
    if len(d) < 200:
        return None
    res = {}
    slices = [("all", d)]
    for ename, lo, hi in ERAS:
        ii = d.index
        if lo is not None:
            ii = ii[ii >= lo]
        if hi is not None:
            ii = ii[ii <= hi]
        slices.append((ename, d.loc[ii]))
    for ename, sub in slices:
        if len(sub) < 200:
            res[ename] = {"n": int(len(sub))}
            continue
        base = float(sub["y"].mean())
        dec = np.minimum((sub["p"].rank(pct=True) * 10).astype(int), 9)
        top = sub[dec == 9]
        lift = (float(top["y"].mean() / base)
                if base and len(top) else np.nan)
        brier = float(np.mean((sub["p"] - sub["y"]) ** 2))
        bb = float(np.mean((base - sub["y"]) ** 2))
        res[ename] = {"n": int(len(sub)), "base": round(base, 4),
                      "lift": round(lift, 2),
                      "brier": round(brier, 4),
                      "brier_base": round(bb, 4)}
    return res


def main():
    t0 = time.time()
    for leg in ("usd", "thb"):
        build_leg(leg)

    tasks = []
    for leg in ("usd", "thb"):
        for sname in SETS[leg]:
            # LR: full grid, monthly protocol
            for thr in THRS:
                for direction in DIRS:
                    for h in HORIZONS:
                        tasks.append((leg, sname, "lr", thr,
                                      direction, h))
            # HGB: reduced grid, quarterly refit
            if sname in HGB_SETS:
                for thr in THRS_HGB:
                    for direction in DIRS:
                        tasks.append((leg, sname, "hgb", thr,
                                      direction, 5))
    # cheap high-value cells first: LR grid answers the core Phase-B
    # question (does the credit complex add mid-tier signal?) in ~2h;
    # HGB quarterly cells trail overnight. v1 ordering ran HGB first
    # and produced zero cells in 3h under fleet load.
    tasks.sort(key=lambda t: 0 if t[2] == "lr" else 1)
    emp_tasks = [(leg, d) for leg in ("usd", "thb") for d in DIRS]
    log(f"[phaseB2] {len(tasks)} model cells + {len(emp_tasks)} emp")

    n_done = n_err = 0
    cells_f = open(CELLS_JSONL, "a")

    def emit(rec):
        nonlocal n_done, n_err
        cells_f.write(json.dumps(rec, default=str) + "\n")
        cells_f.flush()
        n_done += 1
        if "error" in rec:
            n_err += 1
        if n_done % 10 == 0:
            el = time.time() - t0
            log(f"[phaseB2] {n_done} cells "
                f"({el/60:.0f}min, eta {(el/n_done)*(len(tasks)-n_done)/60:.0f}min)")

    ctx = mp.get_context("fork")
    with ctx.Pool(6) as pool:
        emp_async = {pool.apply_async(run_emp, (t,)): t
                     for t in emp_tasks}
        for key, arr, err in pool.imap_unordered(run_cell, tasks,
                                                 chunksize=1):
            if err:
                emit({"key": key, "error": err[-400:]})
                continue
            parts = key.split("|")
            leg, sname, tag = parts[1], parts[2], parts[3]
            direction, h = parts[4], int(parts[5][1:])
            thr = int(tag[1:]) / 1000.0
            np.save(SCORE_DIR / f"{key.replace('|','_')}.npy", arr)
            ycol = f"y_{tag}_{direction}_h{h}"
            y = LEGS[leg][ycol]
            m = cell_metrics(arr, y, LEGS[leg].index)
            emit({"key": key, "leg": leg, "set": sname,
                  "model": parts[0], "thr": thr, "dir": direction,
                  "h": h, "metrics": m})
        for ar, task in emp_async.items():
            try:
                out = ar.get()
            except Exception as e:
                emit({"key": f"emp|{task}", "error": str(e)})
                continue
            for key, arr in out.items():
                parts = key.split("|")
                leg, tag, direction = parts[1], parts[2], parts[3]
                h = int(parts[4][1:])
                thr = int(tag[1:]) / 1000.0
                np.save(SCORE_DIR / f"{key.replace('|','_')}.npy", arr)
                y = generic_label(leg, direction, thr, h)
                m = cell_metrics(arr, y, LEGS[leg].index)
                emit({"key": key, "leg": leg, "set": "emp",
                      "model": "emp", "thr": thr, "dir": direction,
                      "h": h, "metrics": m})
    cells_f.close()
    log(f"[phaseB2] DONE {n_done} cells ({n_err} errors) "
        f"{(time.time()-t0)/60:.0f}min -> {CELLS_JSONL}")


if __name__ == "__main__":
    main()
