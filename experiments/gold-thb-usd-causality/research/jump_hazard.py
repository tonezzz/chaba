"""Gold jump-hazard model — predictive-maintenance-style rare-event score.

Card: gold-lab-jump-hazard (OPS-2300). Framing: hazard, not timing —
estimate P(an up-jump occurs within h days | current state). Success =
precision@top-decile lift vs base rate + calibration (Brier), NOT Sharpe.

Labels on data/xau_usd.csv daily log returns (GC=F-rebuilt close,
OPS-2298); --label picks which family is modeled (up/dn/abs2):
  up-jump primary : r > +2.5%
  variants        : down-jump r < -2.5%, top-2% |r| (descriptive base rates)
Horizons h in {1,5}: y_h(t) = 1{max(r[t+1..t+h]) > thr}.
All three label families are always computed (add_labels/base_rates);
--label only selects which one the walk-forward models and which output
files are written, so up/dn/abs2 hazard CSVs coexist.

Features (existing collectors only, all point-in-time):
  gold leg : realized vol 5/20/60d + vol-of-vol, rv5/rv60, momentum 5/20d
  thb leg  : USDTHB realized vol 20/60d + 5d momentum (data/usd_thb.csv)
  cot leg  : CFTC mm_net percentile, trailing-156-report, usable +4d
             after report_date (same convention as score_window cotgate)
  news     : news_sentiment_{xau,thb} daily score, ffill; coverage starts
             ~2026-12-05 -> effectively unevaluated, treated as weak
  basis    : GLD premium/discount vs NAV + 5d tonnage change
             (data/gld_flows.csv via collect_gld.py)
  anomaly  : trended_anomaly k-NN neighbor-distance percentile —
             monthly walk-forward, PIT (research/trended_anomaly.py
             convention: window=3 x (thb_ret,xau_ret) vectors, K=20,
             scaler+kNN fit on the same trailing train window)

Phase 2 credit-stress leg (free FRED fredgraph.csv, no key; cached to
data/fred_<SID>.csv):
  BAMLH0A0HYM2 HY OAS (2023-12+), BAA10Y Moody's Baa-10y credit spread
  (1986+, long-history complement), VIXCLS, DFII10 (10y TIPS real yield),
  DTWEXBGS broad dollar, SOFR-EFFR funding-stress spread, STLFSI4 weekly
  financial-stress index (ffilled). Each level joined on date + 20d delta.

Models: LogisticRegression (median-impute + standardize) and
HistGradientBoostingClassifier, monthly walk-forward refit on a trailing
TRAIN_DAYS window — same discipline as score_window.py / walkforward.py.
Point-in-time only: every feature at t uses data <= t; labels use t+1..t+h.

Evaluation (pooled OOS across walk-forward months):
  - base rates for all label variants x horizons
  - lift table: decile of score -> actual event rate vs base rate
  - Brier score vs base-rate benchmark
  - event study: hazard-score percentile in the 5 days before each of the
    15 largest historical up-jumps
  - phase-2 ablation: feature sets {gold+local (A), credit-FRED (B),
    A+B} — which leg carries the lift

Outputs (per --label; suffixed so the three hazard series coexist):
  data/jump_hazard_{label}.csv          date, p_{label}_h1, p_{label}_h5,
                                score_h1, score_h5, model_h1, model_h5,
                                top feature contributions
  data/jump_hazard_report_{label}.json  all metrics/tables
  data/jump_hazard_preds_{label}_*.csv  per-combo OOS prediction checkpoints

Daily mode (gold-jump-hazard-daily, OPS-2309): prediction checkpoints are
incremental — an existing ckpt is extended by re-fitting only the month
containing its last covered date onward (monthly walk-forward is
deterministic, so refitting that month is idempotent). Predictions are
emitted for EVERY walk-forward test day, including the trailing h days
whose labels are not yet observable — that is what makes the daily
hazard CSV a live score rather than an evaluation artifact. Eval metrics
(decile lift, Brier) are unchanged: they dropna on the label anyway.

Wired into the gold-thb-usd-lab 06:30 chain (ssot.jobs.yml) for daily
CSV accumulation only — observational evidence gathering, NOT a trading
signal: no score_window gates, paper_trade ledgers, or alert slots are
touched. Reflexivity caveat: a predicted jump can be traded away; lift
is reported honestly, no timing claims.

Usage:
    .venv/bin/python research/jump_hazard.py                 # up label
    .venv/bin/python research/jump_hazard.py --label dn      # down-jumps
    .venv/bin/python research/jump_hazard.py --label abs2    # |r| jumps
    .venv/bin/python research/jump_hazard.py --skip-fred     # phase 1 only
    .venv/bin/python research/jump_hazard.py --refresh-fred  # refetch FRED
"""
import argparse
import json
import sys
import time
import urllib.parse
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.neighbors import NearestNeighbors
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"

# ---- walk-forward / label params (env-overridable for experiments) ----
TRAIN_DAYS = int(__import__("os").environ.get("JH_TRAIN_DAYS", "1260"))
MIN_TRAIN_DAYS = int(__import__("os").environ.get("JH_MIN_TRAIN", "756"))
MIN_POS = int(__import__("os").environ.get("JH_MIN_POS", "8"))
UP_JUMP = 0.025
DOWN_JUMP = -0.025
HORIZONS = (1, 5)
KNN_WINDOW = 3
KNN_K = 20
KNN_LOOKBACK = 1260

FRED_SERIES = {
    # id -> (feature prefix, level+delta20?)
    "BAMLH0A0HYM2": ("hy_oas", True),     # ICE BofA HY OAS, 2023-12+
    "BAA10Y": ("baa10y", True),           # Moody's Baa - 10y UST, 1986+
    "VIXCLS": ("vix", True),              # CBOE VIX, 1990+
    "DFII10": ("dfii10", True),           # 10y TIPS real yield, 2003+
    "DTWEXBGS": ("dtwexbgs", True),       # broad dollar, 2006+
    "SOFR": (" sofr_raw", False),         # placeholder, spread built pairwise
    "EFFR": ("effr_raw", False),
    "STLFSI4": ("stlfsi", True),          # weekly STL Fed stress, 1993+
}
FRED_UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-gold-lab"}

PHASE1_FEATURES = [
    "xau_rv5", "xau_rv20", "xau_rv60", "xau_vov", "xau_rv_ratio",
    "xau_mom5", "xau_mom20",
    "thb_rv20", "thb_rv60", "thb_mom5",
    "cot_mm_pctile",
    "sent_xau", "sent_thb",
    "gld_premium", "gld_tonnes_chg5",
    "knn_dist_pct",
]
PHASE2_FEATURES = [
    "fred_hy_oas", "fred_hy_oas_d20",
    "fred_baa10y", "fred_baa10y_d20",
    "fred_vix", "fred_vix_d20",
    "fred_dfii10", "fred_dfii10_d20",
    "fred_dtwexbgs", "fred_dtwexbgs_d20",
    "fred_sofr_effr", "fred_sofr_effr_d20",
    "fred_stlfsi", "fred_stlfsi_d20",
]
FEATURE_SETS = {
    "A_gold_local": PHASE1_FEATURES,
    "B_credit_fred": PHASE2_FEATURES,
    "AB_combined": PHASE1_FEATURES + PHASE2_FEATURES,
}


# ---------------------------------------------------------------- loaders
def load_xau_returns(data):
    """Daily log returns of XAU (GC=F-rebuilt close). Master index."""
    df = pd.read_csv(data / "xau_usd.csv", parse_dates=["date"])
    df = df.sort_values("date").drop_duplicates("date")
    px = df.set_index("date")["close"].astype(float)
    r = np.log(px).diff()
    return pd.DataFrame({"xau_ret": r}).dropna()


def load_thb_returns(data, index):
    """USDTHB log returns mapped onto the XAU date index (NaN off-days)."""
    p = data / "usd_thb.csv"
    if not p.exists():
        return pd.Series(np.nan, index=index, name="thb_ret")
    df = pd.read_csv(p, parse_dates=["date"])
    px = (df.sort_values("date").drop_duplicates("date")
          .set_index("date")["close"].astype(float))
    r = np.log(px).diff().rename("thb_ret")
    return r.reindex(index)


def load_cot_pctile(data, index):
    """COT mm_net percentile, +4d publication lag (score_window convention)."""
    p = data / "cot_gc.csv"
    if not p.exists():
        return pd.Series(np.nan, index=index, name="cot_mm_pctile")
    cot = pd.read_csv(p, parse_dates=["report_date"])
    cot = cot.sort_values("report_date").reset_index(drop=True)
    cot["mm_net"] = (pd.to_numeric(cot["mm_long"], errors="coerce")
                     - pd.to_numeric(cot["mm_short"], errors="coerce"))
    pcts = []
    for i in range(len(cot)):
        win = cot["mm_net"].iloc[max(0, i - 156):i].dropna()
        v = cot["mm_net"].iloc[i]
        pcts.append(float((win < v).mean()) if len(win) >= 52
                    and pd.notna(v) else np.nan)
    cot["pctile"] = pcts
    cot["avail"] = cot["report_date"] + pd.Timedelta(days=4)
    s = (cot.dropna(subset=["pctile"])
         .set_index("avail")["pctile"].sort_index())
    return s.reindex(index, method="ffill").rename("cot_mm_pctile")


def load_sentiment(data, index):
    """Daily news sentiment score per asset, ffilled; NaN pre-coverage."""
    out = {}
    for asset in ("xau", "thb"):
        p = data / f"news_sentiment_{asset}.csv"
        if p.exists():
            s = pd.read_csv(p, parse_dates=["date"])
            s = (s.dropna(subset=["score"])
                 .set_index("date")["score"].astype(float).sort_index())
            out[f"sent_{asset}"] = s.reindex(index, method="ffill")
        else:
            out[f"sent_{asset}"] = pd.Series(np.nan, index=index)
    return pd.DataFrame(out)


def load_gld_basis(data, index):
    """GLD premium/discount vs NAV + 5d tonnage change (collect_gld.py)."""
    p = data / "gld_flows.csv"
    if not p.exists():
        return pd.DataFrame({
            "gld_premium": np.nan, "gld_tonnes_chg5": np.nan}, index=index)
    df = pd.read_csv(p, parse_dates=["date"])
    df = df.sort_values("date").drop_duplicates("date").set_index("date")
    prem = pd.to_numeric(df["premium_discount"], errors="coerce")
    tonnes = pd.to_numeric(df["tonnes"], errors="coerce")
    chg5 = tonnes.pct_change(5)
    out = pd.DataFrame({
        "gld_premium": prem.reindex(index, method="ffill"),
        "gld_tonnes_chg5": chg5.reindex(index, method="ffill"),
    })
    return out


def fetch_fred(sid, data, refresh=False):
    """FRED series via fredgraph.csv; cached to data/fred_<sid>.csv."""
    cache = data / f"fred_{sid}.csv"
    if cache.exists() and not refresh:
        try:
            df = pd.read_csv(cache, parse_dates=["date"])
            if len(df) and (pd.Timestamp.now()
                            - df["date"].max()).days < 7:
                return df.set_index("date")["close"].astype(float)
        except Exception:
            pass
    import urllib.request
    url = ("https://fred.stlouisfed.org/graph/fredgraph.csv?id="
           + urllib.parse.quote(sid))
    last_err = None
    for attempt in range(3):
        try:
            try:
                import requests
                text = requests.get(url, headers=FRED_UA, timeout=60).text
            except ImportError:
                req = urllib.request.Request(url, headers=FRED_UA)
                with urllib.request.urlopen(req, timeout=60) as r:
                    text = r.read().decode("utf-8", "replace")
            rows = []
            for line in text.splitlines()[1:]:
                parts = line.split(",")
                if len(parts) < 2 or parts[1] in ("", "."):
                    continue
                try:
                    rows.append((parts[0], float(parts[1])))
                except ValueError:
                    continue
            if not rows:
                raise ValueError("empty FRED response")
            s = pd.Series({pd.Timestamp(d): v for d, v in rows})
            s = s[~s.index.duplicated(keep="last")].sort_index()
            pd.DataFrame({"date": s.index, "close": s.values}).to_csv(
                cache, index=False)
            return s.rename("close")
        except Exception as e:  # noqa: BLE001 - retry then report
            last_err = e
            time.sleep(2 * (attempt + 1))
    print(f"  WARN fred {sid}: fetch failed ({last_err})", file=sys.stderr)
    if cache.exists():
        df = pd.read_csv(cache, parse_dates=["date"])
        return df.set_index("date")["close"].astype(float)
    return pd.Series(dtype=float)


def load_fred_features(data, index, refresh=False):
    """Phase-2 credit-stress features, ffilled onto the master index."""
    series = {}
    for sid, (prefix, _) in FRED_SERIES.items():
        series[prefix.strip()] = fetch_fred(sid, data, refresh=refresh)
    out = {}
    # SOFR-EFFR funding-stress spread on union calendar, then ffill
    sofr, effr = series.get("sofr_raw"), series.get("effr_raw")
    if len(sofr) and len(effr):
        both = pd.concat([sofr.rename("s"), effr.rename("e")], axis=1)
        spread = (both["s"] - both["e"]).dropna()
        series["sofr_effr"] = spread
    for prefix, s in series.items():
        if not len(s):
            continue
        lvl = s.reindex(index, method="ffill")
        out[f"fred_{prefix}"] = lvl
        out[f"fred_{prefix}_d20"] = lvl - lvl.shift(20)
    return pd.DataFrame(out)


# ------------------------------------------------------- kNN anomaly dist
def knn_dist_percentile(df, months_eval):
    """PIT k-NN neighbor-distance percentile per trended_anomaly.py.

    Feature vector = trailing KNN_WINDOW daily (thb_ret, xau_ret) pairs
    flattened (2*KNN_WINDOW dims). For each eval month, scaler+kNN are fit
    on the trailing KNN_LOOKBACK feature rows before the month; the test
    day's distance to its KNN_K-th neighbor is expressed as a percentile
    of the training distances (0-1, bounded, regime-relative).
    """
    need = ["xau_ret", "thb_ret"]
    sub = df[need].dropna()
    if len(sub) < KNN_WINDOW + KNN_K + 30:
        return pd.Series(np.nan, index=df.index, name="knn_dist_pct")
    rets = sub[["thb_ret", "xau_ret"]].values
    dates = sub.index
    X = []
    xdates = []
    for t in range(KNN_WINDOW - 1, len(rets)):
        X.append(rets[t - KNN_WINDOW + 1:t + 1].ravel().astype(np.float64))
        xdates.append(dates[t])
    X = np.asarray(X)
    xdates = pd.DatetimeIndex(xdates)

    result = pd.Series(np.nan, index=df.index, dtype=float)
    month_periods = pd.Series(xdates).dt.to_period("M")
    for month in months_eval:
        test_mask = (month_periods == month).values
        if not test_mask.any():
            continue
        train_pos = np.where(xdates < xdates[test_mask][0])[0]
        train_pos = train_pos[-KNN_LOOKBACK:]
        if len(train_pos) < KNN_K + 30:
            continue
        Xtr = X[train_pos]
        mu, sd = Xtr.mean(0), Xtr.std(0) + 1e-12
        Xtr_s = (Xtr - mu) / sd
        Xte_s = (X[test_mask] - mu) / sd
        nn = NearestNeighbors(n_neighbors=min(KNN_K + 1, len(Xtr_s)),
                              metric="euclidean")
        nn.fit(Xtr_s)
        d_tr, _ = nn.kneighbors(Xtr_s)
        # training k-th distance (self is nearest -> take KNN_K-th col)
        tr_d = np.sort(d_tr, axis=1)[:, min(KNN_K, d_tr.shape[1] - 1)]
        d_te, _ = nn.kneighbors(Xte_s)
        te_d = np.sort(d_te, axis=1)[:, min(KNN_K, d_te.shape[1] - 1)]
        pct = np.array([np.mean(tr_d <= d) for d in te_d])
        result.loc[xdates[test_mask]] = pct
    return result.rename("knn_dist_pct")


# ------------------------------------------------------------------ labels
def add_labels(df):
    """Forward-looking jump labels; NaN where the horizon is truncated."""
    r = df["xau_ret"]
    n = len(r)
    out = pd.DataFrame(index=df.index)
    for h in HORIZONS:
        fwd = r.shift(-1)[::-1].rolling(h).max()[::-1]  # max r[t+1..t+h]
        fwd_dn = (-r).shift(-1)[::-1].rolling(h).max()[::-1]
        fwd_abs = r.abs().shift(-1)[::-1].rolling(h).max()[::-1]
        out[f"y_up_h{h}"] = (fwd > UP_JUMP).astype(float)
        out[f"y_dn_h{h}"] = (fwd_dn > -DOWN_JUMP).astype(float)
        out[f"fwd_max_h{h}"] = fwd
        # top-2% |r| threshold, full-sample descriptive variant
        thr = r.abs().quantile(0.98)
        out[f"y_abs2_h{h}"] = (fwd_abs > thr).astype(float)
    # tail rows lack a full forward window -> NaN labels
    for h in HORIZONS:
        cols = [c for c in out.columns if c.endswith(f"_h{h}")]
        out.loc[out.index[-h:], cols] = np.nan
    return out


# ------------------------------------------------------------------ model
def fit_predict_month(train_X, train_y, test_X, model_kind):
    if model_kind == "lr":
        m = make_pipeline(
            SimpleImputer(strategy="median"),
            StandardScaler(),
            LogisticRegression(C=0.5, max_iter=3000))
    else:
        m = HistGradientBoostingClassifier(
            max_iter=200, learning_rate=0.05, max_leaf_nodes=15,
            min_samples_leaf=40, l2_regularization=1.0,
            early_stopping=False)
    m.fit(train_X, train_y)
    return m.predict_proba(test_X)[:, 1]


def walk_forward(df, feature_cols, horizon, model_kind, label_col,
                 from_month=None):
    """Monthly walk-forward OOS probabilities for one combo.

    Predicts EVERY test day in each processed month — including the
    trailing h days whose labels are still NaN — so the daily hazard CSV
    scores the newest bar. Eval metrics dropna on the label downstream.
    from_month (a pandas Period 'M') restricts refits to that month and
    later; used for incremental ckpt extension.
    """
    months = pd.Series(df.index).dt.to_period("M").unique()
    if from_month is not None:
        months = [m for m in months if m >= from_month]
    preds = pd.Series(np.nan, index=df.index, dtype=float,
                      name=f"p_{model_kind}_h{horizon}")
    lr_models = {}
    pos = df.index
    for i, month in enumerate(months):
        month_mask = (pd.Series(pos).dt.to_period("M") == month).values
        if not month_mask.any():
            continue
        test_idx = np.where(month_mask)[0]
        # train = trailing TRAIN_DAYS rows strictly before month start
        first_test = test_idx[0]
        train_idx = np.arange(max(0, first_test - TRAIN_DAYS), first_test)
        train_idx = train_idx[-TRAIN_DAYS:]
        if len(train_idx) < MIN_TRAIN_DAYS:
            continue
        ytr = df[label_col].iloc[train_idx].values
        ok = ~np.isnan(ytr)
        if ok.sum() < MIN_TRAIN_DAYS or np.nansum(ytr) < MIN_POS:
            continue
        Xtr_df = df[feature_cols].iloc[train_idx][ok]
        ytr = ytr[ok]
        Xte_df = df[feature_cols].iloc[test_idx]
        # predict all test days (labels may be NaN on the trailing h days)
        keep = Xtr_df.columns[Xtr_df.notna().any()]
        if len(keep) < 3:
            continue
        Xtr = Xtr_df[keep].values
        Xte = Xte_df[keep].values
        try:
            p = fit_predict_month(Xtr, ytr, Xte, model_kind)
        except Exception as e:  # noqa: BLE001
            print(f"  WARN fit {month} {model_kind} h{horizon}: {e}",
                  file=sys.stderr)
            continue
        preds.iloc[test_idx] = p
        if model_kind == "lr":
            lr_models[month] = (train_idx[ok], Xtr)
    return preds, lr_models


# ---------------------------------------------------------------- metrics
def decile_lift(df, pcol, ycol):
    d = df[[pcol, ycol]].dropna()
    if len(d) < 100:
        return None
    base = float(d[ycol].mean())
    ranks = d[pcol].rank(pct=True)
    dec = np.minimum((ranks * 10).astype(int), 9)
    rows = []
    for k in range(10):
        g = d[dec == k]
        if not len(g):
            continue
        rows.append({
            "decile": k + 1,
            "n": int(len(g)),
            "mean_p": round(float(g[pcol].mean()), 5),
            "event_rate": round(float(g[ycol].mean()), 5),
            "lift": round(float(g[ycol].mean() / base), 3) if base else None,
        })
    top = rows[-1] if rows else {}
    return {
        "base_rate": round(base, 5),
        "n_oos": int(len(d)),
        "top_decile": top,
        "lift_x_top_decile": top.get("lift"),
        "table": rows,
    }


def brier(df, pcol, ycol):
    d = df[[pcol, ycol]].dropna()
    if not len(d):
        return None
    base = float(d[ycol].mean())
    return {
        "n": int(len(d)),
        "brier_model": round(float(np.mean((d[pcol] - d[ycol]) ** 2)), 6),
        "brier_base_rate": round(float(np.mean((base - d[ycol]) ** 2)), 6),
        "base_rate": round(base, 5),
    }


def trailing_pct(s, window=252, minp=60):
    """Percentile of each score within its trailing `window` scores."""
    v = s.astype(float)
    out = pd.Series(np.nan, index=s.index, dtype=float)
    arr = v.values
    for i in range(len(arr)):
        lo = max(0, i - window + 1)
        hist = arr[lo:i + 1]
        hist = hist[~np.isnan(hist)]
        if len(hist) < minp or np.isnan(arr[i]):
            continue
        out.iloc[i] = float(np.mean(hist <= arr[i]))
    return out


def event_study(df, score_col, jump_ret_col="xau_ret", n_jumps=15,
                ascending=False):
    """Score percentile in the 5 days before each of the n largest jumps."""
    s = df[jump_ret_col]
    jumps = s.nsmallest(n_jumps) if ascending else s.nlargest(n_jumps)
    rows = []
    idx = df.index
    pos = {d: i for i, d in enumerate(idx)}
    pct = df["_score_pct"]
    for jdate, jret in jumps.items():
        i = pos[jdate]
        pre = idx[max(0, i - 5):i]
        pre_pct = pct.loc[pre].dropna()
        rows.append({
            "jump_date": str(jdate.date()),
            "jump_ret": round(float(jret), 4),
            "pre5_mean_pct": round(float(pre_pct.mean()), 3)
            if len(pre_pct) else None,
            "pre5_max_pct": round(float(pre_pct.max()), 3)
            if len(pre_pct) else None,
            "pre5_days_ge_90": int((pre_pct >= 0.90).sum())
            if len(pre_pct) else 0,
            "pre5_n": int(len(pre_pct)),
        })
    summ = pd.DataFrame(rows)
    any90 = float((summ["pre5_max_pct"] >= 0.90).mean()) if len(summ) else None
    return {
        "n_jumps": int(len(summ)),
        "jumps": rows,
        "share_with_pre5_max_pct_ge_90": round(any90, 3)
        if any90 is not None else None,
        "mean_pre5_max_pct": round(float(summ["pre5_max_pct"].mean()), 3)
        if len(summ) else None,
        "mean_pre5_mean_pct": round(float(summ["pre5_mean_pct"].mean()), 3)
        if len(summ) else None,
    }


def lr_walk_contribs(df, feature_cols, label_col):
    """Re-run the LR leg of walk_forward, keeping fitted pipelines.

    Returns (contrib, coef_stats):
      contrib     : DataFrame indexed like df with top_pos/top_neg =
                    comma-joined top-3 |log-odds contribution| feature
                    names per day (exact additive LR contributions on the
                    standardized scale: x_std * coef).
      coef_stats  : {feature: {"mean_abs":..,"mean":..,"n":..}} across
                    monthly refits — the report's importance table.
    Same monthly walk-forward discipline as walk_forward(); used for the
    primary combos so jump_hazard.csv carries real contributions, not
    z-score proxies.
    """
    months = pd.Series(df.index).dt.to_period("M").unique()
    pos = df.index
    top_pos = pd.Series("", index=df.index, dtype=object)
    top_neg = pd.Series("", index=df.index, dtype=object)
    coef_acc = {}
    n_models = 0
    for month in months:
        month_mask = (pd.Series(pos).dt.to_period("M") == month).values
        if not month_mask.any():
            continue
        test_idx = np.where(month_mask)[0]
        first_test = test_idx[0]
        train_idx = np.arange(max(0, first_test - TRAIN_DAYS),
                              first_test)[-TRAIN_DAYS:]
        if len(train_idx) < MIN_TRAIN_DAYS:
            continue
        ytr_all = df[label_col].iloc[train_idx].values
        ok = ~np.isnan(ytr_all)
        if ok.sum() < MIN_TRAIN_DAYS or np.nansum(ytr_all) < MIN_POS:
            continue
        Xtr_df = df[feature_cols].iloc[train_idx][ok]
        ytr = ytr_all[ok]
        keep = Xtr_df.columns[Xtr_df.notna().any()]
        if len(keep) < 3:
            continue
        Xtr = Xtr_df[keep].values
        Xte_df = df[feature_cols].iloc[test_idx]
        try:
            model = make_pipeline(
                SimpleImputer(strategy="median"),
                StandardScaler(),
                LogisticRegression(C=0.5, max_iter=3000))
            model.fit(Xtr, ytr)
        except Exception as e:  # noqa: BLE001
            print(f"  WARN contrib-fit {month}: {e}", file=sys.stderr)
            continue
        n_models += 1
        lr = model.named_steps["logisticregression"]
        imp = model.named_steps["simpleimputer"]
        sc = model.named_steps["standardscaler"]
        # `keep` cols all have >=1 observation in Xtr, so the imputer drops
        # nothing and coef_ aligns 1:1 with keep.
        coef = lr.coef_[0]
        if len(keep) != len(coef):
            print(f"  WARN coef/feature mismatch {month}", file=sys.stderr)
            continue
        for c, b in zip(keep, coef):
            a = coef_acc.setdefault(c, {"abs": [], "raw": []})
            a["abs"].append(abs(float(b)))
            a["raw"].append(float(b))
        # per-day contributions on all test rows (incl. label-NaN tail)
        vidx = test_idx
        Xv = Xte_df[keep]
        try:
            Xs = sc.transform(imp.transform(Xv.values))
            contrib = Xs * coef
            cols = np.asarray(list(keep), dtype=object)
            for row_i, crow in zip(vidx, contrib):
                order = np.argsort(-np.abs(crow))
                posn = [cols[i] for i in order if crow[i] > 0][:3]
                negn = [cols[i] for i in order if crow[i] < 0][:3]
                top_pos.iloc[row_i] = ",".join(posn)
                top_neg.iloc[row_i] = ",".join(negn)
        except Exception as e:  # noqa: BLE001
            print(f"  WARN contrib-transform {month}: {e}", file=sys.stderr)
    coef_stats = {
        c: {"mean_abs_coef": round(float(np.mean(v["abs"])), 4),
            "mean_coef": round(float(np.mean(v["raw"])), 4),
            "pos_months": int(sum(1 for x in v["raw"] if x > 0)),
            "n_months": len(v["raw"])}
        for c, v in coef_acc.items()
    }
    coef_stats = dict(sorted(coef_stats.items(),
                             key=lambda kv: -kv[1]["mean_abs_coef"]))
    contrib = pd.DataFrame({"top_pos": top_pos, "top_neg": top_neg})
    return contrib, {"n_monthly_models": n_models, "features": coef_stats}


def base_rates(df):
    out = {}
    r = df["xau_ret"]
    for h in HORIZONS:
        for kind in ("up", "dn", "abs2"):
            col = f"y_{kind}_h{h}"
            d = df[[col]].dropna()
            out[f"{kind}_h{h}"] = {
                "n": int(len(d)),
                "base_rate": round(float(d[col].mean()), 5),
                "n_events": int(d[col].sum()),
            }
    return out


# -------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(DATA))
    ap.add_argument("--skip-fred", action="store_true")
    ap.add_argument("--refresh-fred", action="store_true")
    ap.add_argument("--sets", default="A_gold_local,B_credit_fred,AB_combined")
    ap.add_argument("--models", default="lr,hgb")
    ap.add_argument("--label", default="up", choices=["up", "dn", "abs2"])
    args = ap.parse_args()
    LABEL = args.label

    data = Path(args.data)
    sets = [s.strip() for s in args.sets.split(",") if s.strip()]
    models = [m.strip() for m in args.models.split(",") if m.strip()]

    print(f"[jump_hazard] data={data}")
    df = load_xau_returns(data)
    print(f"  xau returns: {len(df)} days "
          f"{df.index.min().date()}..{df.index.max().date()}")
    df["thb_ret"] = load_thb_returns(data, df.index)
    df = df.join(load_cot_pctile(data, df.index))
    df = df.join(load_sentiment(data, df.index))
    df = df.join(load_gld_basis(data, df.index))

    # ---- phase-1 engineered features (all causal/trailing) ----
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

    # ---- phase-2 FRED features ----
    fred_df = pd.DataFrame(index=df.index)
    if not args.skip_fred:
        print("  fetching FRED credit-stress series...")
        fred_df = load_fred_features(data, df.index,
                                     refresh=args.refresh_fred)
        print(f"  fred features: {fred_df.shape[1]} cols, "
              f"non-null frac "
              f"{fred_df.notna().mean().mean():.2f}")
    df = df.join(fred_df)

    # ---- kNN anomaly distance (PIT, monthly walk-forward) ----
    print("  computing kNN anomaly distance (monthly walk-forward)...")
    months_all = pd.Series(df.index).dt.to_period("M").unique()
    # only need it for months that will be predicted; compute for all
    df["knn_dist_pct"] = knn_dist_percentile(df, months_all)
    print(f"  knn_dist_pct coverage: {df['knn_dist_pct'].notna().mean():.2f}")

    # ---- labels ----
    df = df.join(add_labels(df))

    report = {
        "generated_at": str(pd.Timestamp.now()),
        "data_span": [str(df.index.min().date()), str(df.index.max().date())],
        "n_days": int(len(df)),
        "params": {"label": LABEL, "train_days": TRAIN_DAYS,
                   "min_train_days": MIN_TRAIN_DAYS,
                   "min_pos": MIN_POS, "up_jump": UP_JUMP,
                   "knn_window": KNN_WINDOW, "knn_k": KNN_K},
        "base_rates": base_rates(df),
        "models": {},
    }

    all_preds = {}
    oos = df.copy()
    for sname in sets:
        fcols = [c for c in FEATURE_SETS[sname]
                 if c in df.columns]
        missing = [c for c in FEATURE_SETS[sname] if c not in df.columns]
        if missing:
            print(f"  set {sname}: MISSING cols {missing}")
        for h in HORIZONS:
            ycol = f"y_{LABEL}_h{h}"
            for mk in models:
                key = f"{sname}|h{h}|{mk}"
                ckpt = (data /
                        f"jump_hazard_preds_{LABEL}_{sname}_h{h}_{mk}.csv")
                if ckpt.exists():
                    p_old = pd.read_csv(ckpt, parse_dates=["date"]
                                        ).set_index("date").iloc[:, 0]
                    p_old.index = pd.DatetimeIndex(p_old.index)
                    if len(p_old):
                        # incremental: refit only from the month of the
                        # first uncovered day onward (deterministic refit)
                        redo = (p_old.index.max()
                                + pd.Timedelta(days=1)).to_period("M")
                        cutoff = redo.start_time
                        p_new, _ = walk_forward(df, fcols, h, mk, ycol,
                                                from_month=redo)
                        p = pd.concat(
                            [p_old[p_old.index < cutoff],
                             p_new.dropna()]).sort_index()
                        print(f"  [ckpt+] {key}: {len(p_old)} old + "
                              f"{int(p_new.notna().sum())} new preds")
                    else:
                        p, _ = walk_forward(df, fcols, h, mk, ycol)
                        print(f"  [ckpt] {key}: empty ckpt, full refit")
                else:
                    print(f"  fitting {key} ({len(fcols)} feats)...")
                    p, _ = walk_forward(df, fcols, h, mk, ycol)
                pdf = pd.DataFrame({"date": p.index, "p": p.values})
                pdf.to_csv(ckpt, index=False)
                pc = f"p_{sname}_h{h}_{mk}"
                oos[pc] = p
                all_preds[key] = p
                d = pd.DataFrame({pc: p, "y": df[ycol]})
                report["models"][key] = {
                    "n_oos": int(d[pc].notna().sum()),
                    "lift": decile_lift(d.rename(columns={pc: "p", "y": "y"}),
                                        "p", "y"),
                    "brier": brier(d.rename(columns={pc: "p", "y": "y"}),
                                   "p", "y"),
                }

    # ---- primary score choice: best top-decile lift among combos ----
    # (disclosed selection; both models reported regardless)
    best = {}
    for h in HORIZONS:
        cands = []
        for sname in sets:
            for mk in models:
                key = f"{sname}|h{h}|{mk}"
                lt = report["models"][key]["lift"]
                if lt and lt.get("lift_x_top_decile") is not None:
                    cands.append((lt["lift_x_top_decile"], key))
        best[h] = max(cands)[1] if cands else None
        print(f"  primary h{h}: {best[h]}")

    # Sticky primary for the accumulating daily series: once a report
    # exists, keep its primary_choice so jump_hazard_{label}.csv does not
    # silently swap model definitions mid-series (all combos are still
    # reported; model_h* columns record the choice per run).
    report_path = data / f"jump_hazard_report_{LABEL}.json"
    if report_path.exists():
        try:
            prev = json.loads(report_path.read_text())
            for h in HORIZONS:
                prev_key = (prev.get("primary_choice") or {}).get(f"h{h}")
                if prev_key and prev_key in report["models"]:
                    if best[h] != prev_key:
                        print(f"  sticky primary h{h}: keep {prev_key} "
                              f"(computed best was {best[h]})")
                    best[h] = prev_key
        except Exception as e:  # noqa: BLE001
            print(f"  WARN sticky-primary load failed: {e}",
                  file=sys.stderr)

    # ---- jump_hazard_{label}.csv ----
    out = pd.DataFrame(index=df.index)
    out["xau_ret"] = df["xau_ret"]
    for h in HORIZONS:
        if best[h]:
            # key format: set|h<h>|<model>
            parts = best[h].split("|")
            pcol = f"p_{parts[0]}_h{parts[1][1:]}_{parts[2]}"
            out[f"p_{LABEL}_h{h}"] = oos[pcol]
            out[f"score_h{h}"] = trailing_pct(out[f"p_{LABEL}_h{h}"])
            out[f"model_h{h}"] = best[h]
    # top-feature contributions: exact additive LR contributions from the
    # primary combo's monthly walk-forward refits (per horizon).
    report["feature_importance"] = {}
    contrib_note = []
    for h in HORIZONS:
        key = best[h]
        if not key:
            continue
        sname, _, mk = key.split("|")
        if mk != "lr":
            contrib_note.append(
                f"h{h}: primary {key} is not LR — no additive contributions")
            continue
        fcols = [c for c in FEATURE_SETS[sname] if c in df.columns]
        contrib, stats = lr_walk_contribs(df, fcols, f"y_{LABEL}_h{h}")
        out[f"top_pos_h{h}"] = contrib["top_pos"]
        out[f"top_neg_h{h}"] = contrib["top_neg"]
        report["feature_importance"][key] = stats
        contrib_note.append(
            f"h{h}: {key} — {stats['n_monthly_models']} monthly LR refits")
    if contrib_note:
        out.attrs["contrib_note"] = "; ".join(contrib_note)

    out.to_csv(data / f"jump_hazard_{LABEL}.csv")
    print(f"  wrote {data / f'jump_hazard_{LABEL}.csv'} ({len(out)} rows)")

    # ---- event study on primary score ----
    event = {}
    for h in HORIZONS:
        if f"score_h{h}" in out.columns:
            d = out.copy()
            d["_score_pct"] = d[f"score_h{h}"]
            if LABEL == "abs2":
                # abs2 jumps are the largest |r| days, not signed returns
                d["_jump_ret"] = d["xau_ret"].abs()
                event[f"h{h}"] = event_study(d, "_score_pct",
                                             jump_ret_col="_jump_ret")
            else:
                event[f"h{h}"] = event_study(
                    d, "_score_pct", ascending=(LABEL == "dn"))
    report["event_study"] = event
    report["primary_choice"] = {f"h{h}": best[h] for h in HORIZONS}
    report["contrib_note"] = contrib_note

    # baseline context for event study: share of ALL oos days whose
    # trailing-5d window contains a >=0.90 score day
    for h in HORIZONS:
        sc = f"score_h{h}"
        if sc in out.columns:
            s = out[sc]
            hit = (s >= 0.90).astype(float)
            any5 = hit[::-1].rolling(5).max()[::-1].shift(-1)  # next? no:
            # we want: for day t, any of t-5..t-1 >=0.9 -> rolling on past
            any5 = hit.rolling(5).max().shift(1)
            report.setdefault("event_study_baseline", {})[f"h{h}"] = {
                "share_days_score_ge90": round(float(hit.mean()), 4),
                "share_days_any_prev5_ge90": round(
                    float(any5.mean()), 4),
            }

    report_path.write_text(json.dumps(report, indent=2, default=str))
    print(f"  wrote {report_path}")

    # ---- console digest ----
    print("\n=== base rates ===")
    for k, v in report["base_rates"].items():
        print(f"  {k}: {v['base_rate']} ({v['n_events']}/{v['n']})")
    print("\n=== lift (top-decile) ===")
    for key, m in report["models"].items():
        lt = m["lift"]
        br = m["brier"]
        if lt:
            print(f"  {key}: top-decile lift={lt['lift_x_top_decile']} "
                  f"rate={lt['top_decile'].get('event_rate')} "
                  f"base={lt['base_rate']} n={lt['n_oos']} "
                  f"brier={br['brier_model'] if br else '-'}")


if __name__ == "__main__":
    main()
