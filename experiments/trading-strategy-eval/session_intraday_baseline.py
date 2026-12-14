#!/usr/bin/env python3
"""Session/Intraday God baseline — first honest intraday research lane for
the trading-strategy-evaluation-program (card
trading-session-intraday-god-baseline, 2026-12-14).

Data: experiments/gold-thb-usd-causality/data/set_intraday/*_1h.csv
(append-only Yahoo archive maintained by collect_set_intraday.py on
tony_dell; ~2y of 1h bars for 106 symbols = 5 indexes + TDEX + 100
stocks). Sensitivity frames 15m (~2mo) and 5m (~1mo) exist but are too
short for standalone verdicts; they are used only as a window-boundary
robustness check where noted.

SET session calendar (set.or.th, verified 2026-12-14):
  pre-open I  09:30 -> T1 (~09:55-10:00 auction) -> official open
  trading I   ~10:00 -> 12:30
  intermission 12:30 -> 13:30
  pre-open II 13:30 -> T2 (~14:25-14:30 auction) -> afternoon open
  trading II  ~14:30 -> 16:30
  pre-close auction 16:30 -> T3 (16:35-16:40) -> official close

Yahoo 1h bars are labelled by ICT period start. Empirically (15m
cross-check) a trading day has bars at ICT 10,11,12,(13 lunch-flat),
14,15,16 plus a 16:30 closing-auction print. Window definitions used
here (all returns close-to-close inside the day unless noted):

  on_ret   day_open / prev_day_close - 1      (overnight + open auction)
  am_ret   close(12:00 bar) / day_open - 1    (trading session I ~10:00-12:30)
  first1h  close(10:00 bar) / open(10:00) - 1 (first hour only)
  mid_ret  open(14:00 bar) / close(12:00) - 1 (lunch + afternoon auction repricing)
  pm_ret   day_close / open(14:00 bar) - 1    (afternoon incl. repricing; 14:00
                                              bar open approximates the ~14:30
                                              afternoon open — see caveats)
  pm_core  day_close / close(14:00 bar) - 1   (~15:00 -> close, robust window)
  oc_ret   day_close / day_open - 1           (full continuous session)
  cc_ret   day_close / prev_day_close - 1     (total day return)
  last1h   close(16:00 bar) / open(16:00) - 1 (final hour into close)
  auc_ret  official close / close(16:00 bar) - 1 (closing auction increment)

Costs: 0.15% per side (registry convention, oracle_replay.py) -> a
same-day round trip costs ~0.30%. Sensitivity at 0.50% RT for
neglect-tier names is reported where relevant.

Honesty conventions (same spirit as wave1 scorecards):
  * split-half IS/OOS by time — an edge must keep its sign in both halves
  * |t| >= 2 on the full sample for "signal" language; otherwise "hint"
  * oracle = hindsight best of a small tradable menu, flat allowed;
    it is a teacher upper bound, never a live input
  * survivorship caveat: universe is current/latest-known SET100 PIT
    members — no delisted names; treat levels as approximate
  * no alert implementation in this card — verdicts are
    reject/incubate-for-paper-test only

Run:
  uv run --no-project --with pandas --with numpy \\
    python experiments/trading-strategy-eval/session_intraday_baseline.py \\
    --data experiments/gold-thb-usd-causality/data \\
    --out docs/reports/trading-strategy-eval
"""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent.parent
DEFAULT_DATA = REPO / "experiments" / "gold-thb-usd-causality" / "data"
DEFAULT_OUT = REPO / "docs" / "reports" / "trading-strategy-eval"

ICT = "Asia/Bangkok"
COST_SIDE = 0.0015          # registry convention: 0.15% per side
COST_RT = (1 - COST_SIDE) ** 2 - 1   # ~ -0.30% per same-day round trip
COST_RT_ILLIQ = (1 - 0.0025) ** 2 - 1  # 0.25%/side sensitivity for neglect names
NON_STOCK = {"TDEX.BK"}


def stock_mask(df):
    """Boolean mask: equity symbols only (drop ^indexes and TDEX)."""
    return (~df["symbol"].str.startswith("^")) & (~df["symbol"].isin(NON_STOCK))


MIN_DAYS = 120               # symbol needs >=120 trading days to enter panel stats
SPLIT_FRAC = 0.5             # split-half IS/OOS boundary (by date)

# window bar labels in ICT hour terms on 1h bars
B_OPEN, B_AM_END, B_PM_START, B_PM_MID = 10, 12, 14, 14
B_LAST, B_AUCTION = 16, 16    # 16:00 bar + 16:30 print


# ---------------------------------------------------------------- load ----

def load_1h(path):
    df = pd.read_csv(path)
    df["ts"] = pd.to_datetime(df["ts"], unit="s", utc=True)
    df["ict"] = df["ts"].dt.tz_convert(ICT)
    df["date"] = df["ict"].dt.date
    df["hod"] = df["ict"].dt.hour + df["ict"].dt.minute / 60.0
    return df.sort_values("ts").reset_index(drop=True)


def bar_at(day_bars, hour, minute=0):
    """Return the bar row whose ICT label matches hour[:minute] on this day."""
    m = day_bars[np.isclose(day_bars["hod"], hour + minute / 60.0)]
    return m.iloc[0] if len(m) else None


def day_features(g):
    """One row of per-day features from a symbol's 1h bars for one date."""
    g = g.sort_values("ts")
    b10 = bar_at(g, 10)
    b11 = bar_at(g, 11)
    b12 = bar_at(g, 12)
    b13 = bar_at(g, 13)
    b14 = bar_at(g, 14)
    b15 = bar_at(g, 15)
    b16 = bar_at(g, 16)
    b1630 = g[g["hod"] >= 16.4]          # closing auction print ~16:30+
    if b10 is None or b16 is None:
        return None
    day_open = float(b10["open"])
    am_close = float(b12["close"]) if b12 is not None else (
        float(b11["close"]) if b11 is not None else np.nan)
    pm_open = float(b14["open"]) if b14 is not None else np.nan
    pm_mid_close = float(b14["close"]) if b14 is not None else np.nan
    last_close = float(b16["close"])
    auc = float(b1630["close"].iloc[-1]) if len(b1630) else last_close
    day_close = auc if np.isfinite(auc) else last_close
    hi = float(g["high"].max())
    lo = float(g["low"].min())
    vol = float(g["volume"].sum()) if "volume" in g else np.nan
    # VWAP-ish proxy: mean of bar typical prices weighted by bar volume
    tp = (g["high"] + g["low"] + g["close"]) / 3.0
    w = g["volume"].astype(float)
    vwap = float((tp * w).sum() / w.sum()) if w.sum() > 0 else np.nan
    return {
        "date": g["date"].iloc[0],
        "n_bars": int(len(g)),
        "day_open": day_open,
        "am_close": am_close,
        "pm_open": pm_open,
        "pm_mid_close": pm_mid_close,
        "day_close": day_close,
        "day_high": hi,
        "day_low": lo,
        "day_vol": vol,
        "vwap": vwap,
        "first1h_ret": float(b10["close"]) / day_open - 1,
        "am_ret": am_close / day_open - 1 if np.isfinite(am_close) else np.nan,
        "mid_ret": pm_open / am_close - 1
        if np.isfinite(pm_open) and np.isfinite(am_close) else np.nan,
        "pm_ret": day_close / pm_open - 1 if np.isfinite(pm_open) else np.nan,
        "pm_core": day_close / pm_mid_close - 1
        if np.isfinite(pm_mid_close) else np.nan,
        "oc_ret": day_close / day_open - 1,
        "last1h_ret": float(b16["close"]) / float(b16["open"]) - 1,
        "auc_ret": day_close / last_close - 1,
        "rng_pos": (day_close - lo) / (hi - lo) if hi > lo else 0.5,
    }


def build_symbol_panel(path):
    df = load_1h(path)
    rows = []
    for d, g in df.groupby("date", sort=True):
        f = day_features(g)
        if f:
            rows.append(f)
    if not rows:
        return pd.DataFrame()
    p = pd.DataFrame(rows).sort_values("date").reset_index(drop=True)
    p["prev_close"] = p["day_close"].shift(1)
    p["on_ret"] = p["day_open"] / p["prev_close"] - 1
    p["cc_ret"] = p["day_close"] / p["prev_close"] - 1
    p["date"] = pd.to_datetime(p["date"])
    return p


# ------------------------------------------------------- liquidity ------

def load_turnover(data_dir, panel_symbols):
    """Trailing median daily turnover (THB) per stock from set100_stocks.

    Same measure as the registry liquidity-gated rules: turnover =
    close * volume, trailing 252d median, min 126 periods, point-in-time
    (window ends at each date — here approximated by latest value per
    symbol for group assignment only).
    """
    d = Path(data_dir) / "set100_stocks"
    out = {}
    if not d.exists():
        return out
    for sym in panel_symbols:
        ticker = sym.replace(".BK", "")
        f = d / f"{ticker}.csv"
        if not f.exists():
            continue
        try:
            df = pd.read_csv(f, parse_dates=["date"])
        except Exception:
            continue
        df = df.sort_values("date").tail(400)
        to = (df["close"] * df["volume"]).astype(float)
        med = float(to.tail(252).median()) if len(to) >= 126 else np.nan
        if np.isfinite(med):
            out[sym] = med
    return out


def liquidity_groups(turnover):
    """tercile assignment by trailing median turnover -> liquid/mid/neglect."""
    s = pd.Series(turnover).dropna().sort_values()
    if len(s) < 30:
        return {}
    q1, q2 = s.quantile(1 / 3), s.quantile(2 / 3)
    return {sym: ("liquid" if v >= q2 else
                  "neglect" if v <= q1 else "mid")
            for sym, v in turnover.items()}


# ------------------------------------------------------ global context ---

def load_global_daily(data_dir):
    """Daily close series for the global overnight panel."""
    files = {
        "spx": "us_spx.csv",        # ^GSPC via wave-1 ingest
        "ftse": "ftse.csv",         # ^FTSE via wave2 fetcher
        "bovespa": "bovespa.csv",   # ^BVSP
        "msci_em": "msci_em.csv",   # EEM ETF proxy
        "msci_world": "msci_world.csv",  # URTH, context only
    }
    out = {}
    for name, fn in files.items():
        p = Path(data_dir) / fn
        if not p.exists():
            continue
        df = pd.read_csv(p, parse_dates=["date"])
        c = df.set_index("date")["close"].astype(float).sort_index()
        out[name] = c
    return out


def global_overnight(global_daily, set_dates):
    """For each SET trading date D, the last *completed* global session
    return strictly before D (global local date < D). All four markets
    close before SET's 10:00 ICT open on day D, so this is lookahead-free.
    """
    rets = {k: v.pct_change() for k, v in global_daily.items()}
    rows = []
    dates = pd.DatetimeIndex(sorted(set_dates))
    for d in dates:
        row = {"date": d}
        vals = []
        for name, r in rets.items():
            hist = r.loc[r.index < d].dropna()
            if len(hist):
                row[f"{name}_ret"] = float(hist.iloc[-1])
                vals.append(float(hist.iloc[-1]))
        row["g_composite"] = float(np.mean(vals)) if vals else np.nan
        row["n_global"] = len(vals)
        rows.append(row)
    return pd.DataFrame(rows).set_index("date")


# ---------------------------------------------------------------- stats ---

def ann_t(x):
    x = pd.Series(x).dropna()
    n = len(x)
    if n < 10:
        return {"n": int(n), "mean": None, "t": None, "hit": None}
    sd = x.std(ddof=1)
    t = x.mean() / (sd / np.sqrt(n)) if sd > 0 else np.nan
    return {"n": int(n), "mean": float(x.mean()), "t": float(t),
            "hit": float((x > 0).mean())}


def split_stats(s, col):
    """mean of col in-sample vs out-of-sample halves + full-sample t."""
    df = s[["date", col]].dropna()
    if df.empty:
        return {"n": 0}
    mid = df["date"].quantile(SPLIT_FRAC)
    ins = df[df["date"] <= mid][col]
    oos = df[df["date"] > mid][col]
    full = ann_t(df[col])
    return {
        "n": int(len(df)),
        "is_start": str(df["date"].min().date()),
        "is_end": str(mid.date()),
        "oos_end": str(df["date"].max().date()),
        "mean_is": float(ins.mean()) if len(ins) else None,
        "mean_oos": float(oos.mean()) if len(oos) else None,
        "t_full": full["t"], "hit_full": full["hit"],
        "same_sign": bool(np.sign(ins.mean()) == np.sign(oos.mean()))
        if len(ins) and len(oos) else None,
    }


def day_level_stats(df, val_col, date_col="date"):
    """Collapse symbol-day obs to per-day means, then stats over days.
    The honest unit for cross-sectional intraday strategies — symbol-days
    on the same date are cross-correlated (market factor)."""
    d = df[[date_col, val_col]].dropna()
    if d.empty:
        return {"n_days": 0}
    per_day = d.groupby(date_col)[val_col].mean().sort_index()
    a = ann_t(per_day)
    mid = per_day.index[int(len(per_day) * SPLIT_FRAC)]
    ins, oos = per_day[per_day.index <= mid], per_day[per_day.index > mid]
    return {"n_days": int(len(per_day)),
            "mean_day_bp": float(per_day.mean() * 1e4),
            "median_day_bp": float(per_day.median() * 1e4),
            "t_days": a["t"], "hit_days": a["hit"],
            "mean_is_bp": float(ins.mean() * 1e4) if len(ins) else None,
            "mean_oos_bp": float(oos.mean() * 1e4) if len(oos) else None,
            "same_sign": bool(np.sign(ins.mean()) == np.sign(oos.mean()))
            if len(ins) and len(oos) else None}


def corr_stats(df, x, y):
    d = df[[x, y]].dropna()
    if len(d) < 30:
        return {"n": int(len(d)), "pearson": None, "spearman": None}
    return {"n": int(len(d)),
            "pearson": float(d[x].corr(d[y])),
            "spearman": float(d[x].rank().corr(d[y].rank()))}


# ---------------------------------------------------------------- tests ---

def q1_first_part_predicts_pm(panel, idx="^SET100.BK"):
    """Q1: does first-hour / morning strength predict afternoon?"""
    stocks = panel[stock_mask(panel)]
    out = {"universe": "stocks", "tests": {}}
    for feat in ("first1h_ret", "am_ret"):
        for tgt in ("pm_ret", "pm_core", "last1h_ret", "oc_ret"):
            # pooled per-day cross-sectional mean then time-series corr
            day = stocks.groupby("date").apply(
                lambda g: pd.Series({
                    "x": g[feat].mean(), "y": g[tgt].mean()}),
                include_groups=False)
            cs = corr_stats(day.reset_index(), "x", "y")
            # per-symbol median correlation
            cors = []
            for sym, g in stocks.groupby("symbol"):
                d = g[[feat, tgt]].dropna()
                if len(d) >= 100:
                    cors.append(d[feat].corr(d[tgt]))
            cs["per_symbol_median_r"] = float(np.nanmedian(cors)) if cors else None
            cs["per_symbol_n"] = len(cors)
            out["tests"][f"{feat}->{tgt}"] = cs
    # conditioned means: am_ret tercile -> pm_ret (per-symbol day obs)
    s = stocks[["symbol", "date", "am_ret", "pm_ret", "oc_ret"]].dropna()
    s = s.copy()
    def _terc(x):
        if len(x) < 9:
            return pd.Series(np.nan, index=x.index)
        r = x.rank(method="first", pct=True)
        return pd.Series(np.where(r <= 1 / 3, "weak",
                                  np.where(r >= 2 / 3, "strong", "mid")),
                         index=x.index)
    s["am_terc"] = s.groupby("date")["am_ret"].transform(_terc)
    cond = s.groupby("am_terc", observed=True)["pm_ret"].agg(["mean", "count"])
    out["am_tercile_to_pm"] = {k: {"mean": float(v["mean"]),
                                   "n": int(v["count"])}
                               for k, v in cond.iterrows()}
    return out


def q2_breadth_weak_vs_strong(panel):
    """Q2: on strong-morning-breadth days, do morning losers outperform
    morning winners into the close? Breadth uses only morning returns —
    knowable at ~12:35 ICT, before the pm window."""
    stocks = panel[stock_mask(panel)].copy()
    stocks = stocks.dropna(subset=["am_ret", "pm_ret"])
    if stocks.empty:
        return {"n": 0}
    # morning breadth per date: fraction of symbols with am_ret > 0
    br = stocks.groupby("date")["am_ret"].apply(lambda x: (x > 0).mean())
    strong_days = set(br[br >= 0.65].index)
    stocks["strong_breadth"] = stocks["date"].isin(strong_days)
    stocks["am_rank"] = stocks.groupby("date")["am_ret"].rank(pct=True)
    stocks["grp"] = np.where(stocks["am_rank"] <= 1 / 3, "morning_weak",
                    np.where(stocks["am_rank"] >= 2 / 3, "morning_strong",
                             "mid"))
    sub = stocks[stocks["strong_breadth"]]
    res = {"breadth_threshold": 0.65,
           "n_strong_days": int(len(strong_days)),
           "n_total_days": int(stocks["date"].nunique()),
           "groups": {}}
    for gname in ("morning_weak", "morning_strong", "mid"):
        s = sub[sub["grp"] == gname]
        st = split_stats(s.rename(columns={"pm_ret": "y"}), "y")
        # net-of-cost executable version: long pm_open -> close
        net = s["pm_ret"] + COST_RT
        st["mean_net_rt"] = float(net.mean())
        st["mean_gross"] = float(s["pm_ret"].mean())
        res["groups"][gname] = st
    # spread weak - strong
    wk = sub[sub["grp"] == "morning_weak"]["pm_ret"]
    stg = sub[sub["grp"] == "morning_strong"]["pm_ret"]
    if len(wk) > 30 and len(stg) > 30:
        diff = wk.mean() - stg.mean()
        res["weak_minus_strong_bp"] = float(diff * 1e4)
        res["weak_minus_strong_t"] = float(
            diff / np.sqrt(wk.var() / len(wk) + stg.var() / len(stg)))
    # breadth-threshold sensitivity for the strong-morning group
    res["threshold_sensitivity"] = {}
    for thr in (0.55, 0.60, 0.65, 0.70, 0.75):
        sd2 = set(br[br >= thr].index)
        sub2 = stocks[stocks["date"].isin(sd2)].copy()
        if len(sd2) < 8 or sub2.empty:
            continue
        sub2["rk2"] = sub2.groupby("date")["am_ret"].rank(pct=True)
        str2 = sub2[sub2["rk2"] >= 2 / 3]
        per = str2.groupby("date")["pm_ret"].mean()
        if len(per) < 8:
            continue
        a = ann_t(per)
        res["threshold_sensitivity"][str(thr)] = {
            "n_days": int(len(sd2)),
            "strong_pm_mean_bp": float(per.mean() * 1e4),
            "strong_pm_t_days": a["t"],
            "strong_pm_hit_days": a["hit"],
            "strong_pm_net30_rt_bp": float((per.mean() - abs(COST_RT)) * 1e4)}
    # day-level honest stats (per-day cross-sectional mean -> t over days)
    res["day_level"] = {}
    for gname in ("morning_weak", "morning_strong", "mid"):
        res["day_level"][gname] = day_level_stats(
            sub[sub["grp"] == gname], "pm_ret")
    # per-day weak-minus-strong spread
    pv = sub.pivot_table(index="date", columns="grp",
                         values="pm_ret", aggfunc="mean")
    if {"morning_weak", "morning_strong"} <= set(pv.columns):
        spr = (pv["morning_weak"] - pv["morning_strong"]).dropna()
        a = ann_t(spr)
        res["day_level"]["weak_minus_strong"] = {
            "n_days": int(len(spr)), "mean_bp": float(spr.mean() * 1e4),
            "t_days": a["t"], "hit_days": a["hit"]}
    return res


def q3_jump_continuation_fade(panel):
    """Q3: after large morning jumps (|am_ret| >= thr), does the pm
    session continue or fade? Reports both directions net of cost."""
    stocks = panel[stock_mask(panel)].copy()
    stocks = stocks.dropna(subset=["am_ret", "pm_ret"])
    out = {"thresholds": {}}
    for thr in (0.02, 0.03, 0.05):
        ev = stocks[stocks["am_ret"].abs() >= thr].copy()
        if len(ev) < 30:
            out["thresholds"][f"{thr}"] = {"n": int(len(ev))}
            continue
        ev["signed_pm"] = np.sign(ev["am_ret"]) * ev["pm_ret"]   # continuation pnl
        ev["fade_pm"] = -ev["signed_pm"]                        # fade pnl
        rec = {"n": int(len(ev)),
               "n_symbols": int(ev["symbol"].nunique()),
               "n_days": int(ev["date"].nunique()),
               "continuation_gross_mean": float(ev["signed_pm"].mean()),
               "fade_gross_mean": float(ev["fade_pm"].mean()),
               "continuation_net_mean": float((ev["signed_pm"] + COST_RT).mean()),
               "fade_net_mean": float((ev["fade_pm"] + COST_RT).mean()),
               "continuation_hit": float((ev["signed_pm"] > 0).mean()),
               "fade_hit": float((ev["fade_pm"] > 0).mean())}
        st = split_stats(ev.rename(columns={"fade_pm": "y"}), "y")
        rec["fade_split"] = st
        st2 = split_stats(ev.rename(columns={"signed_pm": "y"}), "y")
        rec["continuation_split"] = st2
        rec["day_level"] = {
            "continuation": day_level_stats(
                ev.assign(y=ev["signed_pm"]), "y"),
            "fade": day_level_stats(ev.assign(y=ev["fade_pm"]), "y")}
        # KCE-style subset note
        out["thresholds"][f"{thr}"] = rec
    # KCE explicit episode list for the report
    kce = panel[panel["symbol"] == "KCE.BK"]
    if not kce.empty:
        kce = kce.dropna(subset=["am_ret", "pm_ret"])
        big = kce[kce["am_ret"].abs() >= 0.03]
        out["kce_big_morning_moves"] = [
            {"date": str(r["date"].date()), "am_ret": round(float(r["am_ret"]), 4),
             "pm_ret": round(float(r["pm_ret"]), 4)}
            for _, r in big.iterrows()]
    return out


def q4_close_predicts_next(panel):
    """Q4: does close-time strength predict next open / next day?"""
    stocks = panel[stock_mask(panel)].copy()
    stocks = stocks.sort_values(["symbol", "date"])
    stocks["next_on"] = stocks.groupby("symbol")["on_ret"].shift(-1)
    stocks["next_oc"] = stocks.groupby("symbol")["oc_ret"].shift(-1)
    stocks["next_cc"] = stocks.groupby("symbol")["cc_ret"].shift(-1)
    stocks["next_am"] = stocks.groupby("symbol")["am_ret"].shift(-1)
    out = {"predictors": {}}
    preds = ["last1h_ret", "oc_ret", "cc_ret", "rng_pos", "auc_ret"]
    tgts = ["next_on", "next_oc", "next_cc", "next_am"]
    for p in preds:
        for t in tgts:
            out["predictors"][f"{p}->{t}"] = corr_stats(stocks, p, t)
    # simple executable: long next day open->close when oc_ret > +1%
    s = stocks.dropna(subset=["oc_ret", "next_oc"]).copy()
    for thr in (0.005, 0.01, 0.02):
        sig = s[s["oc_ret"] > thr]
        sign = s[s["oc_ret"] < -thr]
        rec = {
            "thr": thr,
            "long_n": int(len(sig)),
            "long_next_oc_mean": float(sig["next_oc"].mean()) if len(sig) else None,
            "long_next_oc_net": float((sig["next_oc"] + COST_RT).mean()) if len(sig) else None,
            "long_next_on_mean": float(sig["next_on"].mean()) if len(sig) else None,
            "short_n": int(len(sign)),
            "short_next_oc_mean": float(-sign["next_oc"].mean()) if len(sign) else None,
        }
        out["predictors"][f"rule_oc_gt_{thr}"] = rec
    return out


def q5_liquidity_split(panel, turnover):
    """Q5: liquid SET100 names vs neglect-liquidity-like names."""
    groups = liquidity_groups(turnover)
    stocks = panel[stock_mask(panel)].copy()
    stocks["liq"] = stocks["symbol"].map(groups)
    out = {"group_counts": stocks["liq"].value_counts().to_dict(),
           "turnover_medians_thb": {
               g: float(np.median([v for s, v in turnover.items()
                                   if groups.get(s) == g]))
               for g in ("liquid", "mid", "neglect") if g in set(groups.values())},
           "per_group": {}}
    for gname in ("liquid", "mid", "neglect"):
        sub = stocks[stocks["liq"] == gname]
        if len(sub) < 2000:
            continue
        grec = {}
        # Q1-style: am -> pm correlation (pooled daily mean)
        day = sub.groupby("date").apply(
            lambda x: pd.Series({"x": x["am_ret"].mean(),
                                 "y": x["pm_ret"].mean()}),
            include_groups=False)
        cs = corr_stats(day.reset_index(), "x", "y")
        grec["am_pm_dailycorr"] = cs
        # unconditional oc drift
        grec["oc_ret_mean_bp"] = float(sub["oc_ret"].mean() * 1e4)
        grec["pm_ret_mean_bp"] = float(sub["pm_ret"].mean() * 1e4)
        # jump fade/continuation at 3%
        ev = sub[sub["am_ret"].abs() >= 0.03]
        if len(ev) > 20:
            grec["jump_n"] = int(len(ev))
            grec["jump_fade_gross_bp"] = float((-np.sign(ev["am_ret"]) * ev["pm_ret"]).mean() * 1e4)
            grec["jump_cont_gross_bp"] = float((np.sign(ev["am_ret"]) * ev["pm_ret"]).mean() * 1e4)
        out["per_group"][gname] = grec
    return out


def q6_global_context(panel, data_dir):
    """Q6: does global overnight direction condition SET intraday?"""
    gd = load_global_daily(data_dir)
    if not gd:
        return {"error": "no global daily files"}
    idx = panel[panel["symbol"] == "^SET100.BK"].copy()
    if idx.empty:
        idx = panel[panel["symbol"] == "^SET.BK"].copy()
    idx = idx.set_index("date")
    go = global_overnight(gd, idx.index)
    df = idx.join(go, how="inner").dropna(subset=["g_composite"])
    out = {"n_days": int(len(df)),
           "span": [str(df.index.min().date()), str(df.index.max().date())],
           "global_coverage": {k: int(go[k].notna().sum()) for k in go.columns if k.endswith("_ret")},
           "tests": {}}
    # composite terciles -> SET day returns
    df["g_terc"] = pd.qcut(df["g_composite"].rank(method="first"), 3,
                           labels=["g_down", "g_flat", "g_up"])
    for tgt in ("on_ret", "am_ret", "pm_ret", "oc_ret", "cc_ret"):
        t = df.groupby("g_terc", observed=True)[tgt].agg(["mean", "count"])
        out["tests"][f"gterc->{tgt}"] = {
            k: {"mean_bp": float(v["mean"] * 1e4), "n": int(v["count"])}
            for k, v in t.iterrows()}
    # per-index versions for the four named markets
    for name in ("spx", "ftse", "bovespa", "msci_em"):
        col = f"{name}_ret"
        if col not in df:
            continue
        d = df.dropna(subset=[col]).copy()
        d["sgn"] = np.sign(d[col])
        for tgt in ("am_ret", "pm_ret", "oc_ret"):
            t = d.groupby("sgn")[tgt].agg(["mean", "count"])
            out["tests"][f"{name}_sgn->{tgt}"] = {
                str(int(k)): {"mean_bp": float(v["mean"] * 1e4),
                              "n": int(v["count"])}
                for k, v in t.iterrows()}
    # interaction: global direction x morning->afternoon on index
    d = df.dropna(subset=["am_ret", "pm_ret"]).copy()
    d["am_up"] = d["am_ret"] > 0
    d["g_up"] = d["g_composite"] > 0
    tab = d.groupby(["g_up", "am_up"])["pm_ret"].agg(["mean", "count"])
    out["tests"]["g_up_x_am_up->pm_ret"] = {
        f"{k[0]}_{k[1]}": {"mean_bp": float(v["mean"] * 1e4),
                          "n": int(v["count"])}
        for k, v in tab.iterrows()}
    return out


def q7_oracle_vs_rules(panel, turnover):
    """Q7: same-day hindsight oracle vs simple executable rules.

    Oracle menu per symbol-day (all round-trips inside the day, net of
    0.15%/side): long/short x {open->close, open->am_close,
    pm_open->close}. Flat allowed when nothing beats cost.
    Executable rules use only information available at entry time.
    """
    stocks = panel[stock_mask(panel)].copy()
    stocks = stocks.dropna(subset=["am_ret", "pm_ret", "oc_ret"])
    # per-day tradable legs (gross)
    legs = pd.DataFrame({
        "symbol": stocks["symbol"], "date": stocks["date"],
        "L_oc": stocks["oc_ret"],
        "S_oc": -stocks["oc_ret"],
        "L_am": stocks["am_ret"],
        "S_am": -stocks["am_ret"],
        "L_pm": stocks["pm_ret"],
        "S_pm": -stocks["pm_ret"],
    })
    net = legs.set_index(["symbol", "date"])
    menu_cols = ["L_oc", "S_oc", "L_am", "S_am", "L_pm", "S_pm"]
    oracle_gross = net[menu_cols].max(axis=1)
    oracle_net = ((1 + oracle_gross) * (1 - COST_SIDE) ** 2 - 1)
    oracle_net = oracle_net.where(oracle_net > 0, 0.0)   # flat allowed
    out = {"oracle": {
        "n": int(len(oracle_net)),
        "mean_net": float(oracle_net.mean()),
        "median_net": float(oracle_net.median()),
        "hit": float((oracle_net > 0).mean()),
        "mean_gross_best_leg": float(oracle_gross.mean()),
        "leg_pick_share": {
            c: float((net[menu_cols].idxmax(axis=1) == c).mean())
            for c in menu_cols}},
        "rules": {}}

    # --- executable rules (decision-time honest) ---
    s = stocks.copy()
    # R1: unconditional long open->close (baseline; fights negative drift)
    r1 = s["oc_ret"] + COST_RT
    # R2: pm momentum — at pm_open, follow morning sign
    s["pm_mom"] = np.sign(s["am_ret"]) * s["pm_ret"] + COST_RT
    s.loc[s["am_ret"].isna() | (s["am_ret"] == 0), "pm_mom"] = np.nan
    # R3: pm fade — fade morning sign
    s["pm_fade"] = -np.sign(s["am_ret"]) * s["pm_ret"] + COST_RT
    s.loc[s["am_ret"].isna() | (s["am_ret"] == 0), "pm_fade"] = np.nan
    # R4: jump-fade — only when |am_ret| >= 3%
    s["jump_fade"] = np.where(s["am_ret"].abs() >= 0.03,
                              -np.sign(s["am_ret"]) * s["pm_ret"] + COST_RT,
                              0.0)
    # R5: close-strength next-day — long next oc when oc_ret > +1%
    s = s.sort_values(["symbol", "date"])
    s["next_oc"] = s.groupby("symbol")["oc_ret"].shift(-1)
    s["close_mom"] = np.where(s["oc_ret"] > 0.01,
                              s["next_oc"] + COST_RT, 0.0)
    s["close_mom"] = np.where(s["next_oc"].isna(), np.nan, s["close_mom"])
    rule_series = {"long_oc_always": r1, "pm_momentum": s["pm_mom"],
                   "pm_fade": s["pm_fade"], "jump_fade_3pct": s["jump_fade"],
                   "close_mom_nextday": s["close_mom"]}
    for name, ser in rule_series.items():
        v = pd.Series(ser).dropna()
        st = ann_t(v)
        dl = day_level_stats(
            pd.DataFrame({"date": s.loc[v.index, "date"].values,
                          "y": v.values}), "y")
        # split-half on the date series
        dd = pd.DataFrame({"date": s.loc[v.index, "date"], "y": v})
        mid = dd["date"].quantile(SPLIT_FRAC)
        ins = dd[dd["date"] <= mid]["y"]
        oos = dd[dd["date"] > mid]["y"]
        out["rules"][name] = {
            "n": int(len(v)), "mean_net": float(v.mean()),
            "median_net": float(v.median()), "hit": float((v > 0).mean()),
            "t": st["t"],
            "mean_is": float(ins.mean()) if len(ins) else None,
            "mean_oos": float(oos.mean()) if len(oos) else None,
            "same_sign": bool(np.sign(ins.mean()) == np.sign(oos.mean()))
            if len(ins) and len(oos) else None,
            "trades_per_day": float(len(v) / s["date"].nunique()),
            "day_level": dl,
        }
    # capture: best simple rule vs oracle (same symbol-days, aligned)
    rule_means = {k: v["mean_net"] for k, v in out["rules"].items()}
    out["oracle"]["best_rule_mean_net"] = max(rule_means.values())
    out["oracle"]["best_rule"] = max(rule_means, key=rule_means.get)
    out["oracle"]["capture_vs_best_rule"] = (
        out["oracle"]["best_rule_mean_net"] / out["oracle"]["mean_net"]
        if out["oracle"]["mean_net"] > 0 else None)
    # liquidity-tiered rule check for the two most promising
    groups = liquidity_groups(turnover)
    s["liq"] = s["symbol"].map(groups)
    for name, col in (("pm_fade", "pm_fade"), ("jump_fade_3pct", "jump_fade")):
        per = {}
        for gname in ("liquid", "mid", "neglect"):
            sub = s[s["liq"] == gname]
            v = pd.Series(sub[col]).dropna()
            if len(v) > 500:
                per[gname] = {"n": int(len(v)), "mean_net": float(v.mean()),
                              "hit": float((v > 0).mean())}
        out["rules"][name]["by_liquidity"] = per
    return out


PANEL_KEEP = ["symbol", "date", "n_bars", "first1h_ret", "am_ret",
              "mid_ret", "pm_ret", "pm_core", "oc_ret", "last1h_ret",
              "auc_ret", "on_ret", "cc_ret", "rng_pos", "day_vol", "vwap"]
PANEL_ROUND = {"first1h_ret", "am_ret", "mid_ret", "pm_ret", "pm_core",
               "oc_ret", "last1h_ret", "auc_ret", "on_ret", "cc_ret",
               "rng_pos"}


def slim_panel(panel):
    """Committed panel artifact: feature columns only, rounded — the raw
    price columns are derivable from the bars and double the file size."""
    q = panel[PANEL_KEEP].copy()
    for c in PANEL_ROUND:
        if c in q:
            q[c] = q[c].round(6)
    for c in ("day_vol",):
        if c in q:
            q[c] = q[c].round(0)
    if "vwap" in q:
        q["vwap"] = q["vwap"].round(4)
    return q


# ---------------------------------------------------------------- main ----

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(DEFAULT_DATA))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--write-panel", action="store_true",
                    help="also dump the per-symbol-day feature panel CSV")
    ap.add_argument("--panel-csv", default=None,
                    help="path to a previously dumped panel CSV to reuse "
                         "instead of rebuilding from bars")
    args = ap.parse_args()
    data = Path(args.data)
    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)

    intra = data / "set_intraday"
    files = sorted(intra.glob("*_1h.csv"))
    if not files:
        raise SystemExit(f"no *_1h.csv under {intra}")

    panel_csv = Path(args.panel_csv) if args.panel_csv else None
    if panel_csv and panel_csv.exists():
        panel = pd.read_csv(panel_csv, parse_dates=["date"])
        panel["symbol"] = panel["symbol"].replace(
            {"SET.BK": "^SET.BK", "SET50.BK": "^SET50.BK",
             "SET100.BK": "^SET100.BK", "MAI.BK": "^MAI.BK"})
        coverage = {sym: {"days": int(g["date"].nunique()),
                          "first": str(g["date"].min().date()),
                          "last": str(g["date"].max().date())}
                    for sym, g in panel.groupby("symbol")}
        print(f"reused panel {panel_csv}: {len(panel)} symbol-days")
        panels = None
    else:
        panels = []
        coverage = {}
    INDEX_FILEMAP = {"set_bk": "^SET.BK", "set50_bk": "^SET50.BK",
                     "set100_bk": "^SET100.BK", "mai_bk": "^MAI.BK",
                     "tdex_bk": "TDEX.BK"}
    for f in ([] if panels is None else files):
        stem = f.name[:-7]          # e.g. aav_bk / set100_bk
        sym = INDEX_FILEMAP.get(stem, stem.upper().replace("_BK", ".BK"))
        p = build_symbol_panel(f)
        if p.empty:
            continue
        p["symbol"] = sym
        panels.append(p)
        coverage[sym] = {"days": int(len(p)),
                         "first": str(p["date"].min().date()),
                         "last": str(p["date"].max().date())}
    if panels is not None:
        panel = pd.concat(panels, ignore_index=True)
    stock_syms = [s for s in coverage
                  if not s.startswith("^") and s != "TDEX.BK"]
    turnover = load_turnover(data, stock_syms)
    panel_path = outdir / "session-intraday-day-panel.csv"
    if args.write_panel or (panel_csv and panels is not None):
        slim_panel(panel).to_csv(panel_path, index=False)
        print(f"wrote {panel_path}")

    print(f"panel: {panel['symbol'].nunique()} symbols, "
          f"{len(panel)} symbol-days, "
          f"{panel['date'].min().date()}..{panel['date'].max().date()}")

    results = {
        "schema_version": "session-intraday-baseline/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "card": "trading-session-intraday-god-baseline",
        "data": {
            "intraday_dir": str(intra),
            "interval": "1h primary (15m/5m too short for standalone verdicts)",
            "symbols": len(coverage),
            "symbol_days": int(len(panel)),
            "span": [str(panel["date"].min().date()),
                     str(panel["date"].max().date())],
            "coverage_short_history": {
                s: coverage[s] for s in coverage
                if coverage[s]["days"] < MIN_DAYS},
        },
        "session_model": {
            "timezone": "Asia/Bangkok (ICT, UTC+7)",
            "calendar": "SET equities: open auction ~09:55-10:00, "
                        "trading I 10:00-12:30, intermission, pre-open II "
                        "13:30-T2(~14:25-14:30), trading II ~14:30-16:30, "
                        "closing auction 16:30-T3(16:35-16:40)",
            "window_defs": "see module docstring",
        },
        "cost_model": {
            "per_side": COST_SIDE,
            "round_trip_same_day": COST_RT,
            "illiq_sensitivity_rt": COST_RT_ILLIQ,
            "note": "registry convention 0.15%/side; neglect-tier names "
                    "likely worse (spread+impact) — see q5",
        },
        "method": {
            "is_oos": f"split-half by date at {SPLIT_FRAC} quantile; "
                      "edge must keep sign in both halves",
            "significance": "|t|>=2 full-sample for 'signal'; else 'hint'",
            "multiple_testing": "7 questions x ~4-8 variants each; "
                                "verdicts require split-half agreement, "
                                "not just full-sample t",
            "lookahead": "all predictors dated at decision time; global "
                         "overnight uses last completed foreign session "
                         "strictly before SET date",
        },
    }

    print("Q1 first-part -> pm ...")
    results["q1_first_part_predicts_pm"] = q1_first_part_predicts_pm(panel)
    print("Q2 breadth weak-vs-strong ...")
    results["q2_breadth"] = q2_breadth_weak_vs_strong(panel)
    print("Q3 jump continuation/fade ...")
    results["q3_jumps"] = q3_jump_continuation_fade(panel)
    print("Q4 close -> next ...")
    results["q4_close_next"] = q4_close_predicts_next(panel)
    print("Q5 liquidity split ...")
    results["q5_liquidity"] = q5_liquidity_split(panel, turnover)
    print("Q6 global overnight ...")
    results["q6_global"] = q6_global_context(panel, data)
    print("Q7 oracle vs rules ...")
    results["q7_oracle"] = q7_oracle_vs_rules(panel, turnover)

    out_json = outdir / "session-intraday-baseline.json"
    out_json.write_text(json.dumps(results, indent=2) + "\n")
    print(f"wrote {out_json}")



if __name__ == "__main__":
    main()
