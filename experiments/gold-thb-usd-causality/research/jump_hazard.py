"""Gold jump-hazard model — predictive-maintenance-style rare-event score.

Card: gold-lab-jump-hazard (OPS-2300). Framing: hazard, not timing —
estimate P(an up-jump occurs within h days | current state). Success =
precision@top-decile lift vs base rate + calibration (Brier), NOT Sharpe.

Labels on XAU daily log returns (xau_usd_spliced 1991+ under the live
xau_usd.csv GC=F tail, OPS-2298); --label picks which family is modeled (up/dn/abs2):
  up-jump primary : r > +2.5%
  variants        : down-jump r < -2.5%, top-2% |r| (descriptive base rates)
Horizons h in {1,5}: y_h(t) = 1{max(r[t+1..t+h]) > thr}.
All three label families are always computed (add_labels/base_rates);
--label only selects which one the walk-forward models and which output
files are written, so up/dn/abs2 hazard CSVs coexist.

--leg {usd,thb} (gold-jump-hazard-thb-leg, OPS-2340) picks the price
leg the labels/features are computed on:
  usd (default): master = data/xau_usd_spliced.csv (1991+, Perth
    spot -> GC=F) spliced under the live data/xau_usd.csv GC=F tail
    (same merge discipline as the THB leg), thb_ret from the merged
    USDTHB series — output filenames unchanged (no suffix).
  thb          : master = inner-join of data/xau_usd_spliced.csv
    (1991+, GC=F after 2000-08) and the merged USDTHB series —
    usd_thb_extended.csv (FRED DEXTHUS 1991-06..2003-11 + THB=X,
    reaches the 1997 baht crisis) or usd_thb_x_full.csv for history,
    spliced under the daily-refreshed usd_thb.csv live tail —
    -> xau_thb = xau*thb on THB-per-oz-gold terms.
    Label target = xaut_ret (log returns of XAU/THB); recon showed
    +20% more h5 up-jump events than the USD leg on the overlap
    window. Adds baht-stress features (extended USDTHB vol/momentum
    + thb_dd52 drawdown-from-high) and xaut_* engineered features;
    B_credit_fred is identical so credit-leg transfer is directly
    comparable. Output files are suffixed thb_: jump_hazard_thb_{label}.csv,
    jump_hazard_report_thb_{label}.json,
    jump_hazard_preds_thb_{label}_*.csv.

--thai-macro (OPS-2684, thb leg only) adds Thai-side macro features —
BOT policy rate (MPC decision step series), US-TH policy differential
(EFFR - BOT), Thai 10y GSB yield (BTWS rid223 monthly), SET foreign
flow (monthly net_int/mom3/fz12/fz24, pub-lagged) — as variant sets
AB_thb_combined_thaim (all) and AB_thb_combined_thaim_rate (rates
only, flow ablation). Same --tag isolation as --macro.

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
Plus EVT-GPD vol-conditioned tail scorer (OPS-2405): univariate,
feature-set-independent, GPD on vol-standardized residuals — the
OPS-2302 bake-off winner; reported as pseudo-combo EVT|h{h}|evt and
eligible for primary. Output CSV also carries p_evt_h*, score_evt_h*,
score_ens_h* (mean of primary+evt trailing percentiles), and
streak_{,evt_,ens_}h* — consecutive days each score stayed >=0.90
(the persistence signal a saturated percentile cannot express).
Empirical-CDF scorer (OPS-2437 Phase A, 2026-12-15): same residual
construction, empirical exceedance freq over ALL train residuals —
resolves jump thresholds below the GPD's ~top-5% floor; output adds
p_emp_h*, score_emp_h*, streak_emp_h* and score_ens3_h* (3-way
percentile mean; score_ens stays the 2-way series). Mid-tier emp
columns (OPS-2437 Phase B): p_emp_t{010,015}_h*, score_/streak_ same
pattern at fixed 1.0%/1.5% thresholds — magnitude resolution below
the 2.5% tail; single-model, no ensemble.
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
                                evt/emp/ext score+streak columns,
                                score_ens/ens3/ensx ensembles,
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
    .venv/bin/python research/jump_hazard.py --leg thb       # THB leg
    .venv/bin/python research/jump_hazard.py --skip-fred     # phase 1 only
    .venv/bin/python research/jump_hazard.py --refresh-fred  # refetch FRED
    .venv/bin/python research/jump_hazard.py --macro --tag dxy \
        --sets AB_combined,AB_combined_dxy,AB_combined_dxy_us10y
        # OPS-2426 H-C follow-on: DXY/US10Y feature variant; --tag keeps
        # all outputs/ckpts off the production jump_hazard_* series
    .venv/bin/python research/jump_hazard.py --leg thb --label up \
        --thai-macro --tag thaim --sets AB_thb_combined_thaim
        # OPS-2684: Thai-side macro variant (BOT policy rate, US-TH
        # policy diff, Thai 10y GSB yield, SET foreign flow); same
        # --tag isolation discipline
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
from scipy import stats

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
# EVT-GPD vol-conditioned tail scorer (OPS-2405, bake-off lane-A winner)
EVT_Q = 0.95          # residual-tail quantile for the GPD threshold
EVT_MIN_OBS = 200     # min finite train residuals to attempt a fit
EVT_MIN_EXCESS = 30   # min excesses above u_e for a stable GPD fit
# Empirical-CDF magnitude tiers (OPS-2437 Phase B): fixed thresholds
# below the 2.5% production tail. Evidence: top-decile lift 1.5-2.9 at
# 1.0-1.5% surviving era splits; emp beat every feature model (LR/HGB)
# at every tier on both legs. thr 0.5% failed the era-split gate.
EMP_MID_TIERS = (0.01, 0.015)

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
PHASE1_THB_FEATURES = [
    # XAU/THB (THB per oz gold) local dynamics — the label target leg
    "xaut_rv5", "xaut_rv20", "xaut_rv60", "xaut_vov", "xaut_rv_ratio",
    "xaut_mom5", "xaut_mom20",
    # USD-gold component still drives the THB-leg price
    "xau_rv20", "xau_mom5",
    # baht leg: USDTHB vol/momentum + depreciation depth (thb_dd52)
    "thb_rv5", "thb_rv20", "thb_rv60", "thb_rv_ratio",
    "thb_mom5", "thb_mom20", "thb_dd52",
    # shared aux features (same PIT conventions as the USD leg)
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
    "usd": {
        "A_gold_local": PHASE1_FEATURES,
        "B_credit_fred": PHASE2_FEATURES,
        "AB_combined": PHASE1_FEATURES + PHASE2_FEATURES,
    },
    "thb": {
        "A_thb_local": PHASE1_THB_FEATURES,
        "B_credit_fred": PHASE2_FEATURES,
        "AB_thb_combined": PHASE1_THB_FEATURES + PHASE2_FEATURES,
    },
}

# ---- phase-3 macro-index features (OPS-2426 H-C follow-on) ----
# Global index/macro daily bars ingested by live/fetch_global_indexes.py
# into data/{dxy,us10y,...}.csv (date,close). --macro loads these as
# causal features and injects AB_*_dxy / AB_*_dxy_us10y variant sets so
# the research question "does DXY improve the lab's hazard metrics" is
# answered against the unchanged AB_combined baseline. Variant outputs
# are kept off the production series via --tag.
MACRO_INDEX_FILES = {
    # prefix -> (file, kind): kind "price" = pct_change returns;
    # "yield" = level diff (^TNX went negative in 2020 — pct_change
    # across a sign flip is meaningless).
    "dxy": ("dxy.csv", "price"),      # ICE US Dollar Index (DX-Y.NYB)
    "us10y": ("us10y.csv", "yield"),  # US 10Y Treasury yield ^TNX
}

# ---- phase-4 Thai-side macro features (--thai-macro, thb leg only) ----
# Card gold-thb-usd-thb-leg-hazard-model-lacks-ee74b8 (OPS-2684): the
# thb leg had no Thai-side macro — the 2026-08-21->12-18 USD/THB +4.65%
# leg (Fed hiking vs BOT pinned at 1.00% + >17B THB SET outflows +
# MSCI EM -14.6%) was invisible to the feature set. Sources:
#   bot_rate        BOT policy rate, MPC decision-date step series
#                   (data/bot_policy_rate.csv <- live/fetch_bot_macro.py
#                   --only policy, bot.or.th policy-interest-rate XLSX;
#                   complete history 2000-05-23->, knowable on decision
#                   day ~14:00 ICT -> no availability lag)
#   us_th_diff      EFFR (fred_effr_raw, +1d FRED lag already applied)
#                   minus bot_rate — the carry/policy-gap driver
#   th10y           Thai 10y GSB yield, BTWS rid223 monthly (row_label
#                   '10 years' in data/bot_interest_rates_monthly.csv;
#                   table currently ends 2025-07 — ~17mo stale, ffill
#                   carries last published value; +4mo availability lag
#                   per the collector's publication-lag convention)
#   setflow_*       monthly SET foreign buy/sell (data/set-foreign-trade.csv,
#                   1995-01->), flow_study.py defs: net_int, mom3,
#                   fz12/fz24 z-scores; month-t flow usable from month
#                   t+2 (pub-lag convention of set_foreign_flow_index.py)
THAI_MACRO_FEATURES = [
    "bot_rate", "bot_rate_d126",
    "us_th_diff", "us_th_diff_d20",
    "th10y", "th10y_d63",
    "setflow_net_int", "setflow_fz12", "setflow_fz24", "setflow_mom3",
]
THAI_MACRO_RATE_FEATURES = [
    "bot_rate", "bot_rate_d126",
    "us_th_diff", "us_th_diff_d20",
    "th10y", "th10y_d63",
]
BOT_MONTHLY_AVAIL_LAG_M = 4   # BTWS rid223 ~4mo publication lag
SETFLOW_AVAIL_LAG_M = 2       # monthly flow knowable ~end of t+1


def thai_macro_feature_sets(fsets):
    """Variant feature sets for --thai-macro: AB baseline + Thai macro.

    Adds {base}_thaim (all Thai features) and {base}_thaim_rate
    (rates/yields only — SET-flow ablation). Returns a new dict; the
    module-level FEATURE_SETS is never mutated.
    """
    base_name = next(k for k in fsets if k.startswith("AB"))
    base = fsets[base_name]
    out = dict(fsets)
    out[f"{base_name}_thaim"] = base + THAI_MACRO_FEATURES
    out[f"{base_name}_thaim_rate"] = base + THAI_MACRO_RATE_FEATURES
    return out


def load_bot_rate_daily(data, index):
    """BOT policy rate (%) as a daily step series (PIT, no lag).

    data/bot_policy_rate.csv — decision-date rows from the BOT
    policy-interest-rate XLSX (harvested by live/fetch_bot_macro.py
    --only policy). The rate decided on day t is announced ~14:00 ICT
    and knowable at that day's close -> ffilled directly onto the
    index. Missing file -> empty frame (features drop out, same
    convention as the other optional loaders).
    """
    p = data / "bot_policy_rate.csv"
    if not p.exists():
        return pd.DataFrame(index=index)
    s = (pd.read_csv(p, parse_dates=["date"])
         .sort_values("date").drop_duplicates("date")
         .set_index("date")["policy_rate_pct"].astype(float))
    return s.reindex(index, method="ffill").to_frame("bot_rate")


def load_bot_monthly_yield(data, index, row_label="10 years",
                           prefix="th10y"):
    """Thai GSB yield level from BTWS rid223 monthly table.

    data/bot_interest_rates_monthly.csv (period,row_no,row_label,
    subcol,value) — '10 years' is unique per period inside the
    'T-Bill & Government Bond Yield' block (row_no 36-58). Month-m
    value becomes usable at month m+BOT_MONTHLY_AVAIL_LAG_M (the
    table's documented ~4mo publication lag; it is currently ~17mo
    stale — ends 2025-07 — so recent dates simply ffill the last
    published value, never lookahead).
    """
    p = data / "bot_interest_rates_monthly.csv"
    if not p.exists():
        return pd.DataFrame(index=index)
    df = pd.read_csv(p)
    df = df[df["row_label"].str.strip() == row_label]
    if not len(df):
        return pd.DataFrame(index=index)
    df["ts"] = pd.to_datetime(df["period"] + "-01")
    df["val"] = pd.to_numeric(df["value"], errors="coerce")
    s = (df.dropna(subset=["val"]).sort_values("ts")
         .drop_duplicates("ts").set_index("ts")["val"])
    s.index = s.index + pd.DateOffset(months=BOT_MONTHLY_AVAIL_LAG_M)
    lvl = s.reindex(index, method="ffill")
    out = pd.DataFrame(index=index)
    out[prefix] = lvl
    out[f"{prefix}_d63"] = lvl - lvl.shift(63)
    return out


def load_set_flow_features(data, index):
    """Monthly SET foreign-flow features, flow_study.py conventions.

    data/set-foreign-trade.csv — set_buy_mbath/set_sell_mbath (M THB),
    monthly 1995-01->. net_int = (buy-sell)/(buy+sell); mom3 = 3m sum;
    fz12/fz24 = z-score of net_int vs trailing 12/24m (min_periods half,
    std ddof=1) — identical defs to research/flow_study.py and
    set_foreign_flow_index.py. PIT: month-t flow publishes ~weeks into
    t+1, usable from month t+2 (pub-lag convention) -> the monthly
    feature index is shifted +SETFLOW_AVAIL_LAG_M months before ffill.
    """
    p = data / "set-foreign-trade.csv"
    if not p.exists():
        return pd.DataFrame(index=index)
    df = (pd.read_csv(p, parse_dates=["date"])
          .sort_values("date").drop_duplicates("date")
          .set_index("date"))
    buy = pd.to_numeric(df["set_buy_mbath"], errors="coerce")
    sell = pd.to_numeric(df["set_sell_mbath"], errors="coerce")
    f = pd.DataFrame(index=df.index)
    f["net_mbath"] = buy - sell
    f["gross_mbath"] = buy + sell
    f["net_int"] = f["net_mbath"] / f["gross_mbath"]
    f["mom3"] = f["net_int"].rolling(3, min_periods=3).sum()
    for w in (12, 24):
        mu = f["net_int"].rolling(
            w, min_periods=max(6, w // 2)).mean()
        sd = f["net_int"].rolling(
            w, min_periods=max(6, w // 2)).std(ddof=1)
        f[f"fz{w}"] = (f["net_int"] - mu) / sd
    feats = f[["net_int", "mom3", "fz12", "fz24"]].dropna(
        subset=["net_int"])
    feats.index = feats.index + pd.DateOffset(
        months=SETFLOW_AVAIL_LAG_M)
    out = feats.rename(columns={
        "net_int": "setflow_net_int", "mom3": "setflow_mom3",
        "fz12": "setflow_fz12", "fz24": "setflow_fz24"})
    return out.reindex(index, method="ffill")


def load_thai_macro_features(data, index, effr=None):
    """All --thai-macro feature columns for the thb leg.

    effr = the already-joined fred_effr_raw daily series (EFFR, +1d
    FRED availability lag applied by load_fred_features); when absent
    the us_th_diff columns are simply not emitted.
    """
    out = pd.DataFrame(index=index)
    bot = load_bot_rate_daily(data, index)
    for c in bot.columns:
        out[c] = bot[c]
    if "bot_rate" in out.columns:
        out["bot_rate_d126"] = out["bot_rate"] - out["bot_rate"].shift(126)
    th = load_bot_monthly_yield(data, index)
    for c in th.columns:
        out[c] = th[c]
    if effr is not None and "bot_rate" in out.columns:
        e = effr.reindex(index, method="ffill")
        diff = e - out["bot_rate"]
        out["us_th_diff"] = diff
        out["us_th_diff_d20"] = diff - diff.shift(20)
    flow = load_set_flow_features(data, index)
    for c in flow.columns:
        out[c] = flow[c]
    return out


def load_index_features(data, index, prefix, fname, kind="price"):
    """Causal features from a date,close index file, ffilled on `index`.

    ret = daily pct change (price) or level diff (yield); rv5/rv20 =
    rolling std, mom5/mom20 = rolling sum, chg20 = 20d change. All
    trailing-only. Missing file -> empty frame (features dropped by
    the `in df.columns` filter, same convention as optional loaders).
    """
    p = data / fname
    if not p.exists():
        return pd.DataFrame(index=index)
    s = (pd.read_csv(p, parse_dates=["date"])
         .sort_values("date").dropna(subset=["close"])
         .drop_duplicates("date").set_index("date")["close"]
         .astype(float))
    s = s[~s.index.duplicated(keep="last")]
    lvl = s.reindex(index, method="ffill")
    if kind == "yield":
        ret = lvl.diff()
        chg20 = lvl - lvl.shift(20)
    else:
        ret = lvl.pct_change()
        chg20 = lvl.pct_change(20)
    out = pd.DataFrame(index=index)
    for w in (5, 20):
        out[f"{prefix}_rv{w}"] = ret.rolling(w, min_periods=max(2, w // 2)).std()
        out[f"{prefix}_mom{w}"] = ret.rolling(w, min_periods=max(1, w // 4)).sum()
    out[f"{prefix}_chg20"] = chg20
    return out


def macro_feature_sets(fsets):
    """Variant feature sets for --macro: AB baseline + dxy (+us10y).

    Returns a new dict; the module-level FEATURE_SETS is never mutated,
    so production runs (no --macro) are bit-identical.
    """
    base_name = next(k for k in fsets if k.startswith("AB"))
    base = fsets[base_name]
    out = dict(fsets)
    out[f"{base_name}_dxy"] = base + [
        f"dxy_{f}" for f in ("rv5", "rv20", "mom5", "mom20", "chg20")]
    out[f"{base_name}_dxy_us10y"] = out[f"{base_name}_dxy"] + [
        f"us10y_{f}" for f in ("rv5", "rv20", "mom5", "mom20", "chg20")]
    return out


# ---------------------------------------------------------------- loaders
def load_xau_close(data):
    """XAU/USD close, max history, live tail guaranteed fresh.

    xau_usd_spliced.csv (Perth spot 1991-06..2000-08 + GC=F after —
    static snapshot) carries the deep history; xau_usd.csv (GC=F,
    2011-06+, daily-refreshed by collect.py) wins on overlap so the
    splice's frozen tail can never stall the series. Falls back to
    xau_usd.csv alone when the splice is absent.
    """
    parts = []
    spliced = data / "xau_usd_spliced.csv"
    if spliced.exists():
        parts.append(
            pd.read_csv(spliced, parse_dates=["date"])
            .sort_values("date").drop_duplicates("date")
            .set_index("date")["close"].astype(float))
    live = data / "xau_usd.csv"
    if live.exists():
        parts.append(
            pd.read_csv(live, parse_dates=["date"])
            .sort_values("date").drop_duplicates("date")
            .set_index("date")["close"].astype(float))
    if not parts:
        return None
    s = pd.concat(parts).sort_index()
    return s[~s.index.duplicated(keep="last")]


def load_xau_returns(data):
    """Daily log returns of XAU (35y splice + live GC=F tail). Master index."""
    px = load_xau_close(data)
    if px is None:
        raise SystemExit(f"no xau price file in {data}")
    r = np.log(px).diff()
    return pd.DataFrame({"xau_ret": r}).dropna()


def load_usdthb_close(data):
    """USDTHB close, max available history, live tail guaranteed fresh.

    Splices the deep-history file (usd_thb_extended.csv — FRED DEXTHUS
    1991+ head + THB=X tail snapshot; falls back to usd_thb_x_full.csv)
    with the daily-refreshed usd_thb.csv (collect.py THB=X + FRED hole
    fills) — live rows win on overlap, so the static files' frozen tail
    can never stall the join while usd_thb.csv keeps updating.
    """
    parts = []
    for name in ("usd_thb_extended.csv", "usd_thb_x_full.csv"):
        p = data / name
        if p.exists():
            parts.append(
                pd.read_csv(p, parse_dates=["date"])
                .sort_values("date").drop_duplicates("date")
                .set_index("date")["close"].astype(float))
            break
    live = data / "usd_thb.csv"
    if live.exists():
        parts.append(
            pd.read_csv(live, parse_dates=["date"])
            .sort_values("date").drop_duplicates("date")
            .set_index("date")["close"].astype(float))
    if not parts:
        return None
    s = pd.concat(parts).sort_index()
    return s[~s.index.duplicated(keep="last")]


def load_thb_returns(data, index):
    """USDTHB log returns mapped onto the XAU date index (NaN off-days)."""
    px = load_usdthb_close(data)
    if px is None:
        return pd.Series(np.nan, index=index, name="thb_ret")
    r = np.log(px).diff().rename("thb_ret")
    return r.reindex(index)


def load_thb_leg(data):
    """THB-leg master frame (OPS-2340): XAU/THB = xau * usdthb.

    Inner-joins load_xau_close() (xau_usd_spliced.csv 1991+ spliced
    under the live xau_usd.csv GC=F tail, 2000-08-30 seam) and
    load_usdthb_close() — deep history (usd_thb_extended.csv
    FRED DEXTHUS 1991+ head, or usd_thb_x_full.csv fallback) spliced
    under the live usd_thb.csv tail — on date.
      xau_ret  USD-gold log returns (feature leg)
      xaut_ret XAU/THB log returns — the --leg thb label target
      thb_ret  USDTHB log returns
      thb_px   USDTHB close (level, for drawdown features)
    """
    xau = load_xau_close(data)
    thb = load_usdthb_close(data)
    if thb is None or xau is None:
        raise SystemExit(
            f"--leg thb needs a XAU series (xau_usd_spliced.csv + "
            f"xau_usd.csv live tail) and a USDTHB series "
            f"(usd_thb_extended.csv/usd_thb_x_full.csv + usd_thb.csv) "
            f"in {data}")
    j = pd.concat([xau.rename("x"), thb.rename("t")], axis=1,
                  sort=True).dropna()
    xaut = j["x"] * j["t"]
    df = pd.DataFrame(index=j.index)
    df["xau_ret"] = np.log(j["x"]).diff()
    df["xaut_ret"] = np.log(xaut).diff()
    df["thb_ret"] = np.log(j["t"]).diff()
    df["thb_px"] = j["t"]
    return df.dropna(subset=["xaut_ret"])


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


GLD_AVAIL_LAG_D = 1  # WGC holdings dated T publish ~T+1 business day


def load_gld_basis(data, index):
    """GLD premium/discount vs NAV + 5d tonnage change (collect_gld.py).

    gld_flows.csv `date` is the provider's trade date; the WGC workbook
    publishes ~1 business day later, so availability is shifted +1d
    (PIT audit AUD-0139 — removes ~1d lookahead on gld_premium)."""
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
        "gld_premium": prem,
        "gld_tonnes_chg5": chg5,
    })
    out.index = out.index + pd.Timedelta(days=GLD_AVAIL_LAG_D)
    return out.reindex(index, method="ffill")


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


# FRED observation-date -> first-knowable lag (calendar days, conservative).
# Daily series publish next business day; weekly series (DTWEXBGS, STLFSI4)
# publish ~weekly — obs-date ffill without this is lookahead (AUD-0139).
FRED_AVAIL_LAG_D = {
    "BAMLH0A0HYM2": 1,   # HY OAS
    "BAA10Y": 1,         # Moody's Baa-10y
    "VIXCLS": 1,         # VIX close -> next-day FRED post
    "DFII10": 1,         # 10y TIPS real yield
    "DTWEXBGS": 7,       # broad dollar, weekly
    "SOFR": 1,
    "EFFR": 1,
    "STLFSI4": 7,        # weekly STL Fed stress
}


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
    prefix_lag = {prefix.strip(): FRED_AVAIL_LAG_D.get(sid, 1)
                  for sid, (prefix, _) in FRED_SERIES.items()}
    prefix_lag["sofr_effr"] = 1  # spread of two +1d series stays +1d
    for prefix, s in series.items():
        if not len(s):
            continue
        lvl = s.copy()
        lvl.index = lvl.index + pd.Timedelta(
            days=prefix_lag.get(prefix, 1))
        lvl = lvl.reindex(index, method="ffill")
        out[f"fred_{prefix}"] = lvl
        out[f"fred_{prefix}_d20"] = lvl - lvl.shift(20)
    return pd.DataFrame(out)


# ------------------------------------------------------- kNN anomaly dist
def knn_dist_percentile(df, months_eval, pair=("thb_ret", "xau_ret")):
    """PIT k-NN neighbor-distance percentile per trended_anomaly.py.

    Feature vector = trailing KNN_WINDOW daily returns pairs flattened
    (2*KNN_WINDOW dims; default (thb_ret, xau_ret) — the USD-leg
    convention; --leg thb passes ("thb_ret", "xaut_ret")). For each
    eval month, scaler+kNN are fit on the trailing KNN_LOOKBACK feature
    rows before the month; the test day's distance to its KNN_K-th
    neighbor is expressed as a percentile of the training distances
    (0-1, bounded, regime-relative).
    """
    need = list(pair)
    sub = df[need].dropna()
    if len(sub) < KNN_WINDOW + KNN_K + 30:
        return pd.Series(np.nan, index=df.index, name="knn_dist_pct")
    rets = sub[list(pair)].values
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
def add_labels(df, ret_col="xau_ret"):
    """Forward-looking jump labels; NaN where the horizon is truncated."""
    r = df[ret_col]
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


def gpd_fit(excess):
    """Fit genpareto to positive excesses (floc=0); None if degenerate."""
    excess = np.asarray(excess, dtype=float)
    excess = excess[np.isfinite(excess) & (excess > 0)]
    if len(excess) < EVT_MIN_EXCESS:
        return None
    try:
        c, _loc, scale = stats.genpareto.fit(excess, floc=0)
        return float(c), float(scale)
    except Exception:  # noqa: BLE001
        return None


def evt_walk_forward(df, ret_col, label, horizon, from_month=None):
    """EVT-GPD vol-conditioned tail hazard — OPS-2302 bake-off winner.

    Same monthly walk-forward cadence as walk_forward() but univariate
    (no feature set): per refit month, fit a GPD to the upper tail of
    vol-standardized residuals e = dir*ret/rv20 on the trailing
    TRAIN_DAYS window, then score each test day as
    h * P(one-day residual exceeds thr/rv20). Directions:
      up   : e = +ret/rv20,  thr = +UP_JUMP
      dn   : e = -ret/rv20,  thr = -DOWN_JUMP
      abs2 : e = |ret|/rv20, thr = q98(|ret|) — matches y_abs2 labels
    Predicts every test day incl. label-NaN tail days (daily-score mode).
    Validated: gold 35y h5 lift 4.47, silver 3.59, WTI 5.31, Brent 4.79;
    fails on copper (1.51) — it is a jump-shock detector, not a trend one.
    """
    ret = df[ret_col]
    rv20 = ret.rolling(20).std()
    if label == "abs2":
        thr = float(ret.abs().quantile(0.98))
        e = ret.abs() / (rv20 + 1e-9)
    elif label == "dn":
        thr = float(-DOWN_JUMP)
        e = -ret / (rv20 + 1e-9)
    else:
        thr = UP_JUMP
        e = ret / (rv20 + 1e-9)

    months = pd.Series(df.index).dt.to_period("M").unique()
    if from_month is not None:
        months = [m for m in months if m >= from_month]
    preds = pd.Series(np.nan, index=df.index, dtype=float,
                      name=f"p_evt_h{horizon}")
    pos = df.index
    e_arr = e.values
    rv_arr = rv20.values
    for month in months:
        month_mask = (pd.Series(pos).dt.to_period("M") == month).values
        if not month_mask.any():
            continue
        test_idx = np.where(month_mask)[0]
        first_test = test_idx[0]
        train_idx = np.arange(max(0, first_test - TRAIN_DAYS), first_test)
        train_idx = train_idx[-TRAIN_DAYS:]
        if len(train_idx) < MIN_TRAIN_DAYS:
            continue
        e_tr = e_arr[train_idx]
        e_tr = e_tr[np.isfinite(e_tr)]
        if len(e_tr) < EVT_MIN_OBS:
            continue
        u_e = float(np.quantile(e_tr, EVT_Q))
        fit = gpd_fit(e_tr[e_tr > u_e] - u_e)
        if fit is None:
            continue
        c, sc = fit
        zeta = float(np.mean(e_tr > u_e))
        c_thr = thr / (rv_arr[test_idx] + 1e-9)
        p_day = np.full(len(test_idx), np.nan)
        okv = np.isfinite(c_thr)
        above = okv & (c_thr > u_e)
        p_day[above] = zeta * stats.genpareto.sf(
            c_thr[above] - u_e, c, 0, sc)
        p_day[okv & ~above] = zeta
        preds.iloc[test_idx] = np.clip(horizon * p_day, 0, 1)
    return preds


def emp_walk_forward(df, ret_col, label, horizon, from_month=None,
                     thr_override=None):
    """Empirical-CDF vol-conditioned hazard — OPS-2437 Phase-A winner.

    Same monthly walk-forward cadence and vol-standardized residual
    construction as evt_walk_forward(), but replaces the GPD tail fit
    with the empirical exceedance frequency over ALL train residuals:
      p_day = (count(e_train > thr/rv20) + 1) / (n + 2)
      score  = 1 - (1 - p_day)**h   (exact horizon math, Phase-A form)
    The GPD only resolves thresholds above ~u_e (~top-5% residuals) —
    its scores cap flat below ~1.5-2% jumps. The empirical CDF resolves
    any threshold: Phase A showed lift 1.3-2.4 at thr 1.0-1.5% on both
    legs and parity-or-better vs evt at the 2.5% production tier
    (usd abs: 3.88 vs 2.93). Univariate like evt — no feature set.
    """
    ret = df[ret_col]
    rv20 = ret.rolling(20).std()
    if label == "abs2":
        thr = float(ret.abs().quantile(0.98))
        e = ret.abs() / (rv20 + 1e-9)
    elif label == "dn":
        thr = float(-DOWN_JUMP)
        e = -ret / (rv20 + 1e-9)
    else:
        thr = UP_JUMP
        e = ret / (rv20 + 1e-9)
    if thr_override is not None:
        thr = float(thr_override)

    months = pd.Series(df.index).dt.to_period("M").unique()
    if from_month is not None:
        months = [m for m in months if m >= from_month]
    preds = pd.Series(np.nan, index=df.index, dtype=float,
                      name=f"p_emp_h{horizon}")
    pos = df.index
    e_arr = e.values
    rv_arr = rv20.values
    for month in months:
        month_mask = (pd.Series(pos).dt.to_period("M") == month).values
        if not month_mask.any():
            continue
        test_idx = np.where(month_mask)[0]
        first_test = test_idx[0]
        train_idx = np.arange(max(0, first_test - TRAIN_DAYS),
                              first_test)
        train_idx = train_idx[-TRAIN_DAYS:]
        if len(train_idx) < MIN_TRAIN_DAYS:
            continue
        e_tr = e_arr[train_idx]
        e_tr = e_tr[np.isfinite(e_tr)]
        if len(e_tr) < EVT_MIN_OBS:
            continue
        ets = np.sort(e_tr)
        n = len(ets)
        ct = thr / (rv_arr[test_idx] + 1e-9)
        okv = np.isfinite(ct)
        cnt = n - np.searchsorted(ets, ct, side="right")
        p_day = np.where(okv, (cnt + 1.0) / (n + 2.0), np.nan)
        preds.iloc[test_idx] = 1.0 - (1.0 - p_day) ** horizon
    return preds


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


def hot_streak(s, thr=0.9):
    """Consecutive days with score >= thr (NaN breaks the run, emits NaN).

    score_evt saturates at 1.0 through persistent high-vol regimes, so
    the percentile alone cannot distinguish day-1 of an alarm from
    day-20; the streak is the persistence signal the future alert rule
    (">=0.90 for N consecutive days") actually needs.
    """
    out = pd.Series(np.nan, index=s.index, dtype=float)
    run = 0
    for i, v in enumerate(s.values):
        if not np.isfinite(v):
            run = 0
            continue
        run = run + 1 if v >= thr else 0
        out.iloc[i] = run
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
    ap.add_argument("--models", default="lr,hgb")
    ap.add_argument("--label", default="up", choices=["up", "dn", "abs2"])
    ap.add_argument("--leg", default="usd", choices=["usd", "thb"])
    ap.add_argument("--sets", default=None,
                    help="comma list; default = all sets for --leg")
    ap.add_argument("--macro", action="store_true",
                    help="load dxy/us10y index features and add "
                         "AB_*_dxy / AB_*_dxy_us10y variant sets")
    ap.add_argument("--thai-macro", action="store_true",
                    help="load BOT/SET Thai-side macro features and add "
                         "AB_*_thaim / AB_*_thaim_rate variant sets "
                         "(requires --leg thb)")
    ap.add_argument("--tag", default="",
                    help="suffix appended to all output/ckpt/report "
                         "names — isolates research variants from the "
                         "production jump_hazard_* series")
    args = ap.parse_args()
    LABEL = args.label
    LEG = args.leg
    # output tag: usd leg keeps the OPS-2309 filenames verbatim so the
    # accumulating daily series is undisturbed; thb leg is suffixed.
    # --tag adds a further variant suffix (e.g. up_dxy).
    TAG = LABEL if LEG == "usd" else f"thb_{LABEL}"
    if args.tag:
        TAG = f"{TAG}_{args.tag}"
    RET_COL = "xau_ret" if LEG == "usd" else "xaut_ret"

    data = Path(args.data)
    if args.thai_macro and LEG != "thb":
        raise SystemExit("--thai-macro requires --leg thb")
    fsets = FEATURE_SETS[LEG]
    if args.macro:
        fsets = macro_feature_sets(fsets)
    if args.thai_macro:
        fsets = thai_macro_feature_sets(fsets)
    sets = ([s.strip() for s in args.sets.split(",") if s.strip()]
            if args.sets else list(fsets))
    bad = [s for s in sets if s not in fsets]
    if bad:
        raise SystemExit(
            f"unknown sets for leg {LEG}: {bad} (valid: {list(fsets)})")
    models = [m.strip() for m in args.models.split(",") if m.strip()]

    print(f"[jump_hazard] leg={LEG} label={LABEL} data={data}")
    if LEG == "usd":
        df = load_xau_returns(data)
        df["thb_ret"] = load_thb_returns(data, df.index)
    else:
        df = load_thb_leg(data)
    print(f"  returns: {len(df)} days "
          f"{df.index.min().date()}..{df.index.max().date()}")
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

    if LEG == "thb":
        # XAU/THB engineered features (mirror the xau_* block) +
        # extended baht-leg features. thb_dd52 = USDTHB drawdown from
        # its trailing-52w high (<=0; 0 = baht at cyclical weakness).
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

    # ---- phase-3 macro-index features (--macro research variant) ----
    if args.macro:
        for prefix, (fname, kind) in MACRO_INDEX_FILES.items():
            mdf = load_index_features(data, df.index, prefix, fname, kind)
            df = df.join(mdf)
            cov = df[f"{prefix}_rv20"].notna().mean()
            print(f"  macro {prefix}: {fname} ({kind}) "
                  f"rv20 coverage {cov:.2f}")

    # ---- phase-4 Thai-side macro features (--thai-macro, thb leg) ----
    if args.thai_macro:
        effr = df["fred_effr_raw"] if "fred_effr_raw" in df.columns \
            else None
        tdf = load_thai_macro_features(data, df.index, effr=effr)
        df = df.join(tdf)
        cov = {c: round(float(df[c].notna().mean()), 2)
               for c in tdf.columns}
        print(f"  thai-macro features: {cov}")

    # ---- kNN anomaly distance (PIT, monthly walk-forward) ----
    print("  computing kNN anomaly distance (monthly walk-forward)...")
    months_all = pd.Series(df.index).dt.to_period("M").unique()
    # only need it for months that will be predicted; compute for all
    knn_pair = ("thb_ret", "xau_ret") if LEG == "usd" \
        else ("thb_ret", "xaut_ret")
    df["knn_dist_pct"] = knn_dist_percentile(df, months_all, pair=knn_pair)
    print(f"  knn_dist_pct coverage: {df['knn_dist_pct'].notna().mean():.2f}")

    # ---- labels ----
    df = df.join(add_labels(df, RET_COL))

    report = {
        "generated_at": str(pd.Timestamp.now()),
        "data_span": [str(df.index.min().date()), str(df.index.max().date())],
        "n_days": int(len(df)),
        "params": {"leg": LEG, "label": LABEL, "ret_col": RET_COL,
                   "tag": args.tag, "macro": bool(args.macro),
                   "thai_macro": bool(args.thai_macro),
                   "train_days": TRAIN_DAYS,
                   "min_train_days": MIN_TRAIN_DAYS,
                   "min_pos": MIN_POS, "up_jump": UP_JUMP,
                   "knn_window": KNN_WINDOW, "knn_k": KNN_K},
        "base_rates": base_rates(df),
        "models": {},
    }

    all_preds = {}
    oos = df.copy()
    for sname in sets:
        fcols = [c for c in fsets[sname] if c in df.columns]
        missing = [c for c in fsets[sname] if c not in df.columns]
        if missing:
            print(f"  set {sname}: MISSING cols {missing}")
        for h in HORIZONS:
            ycol = f"y_{LABEL}_h{h}"
            for mk in models:
                key = f"{sname}|h{h}|{mk}"
                ckpt = (data /
                        f"jump_hazard_preds_{TAG}_{sname}_h{h}_{mk}.csv")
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

    # ---- EVT-GPD vol-conditioned tail hazard (OPS-2405) ----
    # Univariate — one score per horizon, independent of feature sets.
    # Same ckpt/incremental discipline as the model combos above.
    for h in HORIZONS:
        key = f"EVT|h{h}|evt"
        ckpt = data / f"jump_hazard_preds_{TAG}_EVT_h{h}_evt.csv"
        if ckpt.exists():
            p_old = pd.read_csv(ckpt, parse_dates=["date"]
                                ).set_index("date").iloc[:, 0]
            p_old.index = pd.DatetimeIndex(p_old.index)
            if len(p_old):
                redo = (p_old.index.max()
                        + pd.Timedelta(days=1)).to_period("M")
                cutoff = redo.start_time
                p_new = evt_walk_forward(df, RET_COL, LABEL, h,
                                         from_month=redo)
                p = pd.concat(
                    [p_old[p_old.index < cutoff],
                     p_new.dropna()]).sort_index()
                print(f"  [ckpt+] {key}: {len(p_old)} old + "
                      f"{int(p_new.notna().sum())} new preds")
            else:
                p = evt_walk_forward(df, RET_COL, LABEL, h)
                print(f"  [ckpt] {key}: empty ckpt, full refit")
        else:
            print(f"  fitting {key} (EVT-GPD)...")
            p = evt_walk_forward(df, RET_COL, LABEL, h)
        pdf = pd.DataFrame({"date": p.index, "p": p.values})
        pdf.to_csv(ckpt, index=False)
        pc = f"p_EVT_h{h}_evt"
        oos[pc] = p
        d = pd.DataFrame({pc: p, "y": df[f"y_{LABEL}_h{h}"]})
        report["models"][key] = {
            "n_oos": int(d[pc].notna().sum()),
            "lift": decile_lift(d.rename(columns={pc: "p", "y": "y"}),
                                "p", "y"),
            "brier": brier(d.rename(columns={pc: "p", "y": "y"}),
                           "p", "y"),
        }

    # ---- empirical-CDF vol-conditioned hazard (OPS-2437 Phase A) ----
    # Univariate like evt; resolves thresholds below the GPD floor.
    # Same ckpt/incremental discipline.
    for h in HORIZONS:
        key = f"EMP|h{h}|emp"
        ckpt = data / f"jump_hazard_preds_{TAG}_EMP_h{h}_emp.csv"
        if ckpt.exists():
            p_old = pd.read_csv(ckpt, parse_dates=["date"]
                                ).set_index("date").iloc[:, 0]
            p_old.index = pd.DatetimeIndex(p_old.index)
            if len(p_old):
                redo = (p_old.index.max()
                        + pd.Timedelta(days=1)).to_period("M")
                cutoff = redo.start_time
                p_new = emp_walk_forward(df, RET_COL, LABEL, h,
                                         from_month=redo)
                p = pd.concat(
                    [p_old[p_old.index < cutoff],
                     p_new.dropna()]).sort_index()
                print(f"  [ckpt+] {key}: {len(p_old)} old + "
                      f"{int(p_new.notna().sum())} new preds")
            else:
                p = emp_walk_forward(df, RET_COL, LABEL, h)
                print(f"  [ckpt] {key}: empty ckpt, full refit")
        else:
            print(f"  fitting {key} (emp-CDF)...")
            p = emp_walk_forward(df, RET_COL, LABEL, h)
        pdf = pd.DataFrame({"date": p.index, "p": p.values})
        pdf.to_csv(ckpt, index=False)
        pc = f"p_EMP_h{h}_emp"
        oos[pc] = p
        d = pd.DataFrame({pc: p, "y": df[f"y_{LABEL}_h{h}"]})
        report["models"][key] = {
            "n_oos": int(d[pc].notna().sum()),
            "lift": decile_lift(d.rename(columns={pc: "p", "y": "y"}),
                                "p", "y"),
            "brier": brier(d.rename(columns={pc: "p", "y": "y"}),
                           "p", "y"),
        }

    # ---- emp-CDF mid-tier scores (OPS-2437 Phase B) ----
    # Fixed 1.0%/1.5% thresholds below the 2.5% production tail.
    # Metrics vs on-the-fly tier labels go to report["emp_mid_tiers"],
    # NOT report["models"] — the "|h{h}|" key pattern there feeds the
    # primary-score selection and a mid-tier score must never become
    # the production primary for the tail label.
    direction = "abs" if LABEL == "abs2" else LABEL
    sdir = df[RET_COL]
    if direction == "abs":
        sdir = sdir.abs()
    elif direction == "dn":
        sdir = -sdir
    report["emp_mid_tiers"] = {}
    for t in EMP_MID_TIERS:
        ttag = f"t{int(round(t * 1000)):03d}"
        for h in HORIZONS:
            fwd = sdir.shift(-1)[::-1].rolling(h).max()[::-1]
            ytier = (fwd > t).astype(float)
            ytier.iloc[-h:] = np.nan
            key = f"EMPT|{ttag}|h{h}|emp"
            ckpt = data / (f"jump_hazard_preds_{TAG}_EMP_{ttag}"
                           f"_h{h}_emp.csv")
            if ckpt.exists():
                p_old = pd.read_csv(ckpt, parse_dates=["date"]
                                    ).set_index("date").iloc[:, 0]
                p_old.index = pd.DatetimeIndex(p_old.index)
                if len(p_old):
                    redo = (p_old.index.max()
                            + pd.Timedelta(days=1)).to_period("M")
                    cutoff = redo.start_time
                    p_new = emp_walk_forward(
                        df, RET_COL, LABEL, h, from_month=redo,
                        thr_override=t)
                    p = pd.concat(
                        [p_old[p_old.index < cutoff],
                         p_new.dropna()]).sort_index()
                    print(f"  [ckpt+] {key}: {len(p_old)} old + "
                          f"{int(p_new.notna().sum())} new preds")
                else:
                    p = emp_walk_forward(df, RET_COL, LABEL, h,
                                         thr_override=t)
                    print(f"  [ckpt] {key}: empty ckpt, full refit")
            else:
                print(f"  fitting {key} (emp-CDF mid-tier)...")
                p = emp_walk_forward(df, RET_COL, LABEL, h,
                                     thr_override=t)
            pdf = pd.DataFrame({"date": p.index, "p": p.values})
            pdf.to_csv(ckpt, index=False)
            pc = f"p_EMP_{ttag}_h{h}_emp"
            oos[pc] = p
            d = pd.DataFrame({pc: p, "y": ytier})
            report["emp_mid_tiers"][f"{ttag}|h{h}"] = {
                "thr": t, "n_oos": int(d[pc].notna().sum()),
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
        for key, m in report["models"].items():
            if f"|h{h}|" not in key:
                continue
            lt = m["lift"]
            if lt and lt.get("lift_x_top_decile") is not None:
                cands.append((lt["lift_x_top_decile"], key))
        best[h] = max(cands)[1] if cands else None
        print(f"  primary h{h}: {best[h]}")

    # Sticky primary for the accumulating daily series: once a report
    # exists, keep its primary_choice so jump_hazard_{label}.csv does not
    # silently swap model definitions mid-series (all combos are still
    # reported; model_h* columns record the choice per run).
    report_path = data / f"jump_hazard_report_{TAG}.json"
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

    # ---- jump_hazard_{tag}.csv ----
    out = pd.DataFrame(index=df.index)
    out["xau_ret"] = df["xau_ret"]
    if LEG == "thb":
        out["xaut_ret"] = df["xaut_ret"]
        out["thb_ret"] = df["thb_ret"]
    for h in HORIZONS:
        if best[h]:
            # key format: set|h<h>|<model>
            parts = best[h].split("|")
            pcol = f"p_{parts[0]}_h{parts[1][1:]}_{parts[2]}"
            out[f"p_{TAG}_h{h}"] = oos[pcol]
            out[f"score_h{h}"] = trailing_pct(out[f"p_{TAG}_h{h}"])
            out[f"streak_h{h}"] = hot_streak(out[f"score_h{h}"])
            out[f"model_h{h}"] = best[h]
    # EVT columns + ensemble score (mean of the two trailing-pct scores;
    # degenerate to the evt score alone if evt is the primary)
    for h in HORIZONS:
        pcol_evt = f"p_EVT_h{h}_evt"
        if pcol_evt in oos.columns:
            out[f"p_evt_h{h}"] = oos[pcol_evt]
            out[f"score_evt_h{h}"] = trailing_pct(out[f"p_evt_h{h}"])
            out[f"streak_evt_h{h}"] = hot_streak(out[f"score_evt_h{h}"])
            if f"score_h{h}" in out.columns:
                out[f"score_ens_h{h}"] = (
                    out[f"score_h{h}"] + out[f"score_evt_h{h}"]) / 2.0
                out[f"streak_ens_h{h}"] = hot_streak(out[f"score_ens_h{h}"])
    # EMP columns + 3-way ensemble (primary + evt + emp percentile mean;
    # score_ens stays the 2-way series for continuity)
    for h in HORIZONS:
        pcol_emp = f"p_EMP_h{h}_emp"
        if pcol_emp in oos.columns:
            out[f"p_emp_h{h}"] = oos[pcol_emp]
            out[f"score_emp_h{h}"] = trailing_pct(out[f"p_emp_h{h}"])
            out[f"streak_emp_h{h}"] = hot_streak(out[f"score_emp_h{h}"])
            parts3 = [c for c in (f"score_h{h}", f"score_evt_h{h}",
                                  f"score_emp_h{h}") if c in out.columns]
            if len(parts3) == 3:
                out[f"score_ens3_h{h}"] = (
                    out[parts3].mean(axis=1))
                out[f"streak_ens3_h{h}"] = hot_streak(
                    out[f"score_ens3_h{h}"])
    # mid-tier emp columns (OPS-2437 Phase B) — magnitude resolution
    # below the 2.5% tail. Single-model columns only: no evt/LR
    # counterpart exists at these thresholds, so no ensemble.
    for h in HORIZONS:
        for t in EMP_MID_TIERS:
            ttag = f"t{int(round(t * 1000)):03d}"
            pcol = f"p_EMP_{ttag}_h{h}_emp"
            if pcol in oos.columns:
                out[f"p_emp_{ttag}_h{h}"] = oos[pcol]
                out[f"score_emp_{ttag}_h{h}"] = trailing_pct(
                    out[f"p_emp_{ttag}_h{h}"])
                out[f"streak_emp_{ttag}_h{h}"] = hot_streak(
                    out[f"score_emp_{ttag}_h{h}"])
    # extension-vs-200dMA percentile columns (OPS-2437 Jan-2026 autopsy):
    # parabolic melt-ups drain realized vol — vol scores go cold exactly
    # when positioning risk peaks (2026-01-28: evt 0.34 pre-onset while
    # ext200 sat at its 15y max). score_ext = PIT trailing-5y rank of
    # distance above the 200d MA on the leg's cumret price index;
    # score_ensx = elementwise max(score_evt, score_ext) — union of the
    # vol-regime and positioning detectors (~2x episode recall in the
    # events-mode eval, both legs). Horizon-free score emitted per-h
    # for schema consistency.
    px_idx = np.exp(df[RET_COL].fillna(0.0).cumsum())
    ext_ma = px_idx / px_idx.rolling(200).mean() - 1.0
    ext_score = ext_ma.rolling(1260, min_periods=250).rank(pct=True)
    for h in HORIZONS:
        out[f"score_ext_h{h}"] = ext_score
        out[f"streak_ext_h{h}"] = hot_streak(out[f"score_ext_h{h}"])
        evt_sc = f"score_evt_h{h}"
        if evt_sc in out.columns:
            out[f"score_ensx_h{h}"] = out[[evt_sc,
                                          f"score_ext_h{h}"]].max(axis=1)
            out[f"streak_ensx_h{h}"] = hot_streak(out[f"score_ensx_h{h}"])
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
        fcols = [c for c in fsets[sname] if c in df.columns]
        contrib, stats = lr_walk_contribs(df, fcols, f"y_{LABEL}_h{h}")
        out[f"top_pos_h{h}"] = contrib["top_pos"]
        out[f"top_neg_h{h}"] = contrib["top_neg"]
        report["feature_importance"][key] = stats
        contrib_note.append(
            f"h{h}: {key} — {stats['n_monthly_models']} monthly LR refits")
    if contrib_note:
        out.attrs["contrib_note"] = "; ".join(contrib_note)

    out.to_csv(data / f"jump_hazard_{TAG}.csv")
    print(f"  wrote {data / f'jump_hazard_{TAG}.csv'} ({len(out)} rows)")

    # ---- event study on primary score ----
    event = {}
    for h in HORIZONS:
        if f"score_h{h}" in out.columns:
            d = out.copy()
            d["_score_pct"] = d[f"score_h{h}"]
            if LABEL == "abs2":
                # abs2 jumps are the largest |r| days, not signed returns
                d["_jump_ret"] = d[RET_COL].abs()
                event[f"h{h}"] = event_study(d, "_score_pct",
                                             jump_ret_col="_jump_ret")
            else:
                event[f"h{h}"] = event_study(
                    d, "_score_pct", jump_ret_col=RET_COL,
                    ascending=(LABEL == "dn"))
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
