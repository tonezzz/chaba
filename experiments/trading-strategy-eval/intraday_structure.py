#!/usr/bin/env python3
"""Intraday structure screen — card signal-geom-intraday (OPS-2579),
program edge-exhaust-signal-geometry.

Three cheap structural tests on the set_intraday archive (1h ~2y,
15m ~2mo, 5m ~1mo, 106 series = 5 indexes + TDEX + ~100 stocks)
plus the gold lab's intraday legs (GC=F, USDTHB -> goldTHB):

1. Intraday seasonality — mean return and volatility by ICT
   hour-of-day for an equal-weight top-20-liquid SET proxy, the five
   indexes, and the pooled stock cross-section (clustered_edge
   day-collapsed t-stats). Gold legs get the same hour profile on
   their own clocks (GC=F per UTC hour, goldTHB per ICT hour).

2. Volatility signature — per-period return stdev vs sampling
   interval on log-log axes, from non-overlapping returns inside
   continuous runs (session gaps/lunch break excluded, so no
   overnight contamination). OLS slope: ~0.5 = diffusive;
   <0.5 = microstructure noise / bid-ask bounce dominating fine
   scales; steeper = staleness/zero-volume flattening fine returns.
   Computed per symbol on the common 5m window, re-checked on the
   15m window; gold legs at their native finest shared frequency.

3. Overnight gap vs intraday drift — per stock and per index on 1h:
   on_ret = open(10:00 ICT bar)/prev close(16:00 ICT bar) - 1,
   oc_ret = close(16:00)/open(10:00) - 1. Extends the 2026-12-14
   index-level decomposition
   (docs/reports/2026-12-14-set-overnight-intraday-decomposition.md)
   to the stock cross-section and to goldTHB on SET-session-aligned
   windows (open = 03:00 UTC bar ~10:00 ICT, close = 09:00 UTC bar
   ~17:00 ICT — ~20min past the 16:40 SET close, documented slop).

Honesty conventions (same as the sibling screens):
  * day-level clustering — symbol-days on one date are correlated;
    pooled t-stats are anti-conservative, clustered_edge collapses
    to one obs per day
  * split-half sign check anywhere a "signal" is claimed
  * survivorship caveat: universe is current SET100 PIT members

Run:
  python3 experiments/trading-strategy-eval/intraday_structure.py \
    --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
    --out docs/reports/edge-exhaust
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from clustered_edge import daily_collapsed_edge, day_baselines  # noqa: E402

ICT = "Asia/Bangkok"
INDEX_FILES = {"set_bk", "set50_bk", "set100_bk", "mai_bk", "tdex_bk"}
INDEX_NAMES = ["set", "set50", "set100", "mai", "tdex"]
INDEX_KEY = {f"{n}_bk": n for n in INDEX_NAMES}
L20_N = 20
NW_LAG = 5                     # weekly-ish autocorrelation in daily diffs
MIN_FREQ_OBS = 15              # min blocks for a vol-signature freq
MIN_FREQS = 4                  # min freqs for an OLS slope


# ---------------------------------------------------------------- io

def load_bars(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    df["ts"] = pd.to_datetime(df["ts"], unit="s", utc=True)
    return df.sort_values("ts").reset_index(drop=True)


def ict_parts(ts_utc: pd.Series):
    ict = ts_utc.dt.tz_convert(ICT)
    return ict.dt.date.astype(str), ict.dt.hour.astype(int)


# ------------------------------------------------- 1. hour seasonality

def hour_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Per-bar rows: date, hour (ICT), oc_ret (bar open->close).

    Only on-the-hour bars (minute == 0) — the rare 16:30 closing-auction
    print is a distinct slot and would contaminate hour 16."""
    df = df.copy()
    df["date"], df["hour"] = ict_parts(df["ts"])
    df = df[df["ts"].dt.tz_convert(ICT).dt.minute == 0]
    df["oc_ret"] = df["close"] / df["open"] - 1.0
    return df[["date", "hour", "oc_ret"]].dropna()


def hour_stats(long_df: pd.DataFrame, label: str) -> dict:
    """long_df: rows (date, hour, oc_ret[, sym]).

    Returns per-hour mean/vol plus clustered_edge vs the day's
    all-hours baseline. When `sym` present, signals pool across
    symbols (day-collapsed = cross-sectional mean); otherwise the
    series is single-name and collapse is trivial.
    """
    out = {}
    base_pairs = [(d, r) for d, r in zip(long_df["date"], long_df["oc_ret"])]
    baseline = day_baselines(base_pairs)
    for h in sorted(long_df["hour"].unique()):
        sub = long_df[long_df["hour"] == h]
        rets = sub["oc_ret"].to_numpy()
        nz = rets[rets != 0]
        # clustered edge: one signal set per hour, pooled rows
        pairs = list(zip(sub["date"], sub["oc_ret"]))
        ce = daily_collapsed_edge(pairs, baseline, nw_lag=NW_LAG)
        out[str(h)] = {
            "label": label, "hour": int(h),
            "n": int(len(rets)), "n_days": int(sub["date"].nunique()),
            "mean_bp": float(np.mean(rets) * 1e4),
            "std_bp": float(np.std(rets, ddof=1) * 1e4),
            "hit": float((rets > 0).mean()),
            "zero_frac": float((rets == 0).mean()),
            "mean_bp_ex0": (float(np.mean(nz) * 1e4)
                            if len(nz) else None),
            "hit_ex0": (float((nz > 0).mean()) if len(nz) else None),
            "edge_bp": float(ce["edge"] * 1e4) if np.isfinite(ce["edge"]) else None,
            "t": float(ce["t"]) if np.isfinite(ce["t"]) else None,
            "p": float(ce["p"]) if np.isfinite(ce["p"]) else None,
        }
    return out


# --------------------------------------------------- 2. vol signature

def vol_signature(df: pd.DataFrame, base_min: int,
                  mults=(1, 2, 3, 6, 12, 24, 48)) -> dict:
    """log-log slope of per-period stdev vs sampling interval.

    Returns are log close-to-close inside runs of bars exactly
    base_min apart (session gaps break runs). k-bar returns are
    non-overlapping sums of k consecutive base returns within a run.
    """
    ts = df["ts"].values.astype("datetime64[s]").astype(np.int64)
    c = np.log(df["close"].to_numpy(dtype=float))
    dt = np.diff(ts)
    r = np.diff(c)
    ok = dt == base_min * 60
    idx = np.flatnonzero(ok)
    if len(idx) < MIN_FREQ_OBS * 2:
        return {"ok": False, "reason": f"too few base bars ({len(idx)})"}
    runs = np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1)
    pts = []
    for k in mults:
        vals = []
        for run in runs:
            m = len(run) // k
            if m:
                # reshape trick: sum consecutive blocks of k returns
                seg = r[run[: m * k]].reshape(m, k).sum(axis=1)
                vals.extend(seg.tolist())
        if len(vals) >= MIN_FREQ_OBS:
            sig = float(np.std(np.asarray(vals), ddof=1))
            if sig > 0:
                pts.append({"min": base_min * k, "n": len(vals),
                            "sigma": sig})
    if len(pts) < MIN_FREQS:
        return {"ok": False,
                "reason": f"only {len(pts)} usable freqs",
                "points": pts}
    x = np.log([p["min"] for p in pts])
    y = np.log([p["sigma"] for p in pts])
    slope, intercept = np.polyfit(x, y, 1)
    yhat = slope * x + intercept
    ss_res = float(np.sum((y - yhat) ** 2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else float("nan")
    return {"ok": True, "base_min": base_min,
            "slope": float(slope), "r2": float(r2),
            "points": [{"min": p["min"], "n": p["n"],
                        "sigma_bp": p["sigma"] * 1e4} for p in pts]}


def summarize_slopes(results: dict[str, dict], key: str = "slope") -> dict:
    vals = np.array([v[key] for v in results.values()
                     if isinstance(v, dict) and v.get("ok")
                     and np.isfinite(v.get(key, np.nan))])
    if len(vals) == 0:
        return {"n": 0}
    return {"n": int(len(vals)),
            "median": float(np.median(vals)),
            "q25": float(np.percentile(vals, 25)),
            "q75": float(np.percentile(vals, 75)),
            "mean": float(vals.mean())}


# ------------------------------------------- 3. overnight / intraday

def day_oc_decomp(df: pd.DataFrame) -> pd.DataFrame:
    """One row per ICT trading day: on_ret, oc_ret, cc_ret.

    open = open of the 10:00 ICT bar, close = close of the 16:00 ICT
    bar (bars are ICT period-start labels; the 16:00 bar's last trade
    is the ~16:35-16:40 close auction)."""
    d = df.copy()
    d["date"], d["hour"] = ict_parts(d["ts"])
    piv_o = d.pivot_table(index="date", columns="hour",
                          values="open", aggfunc="first")
    piv_c = d.pivot_table(index="date", columns="hour",
                          values="close", aggfunc="last")
    if 10 not in piv_o.columns or 16 not in piv_c.columns:
        return pd.DataFrame(columns=["on_ret", "oc_ret", "cc_ret"])
    day = pd.DataFrame({
        "open": piv_o[10], "close": piv_c[16],
    }).dropna()
    day["on_ret"] = day["open"] / day["close"].shift(1) - 1.0
    day["oc_ret"] = day["close"] / day["open"] - 1.0
    day["cc_ret"] = day["close"] / day["close"].shift(1) - 1.0
    return day.dropna(subset=["on_ret", "oc_ret"])


def decomp_stats(day: pd.DataFrame, label: str) -> dict:
    on, oc = day["on_ret"].to_numpy(), day["oc_ret"].to_numpy()
    n = len(day)
    # Newey-West t on daily mean (non-overlapping daily obs, lag 5
    # covers weekly seasonality)
    def nw_t(x, lag=NW_LAG):
        x = np.asarray(x, dtype=float)
        m = x.mean()
        u = x - m
        s2 = np.sum(u * u) / n
        for l in range(1, min(lag, n - 1) + 1):
            w = 1 - l / (lag + 1)
            s2 += 2 * w * np.sum(u[l:] * u[:-l]) / n
        se = math.sqrt(s2 / n)
        return float(m / se) if se > 0 else float("nan")
    return {
        "label": label, "days": int(n),
        "first": str(day.index[0])[:10], "last": str(day.index[-1])[:10],
        "on_bp_day": float(on.mean() * 1e4), "on_hit": float((on > 0).mean()),
        "on_t": nw_t(on),
        "oc_bp_day": float(oc.mean() * 1e4), "oc_hit": float((oc > 0).mean()),
        "oc_t": nw_t(oc),
        "on_cum": float((1 + on).prod() - 1),
        "oc_cum": float((1 + oc).prod() - 1),
        "cc_cum": float((1 + day["cc_ret"]).prod() - 1),
    }


def split_half(day: pd.DataFrame) -> dict:
    mid = len(day) // 2
    out = {}
    for name, sub in [("H1", day.iloc[:mid]), ("H2", day.iloc[mid:])]:
        out[name] = {"on_bp": float(sub["on_ret"].mean() * 1e4),
                     "oc_bp": float(sub["oc_ret"].mean() * 1e4),
                     "n": int(len(sub))}
    return out


# ------------------------------------------------------------- gold

def load_gold(data: Path):
    """GC=F (gold USD proxy) + USDTHB 1h -> inner-joined goldTHB frame
    carrying product open/close (px_o/px_c)."""
    gc = load_bars(data / "gc_f_1h.csv")
    thb = load_bars(data / "thb_x_1h.csv")
    j = gc[["ts", "open", "close"]].merge(
        thb[["ts", "open", "close"]].rename(
            columns={"open": "thb_open", "close": "thb_close"}),
        on="ts", how="inner")
    j["px_o"] = j["open"] * j["thb_open"]
    j["px_c"] = j["close"] * j["thb_close"]
    return gc, thb, j


def goldthb_day_decomp(j: pd.DataFrame, cal_dates) -> pd.DataFrame:
    """SET-session-aligned daily decomposition of goldTHB.

    day_open  = px_o of the 03:00 UTC bar  (~10:00 ICT)
    day_close = px_c of the 09:00 UTC bar (~17:00 ICT; SET window
                ends ~16:40 — ~20min of post-close gold included)
    Restrict to dates present in the SET calendar."""
    d = j.copy()
    d["utc_h"] = d["ts"].dt.hour
    need = d[d["utc_h"].isin([3, 9])]
    need = need.assign(date=need["ts"].dt.tz_convert(ICT)
                       .dt.date.astype(str))
    op = need[need["utc_h"] == 3].set_index("date")["px_o"]
    cl = need[need["utc_h"] == 9].set_index("date")
    day = pd.DataFrame({"open": op, "close": cl["px_c"]}).dropna()
    day = day[day.index.isin(set(cal_dates))]
    day["on_ret"] = day["open"] / day["close"].shift(1) - 1.0
    day["oc_ret"] = day["close"] / day["open"] - 1.0
    day["cc_ret"] = day["close"] / day["close"].shift(1) - 1.0
    return day.dropna(subset=["on_ret", "oc_ret"])


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, required=True,
                    help="lab data dir (contains set_intraday/ + gold CSVs)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--l20", type=int, default=L20_N)
    args = ap.parse_args()

    sdir = args.data / "set_intraday"
    files = sorted(sdir.glob("*_1h.csv"))
    names = [f.name[:-len("_1h.csv")] for f in files]
    stocks = [n for n in names if n not in INDEX_FILES]
    indexes = {INDEX_KEY[n]: load_bars(f) for n, f in zip(names, files)
               if n in INDEX_FILES}
    stock_1h = {n: load_bars(f) for n, f in zip(names, files)
                if n not in INDEX_FILES}

    result = {"generated": str(pd.Timestamp.now(tz="UTC")),
              "data": str(args.data), "n_series_1h": len(files),
              "n_stocks": len(stocks), "indexes": INDEX_NAMES}

    # ---- liquidity ranking -> equal-weight top-N proxy -------------
    turnover = {}
    for n, df in stock_1h.items():
        d = df.copy()
        d["date"], _ = ict_parts(d["ts"])
        d["turn"] = d["close"] * d["volume"]
        per_day = d.groupby("date")["turn"].sum()
        per_day = per_day[per_day.index.notna()]
        if len(per_day) >= 60:
            turnover[n] = float(per_day.median())
    ranked = sorted(turnover, key=turnover.get, reverse=True)
    l20 = ranked[: args.l20]
    result["l20"] = {"n": len(l20), "members": l20,
                     "min_turnover_thb": turnover[l20[-1]] if l20 else None,
                     "max_turnover_thb": turnover[l20[0]] if l20 else None}

    # ---- build panels ----------------------------------------------
    # per-bar oc returns panel for stocks (ts x sym)
    oc_panels = {}
    for n in l20:
        h = hour_frame(stock_1h[n])
        oc_panels[n] = h.set_index(["date", "hour"])["oc_ret"]
    # EW proxy: mean oc_ret across members per (date,hour)
    proxy_oc = pd.DataFrame(oc_panels).mean(axis=1)  # MultiIndex
    proxy_long = proxy_oc.rename("oc_ret").reset_index()
    proxy_long.columns = ["date", "hour", "oc_ret"]

    # pooled stock frame for clustered hour stats (all stocks, not just L20)
    pooled_parts = []
    for n, df in stock_1h.items():
        h = hour_frame(df)
        h["sym"] = n
        pooled_parts.append(h)
    pooled = pd.concat(pooled_parts, ignore_index=True)

    # ---- 1. hour seasonality ----------------------------------------
    hours = {}
    hours["set_l20"] = hour_stats(proxy_long, "set_l20")
    for n, df in indexes.items():
        hours[f"idx_{n}"] = hour_stats(hour_frame(df), f"idx_{n}")
    # pooled cross-section: run per-hour on pooled frame; for baseline
    # use all pooled bars (any hour) — collapse handles per-day mean.
    hours["stocks_pooled"] = hour_stats(pooled[["date", "hour", "oc_ret"]],
                                      "stocks_pooled")
    # per-symbol hour means -> distribution of hour-10 vs hour-16 etc.
    sym_hour_mean = pooled.groupby(["sym", "hour"])["oc_ret"].mean().unstack()
    result["hour_sym_median_bp"] = {
        str(int(h)): float(sym_hour_mean[h].median() * 1e4)
        for h in sym_hour_mean.columns}
    result["hour_sym_pos_frac"] = {
        str(int(h)): float((sym_hour_mean[h] > 0).mean())
        for h in sym_hour_mean.columns}
    result["hours"] = hours

    # ---- 2. vol signature --------------------------------------------
    # signature needs per-symbol bars (runs break at session gaps);
    # pooling symbols would bridge unrelated timelines.
    sig = {}
    sig["indexes"] = {}
    for n in INDEX_NAMES:
        f5 = sdir / f"{n}_bk_5m.csv"
        f15 = sdir / f"{n}_bk_15m.csv"
        ent = {}
        if f5.exists():
            ent["5m"] = vol_signature(load_bars(f5), base_min=5)
        if f15.exists():
            ent["15m"] = vol_signature(load_bars(f15), base_min=15,
                                       mults=(1, 2, 4, 8, 16))
        sig["indexes"][n] = ent
    sig["stocks"] = {}
    for n in stocks:
        ent = {}
        f5 = sdir / f"{n}_5m.csv"
        f15 = sdir / f"{n}_15m.csv"
        if f5.exists():
            ent["5m"] = vol_signature(load_bars(f5), base_min=5)
        if f15.exists():
            ent["15m"] = vol_signature(load_bars(f15), base_min=15,
                                       mults=(1, 2, 4, 8, 16))
        sig["stocks"][n] = ent
    # gold legs
    sig["gold"] = {}
    gc5 = args.data / "gc_f_5m.csv"
    thb15 = args.data / "thb_x_15m.csv"
    if gc5.exists():
        sig["gold"]["gc_f"] = {"5m": vol_signature(load_bars(gc5), 5)}
    if thb15.exists():
        sig["gold"]["thb_x"] = {"15m": vol_signature(load_bars(thb15), 15,
                                                    mults=(1, 2, 4, 8, 16))}
    # goldTHB at 15m: resample gc_f 5m -> 15m, join thb_x 15m
    goldthb_sig = None
    if gc5.exists() and thb15.exists():
        gc5df = load_bars(gc5)
        g15 = (gc5df.set_index("ts")
               .resample("15min")
               .agg({"open": "first", "high": "max", "low": "min",
                     "close": "last", "volume": "sum"})
               .dropna(subset=["close"]).reset_index())
        thb15df = load_bars(thb15)
        jj = g15[["ts", "close"]].merge(
            thb15df[["ts", "close"]].rename(columns={"close": "t"}),
            on="ts", how="inner")
        jj["px"] = jj["close"] * jj["t"]
        goldthb_bars = jj[["ts"]].copy()
        goldthb_bars["open"] = jj["px"]
        goldthb_bars["close"] = jj["px"]
        goldthb_bars["high"] = jj["px"]
        goldthb_bars["low"] = jj["px"]
        goldthb_bars["volume"] = 0.0
        goldthb_sig = vol_signature(goldthb_bars, 15,
                                    mults=(1, 2, 4, 8, 16))
    if goldthb_sig:
        sig["gold"]["goldthb_15m"] = goldthb_sig
    result["vol_signature"] = sig
    result["vol_signature_summary"] = {
        "stocks_5m": summarize_slopes(
            {k: v.get("5m", {}) for k, v in sig["stocks"].items()}),
        "stocks_15m": summarize_slopes(
            {k: v.get("15m", {}) for k, v in sig["stocks"].items()}),
        "indexes_5m": summarize_slopes(
            {k: v.get("5m", {}) for k, v in sig["indexes"].items()}),
        "indexes_15m": summarize_slopes(
            {k: v.get("15m", {}) for k, v in sig["indexes"].items()}),
        "gold": {k: (v.get("5m") or v.get("15m") or
                     (v if "slope" in v else {}))
                 for k, v in sig["gold"].items()},
    }

    # ---- 3. overnight vs intraday ------------------------------------
    decomp = {"indexes": {}, "stocks": {}, "gold": {}}
    for n in INDEX_NAMES:
        day = day_oc_decomp(indexes[n])
        decomp["indexes"][n] = decomp_stats(day, f"idx_{n}") | {
            "split_half": split_half(day)}
    stock_days = {}
    stock_stats = []
    for n, df in stock_1h.items():
        day = day_oc_decomp(df)
        if len(day) < 100:
            continue
        stock_days[n] = day
        st = decomp_stats(day, n)
        st["on_minus_oc_bp"] = st["on_bp_day"] - st["oc_bp_day"]
        stock_stats.append(st)
    sdf = pd.DataFrame(stock_stats)
    decomp["stocks"] = {
        "n": int(len(sdf)),
        "on_bp_day_median": float(sdf["on_bp_day"].median()),
        "oc_bp_day_median": float(sdf["oc_bp_day"].median()),
        "on_hit_median": float(sdf["on_hit"].median()),
        "oc_hit_median": float(sdf["oc_hit"].median()),
        "frac_on_gt_oc": float((sdf["on_minus_oc_bp"] > 0).mean()),
        "frac_on_pos": float((sdf["on_bp_day"] > 0).mean()),
        "frac_oc_pos": float((sdf["oc_bp_day"] > 0).mean()),
        "on_bp_day_mean": float(sdf["on_bp_day"].mean()),
        "oc_bp_day_mean": float(sdf["oc_bp_day"].mean()),
        "worst5": sdf.nsmallest(5, "on_bp_day")["label"].tolist(),
        "best5": sdf.nlargest(5, "on_bp_day")["label"].tolist(),
    }
    # market-aggregate daily series (cross-sectional mean) for t-stats
    if stock_days:
        all_days = pd.concat({n: d[["on_ret", "oc_ret", "cc_ret"]]
                              for n, d in stock_days.items()},
                             names=["sym", "date"]).reset_index()
        mkt = all_days.groupby("date")[["on_ret", "oc_ret", "cc_ret"]].mean()
        decomp["stocks"]["market_agg"] = decomp_stats(
            mkt.rename_axis("date"), "stocks_mkt_agg") | {
            "split_half": split_half(mkt)}
    # gold legs
    gc, thb, j = load_gold(args.data)
    # goldTHB day decomp on SET calendar
    set_dates = pd.Index(sorted(set(
        day_oc_decomp(indexes["set"]).index.astype(str))))
    gday = goldthb_day_decomp(j, set_dates)
    decomp["gold"]["goldthb_setaligned"] = decomp_stats(gday, "goldthb") | {
        "split_half": split_half(gday)}
    # gc_f alone on UTC days for reference
    gc_d = gc.copy()
    gc_d["date"] = gc_d["ts"].dt.date.astype(str)
    gc_day = gc_d.pivot_table(index="date", values="open",
                              aggfunc="first").join(
        gc_d.pivot_table(index="date", values="close",
                         aggfunc="last")).dropna()
    gc_day.columns = ["open", "close"]
    gc_day["on_ret"] = gc_day["open"] / gc_day["close"].shift(1) - 1
    gc_day["oc_ret"] = gc_day["close"] / gc_day["open"] - 1
    gc_day["cc_ret"] = gc_day["close"] / gc_day["close"].shift(1) - 1
    gc_day = gc_day.dropna(subset=["on_ret", "oc_ret"])
    decomp["gold"]["gc_f_utcdays"] = decomp_stats(gc_day, "gc_f") | {
        "split_half": split_half(gc_day)}
    # thb_x alone on UTC days
    thb_d = thb.copy()
    thb_d["date"] = thb_d["ts"].dt.date.astype(str)
    thb_day = thb_d.pivot_table(index="date", values="open",
                                aggfunc="first").join(
        thb_d.pivot_table(index="date", values="close",
                          aggfunc="last")).dropna()
    thb_day.columns = ["open", "close"]
    thb_day["on_ret"] = thb_day["open"] / thb_day["close"].shift(1) - 1
    thb_day["oc_ret"] = thb_day["close"] / thb_day["open"] - 1
    thb_day["cc_ret"] = thb_day["close"] / thb_day["close"].shift(1) - 1
    thb_day = thb_day.dropna(subset=["on_ret", "oc_ret"])
    decomp["gold"]["thb_x_utcdays"] = decomp_stats(thb_day, "thb_x") | {
        "split_half": split_half(thb_day)}
    result["decomp"] = decomp

    # ---- gold hour profiles ------------------------------------------
    # gc_f per UTC hour oc returns
    g = gc.copy()
    g["hour_utc"] = g["ts"].dt.hour
    g["oc"] = g["close"] / g["open"] - 1.0
    ghours = {}
    for h, sub in g.groupby("hour_utc"):
        r = sub["oc"].to_numpy()
        ghours[str(int(h))] = {
            "n": int(len(r)), "mean_bp": float(r.mean() * 1e4),
            "std_bp": float(r.std(ddof=1) * 1e4),
            "hit": float((r > 0).mean()),
            "zero_frac": float((r == 0).mean())}
    result["gold_hours_gc_f_utc"] = ghours

    # goldTHB per-ICT-hour oc returns on the joined product frame
    jj = j.copy()
    jj["date"], jj["hour"] = ict_parts(jj["ts"])
    jj["oc"] = jj["px_c"] / jj["px_o"] - 1.0
    gh = {}
    for h, sub in jj.groupby("hour"):
        r = sub["oc"].to_numpy()
        gh[str(int(h))] = {"n": int(len(r)),
                           "mean_bp": float(r.mean() * 1e4),
                           "std_bp": float(r.std(ddof=1) * 1e4),
                           "hit": float((r > 0).mean()),
                           "zero_frac": float((r == 0).mean())}
    result["gold_hours_goldthb_ict"] = gh

    # ---- write --------------------------------------------------------
    args.out.mkdir(parents=True, exist_ok=True)
    stem = "intraday-structure-2026-12-15"
    (args.out / f"{stem}.json").write_text(json.dumps(result, indent=1))
    # hour grid csv
    rows = []
    for series, hd in hours.items():
        for h, st in hd.items():
            rows.append({"series": series, "hour_ict": st["hour"],
                         "n": st["n"], "n_days": st["n_days"],
                         "mean_bp": st["mean_bp"], "std_bp": st["std_bp"],
                         "hit": st["hit"], "zero_frac": st["zero_frac"],
                         "mean_bp_ex0": st["mean_bp_ex0"],
                         "hit_ex0": st["hit_ex0"],
                         "edge_bp": st["edge_bp"],
                         "t": st["t"], "p": st["p"]})
    pd.DataFrame(rows).to_csv(args.out / f"{stem}-hours.csv", index=False)
    print(json.dumps({"wrote": str(args.out / f"{stem}.json"),
                      "l20": result["l20"]["members"][:5],
                      "n_stocks": result["n_stocks"]}, indent=1))


if __name__ == "__main__":
    main()
