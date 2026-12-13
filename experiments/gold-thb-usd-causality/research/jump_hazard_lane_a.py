"""Lane A classical bake-off for the gold jump-hazard card.

Reuses research/jump_hazard.py loaders/labels/metrics verbatim so every
lane is scored on the SAME OOS windows as the LR baseline. Lanes:

  dthazard_h{1,5}   : discrete-time hazard — pooled person-period
                      logistic regression (rows = day x k, k=1..h,
                      first-event indicator, k as covariate), monthly
                      walk-forward; P(event<=h)=1-prod(1-p_k).
  cox_h{1,5}        : Cox PH (statsmodels PHReg, breslow) on
                      time-to-next-up-jump capped at 30d; score =
                      1-exp(-Lambda0(h)*exp(x'b)).
  evt_uncond_h{1,5}: peaks-over-threshold GPD on trailing realized
                      fwd-max returns (unconditional hazard).
  evt_vol_h{1,5}    : GPD tail on rv20-standardized residuals;
                      score ~ h * P(e > UP_JUMP/rv20).
  iforest_h{1,5}    : IsolationForest novelty score on B_credit feats.
  lof_h{1,5}        : LOF(novelty) score on B_credit feats.
  hmm_state_h{1,5}  : 3-state GaussianHMM max-posterior (rank score).
  hmm_b_lr_h{1,5}   : LR hazard on B_credit + 3 regime posteriors.

Rank scores get decile lift + event study; probabilistic scores also
Brier. All PIT: monthly refit on trailing TRAIN_DAYS.

Usage (tony-dell exec checkout):
  .venv/bin/python research/jump_hazard_lane_a.py --data ~/gold-jump-bakeoff/data
"""
import argparse
import bisect
import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "research"))
import jump_hazard as jh  # noqa: E402

from sklearn.ensemble import IsolationForest  # noqa: E402
from sklearn.impute import SimpleImputer  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.neighbors import LocalOutlierFactor  # noqa: E402
from sklearn.pipeline import make_pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402
from scipy import stats  # noqa: E402

B_FEATS = jh.PHASE2_FEATURES
UP = jh.UP_JUMP
HORIZONS = (1, 5)
COX_CAP = 30


# ------------------------------------------------------------ data build
def build_df(data: Path) -> pd.DataFrame:
    "Same feature matrix as jump_hazard.main() minus kNN anomaly."""
    df = jh.load_xau_returns(data)
    df["thb_ret"] = jh.load_thb_returns(data, df.index)
    df = df.join(jh.load_cot_pctile(data, df.index))
    df = df.join(jh.load_sentiment(data, df.index))
    df = df.join(jh.load_gld_basis(data, df.index))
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
    fred_df = jh.load_fred_features(data, df.index, refresh=False)
    df = df.join(fred_df)
    df = df.join(jh.add_labels(df))
    return df


def month_slices(df):
    "Yield (month, train_idx, test_idx) replicating jh.walk_forward."""
    months = pd.Series(df.index).dt.to_period("M").unique()
    pos = df.index
    for month in months:
        mm = (pd.Series(pos).dt.to_period("M") == month).values
        if not mm.any():
            continue
        test_idx = np.where(mm)[0]
        first_test = test_idx[0]
        train_idx = np.arange(max(0, first_test - jh.TRAIN_DAYS),
                              first_test)[-jh.TRAIN_DAYS:]
        if len(train_idx) < jh.MIN_TRAIN_DAYS:
            continue
        yield month, train_idx, test_idx


# ---------------------------------------------------------------- lanes
def dthazard_scores(df, feat_cols):
    "Pooled person-period discrete hazard, one fit per horizon."""
    r = df["xau_ret"].values
    jump = (r > UP).astype(float)
    results = {h: pd.Series(np.nan, index=df.index, dtype=float)
               for h in HORIZONS}
    Xcache = {i: df[feat_cols].iloc[i].values for i in range(len(df))}
    for month, tr, te in month_slices(df):
        for h in HORIZONS:
            Xk, yk = [], []
            for i in tr:
                base = Xcache[i]
                if np.isnan(base).all():
                    continue
                for k in range(1, h + 1):
                    j = i + k
                    if j >= len(r):
                        break
                    seg = jump[i + 1:j + 1]
                    if seg[k - 1] == 1 and seg[:k - 1].sum() == 0:
                        yv = 1.0
                    elif seg[:k].sum() > 0:
                        break  # exited risk set at earlier event
                    else:
                        yv = 0.0
                    Xk.append(list(base) + [float(k)])
                    yk.append(yv)
            if len(yk) < 200:
                continue
            Xk = np.asarray(Xk, dtype=float)
            yk = np.asarray(yk)
            col_ok = ~np.isnan(Xk).all(axis=0)
            Xk = Xk[:, col_ok]
            okx = ~np.isnan(Xk).any(axis=1)
            Xk, yk = Xk[okx], yk[okx]
            if len(yk) < 200 or yk.sum() < jh.MIN_POS * h:
                continue
            try:
                mk = make_pipeline(SimpleImputer(strategy="median"),
                                   StandardScaler(),
                                   LogisticRegression(C=0.5, max_iter=1000))
                mk.fit(Xk, yk)
                surv = np.ones(len(te))
                for k in range(1, h + 1):
                    Xte = np.column_stack(
                        [df[feat_cols].iloc[te].values,
                         np.full(len(te), float(k))])[:, col_ok]
                    okte = ~np.isnan(Xte).any(axis=1)
                    pk = np.full(len(te), np.nan)
                    pk[okte] = mk.predict_proba(Xte[okte])[:, 1]
                    surv *= np.where(np.isnan(pk), 1.0, 1.0 - pk)
                arr = 1.0 - surv
                arr[np.isnan(df[feat_cols].iloc[te].values).all(axis=1)] = np.nan
                results[h].iloc[te] = arr
            except Exception as e:  # noqa: BLE001
                print(f"  WARN dthazard {month} h{h}: {e}", file=sys.stderr)
    return results


def cox_scores(df, feat_cols):
    """Cox PH on time-to-next-up-jump; score = 1-exp(-Lambda0(h)*rr)."""
    from statsmodels.duration.hazard_regression import PHReg
    r = df["xau_ret"].values
    n = len(r)
    jump_days = np.where(r > UP)[0]
    results = {h: pd.Series(np.nan, index=df.index, dtype=float)
               for h in HORIZONS}
    for month, tr, te in month_slices(df):
        first_test = te[0]
        Xtr_l, dur, evt = [], [], []
        for i in tr:
            # censor at the train/test boundary: an origin's outcome is
            # only observed up to first_test (no test-month leakage
            # beyond the <=h-day edge the baseline labels already have)
            avail = first_test - i
            nxt_pos = bisect.bisect_right(jump_days, i)
            if (nxt_pos < len(jump_days)
                    and jump_days[nxt_pos] - i <= min(COX_CAP, avail)):
                d, e = jump_days[nxt_pos] - i, 1
            else:
                d, e = min(COX_CAP, avail), 0
            Xtr_l.append(df[feat_cols].iloc[i].values)
            dur.append(d)
            evt.append(e)
        Xtr = np.asarray(Xtr_l, dtype=float)
        col_ok = ~np.isnan(Xtr).all(axis=0)
        if col_ok.sum() < 3:
            continue
        Xtr = Xtr[:, col_ok]
        ok = ~np.isnan(Xtr).any(axis=1)
        dur_a, evt_a = np.asarray(dur), np.asarray(evt)
        if ok.sum() < jh.MIN_TRAIN_DAYS // 2 or evt_a[ok].sum() < jh.MIN_POS * 2:
            continue
        try:
            mod = PHReg(dur_a[ok].astype(float), Xtr[ok],
                        status=evt_a[ok].astype(int), ties="breslow")
            res = mod.fit(disp=0, maxiter=100)
            # baseline_cumulative_hazard = list of [times, cumhaz, surv]
            bch = res.baseline_cumulative_hazard[0]
            times = np.asarray(bch[0], dtype=float)
            cumhaz = np.asarray(bch[1], dtype=float)
            lam_h = {h: float(np.interp(h, times, cumhaz, left=0.0))
                     for h in HORIZONS}
            Xte = df[feat_cols].iloc[te].values[:, col_ok]
            okte = ~np.isnan(Xte).any(axis=1)
            if not okte.any():
                continue
            eta = np.zeros(len(te))
            eta[okte] = Xte[okte] @ res.params
            rr = np.exp(np.clip(eta, -20, 20))
            for h in HORIZONS:
                arr = np.full(len(te), np.nan)
                arr[okte] = 1 - np.exp(-lam_h[h] * rr[okte])
                results[h].iloc[te] = arr
        except Exception as e:  # noqa: BLE001
            print(f"  WARN cox {month}: {e}", file=sys.stderr)
    return results


def gpd_fit(excess):
    excess = np.asarray(excess, dtype=float)
    excess = excess[np.isfinite(excess) & (excess > 0)]
    if len(excess) < 30:
        return None
    try:
        c, loc, scale = stats.genpareto.fit(excess, floc=0)
        return float(c), float(scale)
    except Exception:
        return None


def evt_scores(df):
    "EVT: uncond GPD on trailing fwd-max; vol-conditioned on residuals."""
    r = df["xau_ret"]
    rv20 = df["xau_rv20"]
    res = {name: {h: pd.Series(np.nan, index=df.index, dtype=float)
                  for h in HORIZONS}
           for name in ("evt_uncond", "evt_vol")}
    for month, tr, te in month_slices(df):
        for h in HORIZONS:
            tr_fwd = df[f"fwd_max_h{h}"].iloc[tr].values
            tr_fwd = tr_fwd[np.isfinite(tr_fwd)]
            if len(tr_fwd) > 200:
                u = np.quantile(tr_fwd, 0.90)
                fit = gpd_fit(tr_fwd[tr_fwd > u] - u)
                if fit:
                    c, sc = fit
                    zeta = float(np.mean(tr_fwd > u))
                    if UP > u:
                        p = zeta * stats.genpareto.sf(UP - u, c, 0, sc)
                    else:
                        p = float(np.mean(tr_fwd > UP))
                    res["evt_uncond"][h].iloc[te] = float(np.clip(p, 0, 1))
            e_tr = (r / (rv20 + 1e-9)).iloc[tr].values
            e_tr = e_tr[np.isfinite(e_tr)]
            if len(e_tr) > 200:
                u_e = np.quantile(e_tr, 0.95)
                fit = gpd_fit(e_tr[e_tr > u_e] - u_e)
                if fit:
                    c, sc = fit
                    zeta = float(np.mean(e_tr > u_e))
                    rv_te = rv20.iloc[te].values
                    c_thr = UP / (rv_te + 1e-9)
                    p = np.where(c_thr > u_e,
                                 zeta * stats.genpareto.sf(c_thr - u_e,
                                                           c, 0, sc),
                                 zeta)
                    res["evt_vol"][h].iloc[te] = np.clip(h * p, 0, 1)
    return res


def anomaly_scores(df, feat_cols):
    "IsolationForest + LOF novelty scores on B_credit feature space."""
    out = {name: pd.Series(np.nan, index=df.index, dtype=float)
           for name in ("iforest", "lof")}
    for month, tr, te in month_slices(df):
        Xtr = df[feat_cols].iloc[tr].values
        col_ok = ~np.isnan(Xtr).all(axis=0)
        if col_ok.sum() < 3:
            continue
        Xtr = Xtr[:, col_ok]
        imp = SimpleImputer(strategy="median")
        Xtr_i = imp.fit_transform(Xtr)
        Xte = df[feat_cols].iloc[te].values[:, col_ok]
        okte = ~np.isnan(Xte).any(axis=1)
        if not okte.any():
            continue
        Xte_i = imp.transform(Xte[okte])
        try:
            iso = IsolationForest(n_estimators=200, max_samples=256,
                                  random_state=7, n_jobs=2)
            iso.fit(Xtr_i)
            arr = np.full(len(te), np.nan)
            arr[okte] = -iso.score_samples(Xte_i)
            out["iforest"].iloc[te] = arr
        except Exception as e:  # noqa: BLE001
            print(f"  WARN iforest {month}: {e}", file=sys.stderr)
        try:
            lof = LocalOutlierFactor(n_neighbors=20, novelty=True, n_jobs=2)
            lof.fit(Xtr_i)
            arr = np.full(len(te), np.nan)
            arr[okte] = -lof.score_samples(Xte_i)
            out["lof"].iloc[te] = arr
        except Exception as e:  # noqa: BLE001
            print(f"  WARN lof {month}: {e}", file=sys.stderr)
    return out


def hmm_scores(df):
    "3-state GaussianHMM regime posteriors; raw rank + LR combo."""
    from hmmlearn.hmm import GaussianHMM
    feats = ["xau_rv20", "fred_vix", "fred_stlfsi", "fred_baa10y"]
    n_states = 3
    state_cols = [f"hmm_s{k}" for k in range(n_states)]
    post_df = pd.DataFrame(np.nan, index=df.index, columns=state_cols)
    maxpost = pd.Series(np.nan, index=df.index, dtype=float)
    for month, tr, te in month_slices(df):
        Xtr = df[feats].iloc[tr].values
        col_ok = ~np.isnan(Xtr).all(axis=0)
        if col_ok.sum() < 2:
            continue
        Xtr = Xtr[:, col_ok]
        imp = SimpleImputer(strategy="median")
        Xtr_i = imp.fit_transform(Xtr)
        sc_ = StandardScaler().fit(Xtr_i)
        Xtr_s = sc_.transform(Xtr_i)
        try:
            hmm = GaussianHMM(n_components=n_states, covariance_type="diag",
                              n_iter=100, random_state=7)
            hmm.fit(Xtr_s)
            Xte = df[feats].iloc[te].values[:, col_ok]
            okte = ~np.isnan(Xte).any(axis=1)
            if not okte.any():
                continue
            Xte_s = sc_.transform(imp.transform(Xte[okte]))
            post = hmm.predict_proba(Xte_s)
            maxpost.iloc[te[okte]] = post.max(axis=1)
            for k in range(n_states):
                post_df.iloc[te[okte], k] = post[:, k]
        except Exception as e:  # noqa: BLE001
            print(f"  WARN hmm {month}: {e}", file=sys.stderr)
    # LR combo: B feats + regime probs
    feat_cols = [c for c in B_FEATS if c in df.columns] + state_cols
    comb = {h: pd.Series(np.nan, index=df.index, dtype=float)
            for h in HORIZONS}
    Xall = pd.concat([df[B_FEATS].reset_index(drop=True),
                      post_df.reset_index(drop=True)], axis=1)
    Xall.index = df.index
    for month, tr, te in month_slices(df):
        for h in HORIZONS:
            ytr = df[f"y_up_h{h}"].iloc[tr].values
            ok = ~np.isnan(ytr)
            if ok.sum() < jh.MIN_TRAIN_DAYS or np.nansum(ytr) < jh.MIN_POS:
                continue
            Xtr = Xall.iloc[tr][ok]
            keep = Xtr.columns[Xtr.notna().any()]
            if len(keep) < 3:
                continue
            try:
                m = make_pipeline(SimpleImputer(strategy="median"),
                                  StandardScaler(),
                                  LogisticRegression(C=0.5, max_iter=3000))
                m.fit(Xtr[keep].values, ytr[ok])
                yte = df[f"y_up_h{h}"].iloc[te].values
                valid = ~np.isnan(yte)
                if not valid.any():
                    continue
                p = m.predict_proba(Xall.iloc[te][keep].values[valid])[:, 1]
                comb[h].iloc[te[valid]] = p
            except Exception as e:  # noqa: BLE001
                print(f"  WARN hmm+lr {month} h{h}: {e}", file=sys.stderr)
    return {"hmm_state": maxpost, "hmm_b_lr": comb}


# ---------------------------------------------------------------- metrics
def score_metrics(df, score: pd.Series, h: int):
    ycol = f"y_up_h{h}"
    d = pd.DataFrame({"p": score, "y": df[ycol]})
    lt = jh.decile_lift(d, "p", "y")
    br = jh.brier(d, "p", "y")
    tmp = df.copy()
    tmp["_score_pct"] = jh.trailing_pct(score)
    es = jh.event_study(tmp, "_score_pct")
    return {"lift": lt, "brier": br, "event_study": es}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(jh.DATA))
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    data = Path(args.data)
    outdir = Path(args.out) if args.out else data
    outdir.mkdir(parents=True, exist_ok=True)

    print(f"[laneA] data={data}")
    t0 = time.time()
    df = build_df(data)
    print(f"  df {len(df)} days {df.index.min().date()}.."
          f"{df.index.max().date()}  ({time.time()-t0:.0f}s)")

    # name -> {h: score series}
    lanes = {}

    print("[laneA] discrete-time hazard...")
    t = time.time()
    lanes["dthazard"] = dthazard_scores(df, B_FEATS)
    print(f"  done {time.time()-t:.0f}s")

    print("[laneA] Cox PH...")
    t = time.time()
    lanes["cox"] = cox_scores(df, B_FEATS)
    print(f"  done {time.time()-t:.0f}s")

    print("[laneA] EVT...")
    t = time.time()
    evt = evt_scores(df)
    lanes.update(evt)
    print(f"  done {time.time()-t:.0f}s")

    print("[laneA] IsolationForest + LOF...")
    t = time.time()
    ano = anomaly_scores(df, B_FEATS)
    for name, s in ano.items():
        lanes[name] = {h: s for h in HORIZONS}
    print(f"  done {time.time()-t:.0f}s")

    print("[laneA] HMM regime...")
    t = time.time()
    hmm = hmm_scores(df)
    lanes["hmm_state"] = {h: hmm["hmm_state"] for h in HORIZONS}
    lanes["hmm_b_lr"] = hmm["hmm_b_lr"]
    print(f"  done {time.time()-t:.0f}s")

    # ---- metrics + persist ----
    rep = {"generated_at": str(pd.Timestamp.now()),
           "data_span": [str(df.index.min().date()),
                         str(df.index.max().date())],
           "n_days": int(len(df)), "results": {}}
    score_df = pd.DataFrame(index=df.index)
    score_df["xau_ret"] = df["xau_ret"]
    for h in HORIZONS:
        score_df[f"y_up_h{h}"] = df[f"y_up_h{h}"]
    for name, per_h in lanes.items():
        for h in HORIZONS:
            s = per_h[h]
            key = f"{name}|h{h}"
            rep["results"][key] = score_metrics(df, s, h)
            score_df[key.replace("|", "_")] = s
    score_df.to_csv(outdir / "laneA_scores.csv")
    (outdir / "laneA_report.json").write_text(
        json.dumps(rep, indent=2, default=str))

    print("\n=== laneA lift (top-decile) ===")
    for key, m in rep["results"].items():
        lt, br = m.get("lift"), m.get("brier")
        if lt:
            print(f"  {key}: lift={lt['lift_x_top_decile']} "
                  f"rate={lt['top_decile'].get('event_rate')} "
                  f"base={lt['base_rate']} n={lt['n_oos']} "
                  f"brier={br['brier_model'] if br else '-'}")
    print(f"[laneA] wrote {outdir}/laneA_report.json "
          f"({time.time()-t0:.0f}s total)")


if __name__ == "__main__":
    main()
