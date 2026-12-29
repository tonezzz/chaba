#!/usr/bin/env python3
"""SET investor-flow direction dig (card set-investor-flow-direction-dig-072c65).

Question: do SET investor-flow features predict return DIRECTION?
Spec asked for per-stock net foreign/institutional/local buy-sell pressure
(level + change + z-score vs trailing year) vs fwd 1d/5d/10d returns on the
set_pit_stocks panel, decile lift + Spearman IC, conditioned on jump scores.

DATA REALITY (verified 2026-12-29 against the shared tier):
  * set-foreign-trade.csv      — MONTHLY market-level foreign buy/sell on SET,
                                 Million Baht, 1995-01..2026-11 (~383 obs).
                                 Only adequately-powered flow series.
  * set-investor-type-wayback-*— ~26 daily MARKET-level investor-type net
                                 snapshots in 4 clusters (2022-05, 2022-12,
                                 2023-02, 2023-03); no denominators for the
                                 chart5d rows -> net-share intensity only.
  * set_nvdr_stock_daily.csv   — per-symbol NVDR buy/sell, but only
                                 2026-12-18..2026-12-25 (6 sessions, ~490 syms).
                                 Forward-only accumulation; no history.
  * set_short_sales_daily.csv  — per-symbol short-sale stats, same 6 sessions.
  * settrade_flow/*.jsonl      — settrade biglot + shortsales collector output,
                                 2 sessions (2026-12-24/25), job accruing daily.
  * set_jump_risk_scores{,_up,_dn}.csv — daily per-symbol jump-hazard scores
                                 2000-01..2026-12-25 (covers the NVDR window).

There is NO daily per-stock investor-flow history — the specced study cannot
run as written. This script runs every feasible variant and emits the evidence
for the report. Advisory only; no trading action.

Run:
  python3 set_investor_flow_dig.py --data "$DATA_DIR/gold-thb-usd-causality/data" \
      --out docs/reports/trading-strategy-eval/set-investor-flow-2026-12-28.json
"""
import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

HORIZONS = (1, 5, 10)


# ---------------------------------------------------------------- panel ----
def load_panel(data: Path):
    """Return (closes DataFrame date x symbol, ret DataFrame)."""
    pdir = data / "set_pit_stocks"
    cols = {}
    for p in sorted(pdir.glob("*.csv")):
        df = pd.read_csv(p, usecols=["date", "close"], parse_dates=["date"])
        cols[p.stem] = df.set_index("date")["close"]
    px = pd.DataFrame(cols).sort_index()
    px = px.loc[:, ~px.columns.duplicated()]
    ret = px.pct_change(fill_method=None)
    return px, ret


def basket_fwd(px: pd.DataFrame, k: int) -> pd.Series:
    """Equal-weight basket close-to-close fwd k-trading-day return per date."""
    fwd = px.shift(-k) / px - 1.0
    return fwd.mean(axis=1, skipna=True)


def last_td_of_month(cal: pd.DatetimeIndex, year: int, month: int):
    """Last panel trading day inside calendar month (None if absent)."""
    end = pd.Timestamp(year=year, month=month, day=1) + pd.offsets.MonthEnd(0)
    start = pd.Timestamp(year=year, month=month, day=1)
    mask = (cal >= start) & (cal <= end)
    if not mask.any():
        return None
    return cal[mask][-1]


def month_add(ts: pd.Timestamp, n: int) -> pd.Timestamp:
    return ts + pd.offsets.MonthBegin(n)


# ------------------------------------------------------- stats helpers ----
def spearman(x, y):
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    m = np.isfinite(x) & np.isfinite(y)
    if m.sum() < 8:
        return None
    r, _ = stats.spearmanr(x[m], y[m])
    return float(r)


def decile_stats(feat, fwd, ndec=10):
    """Top-minus-bottom decile mean fwd (bp) + per-decile means + n."""
    df = pd.DataFrame({"f": feat, "r": fwd}).dropna()
    if len(df) < ndec * 5:
        return None
    df["d"] = pd.qcut(df["f"].rank(method="first"), ndec, labels=False)
    means = df.groupby("d")["r"].mean()
    return {
        "n": int(len(df)),
        "spread_bp": float((means.iloc[-1] - means.iloc[0]) * 1e4),
        "decile_means_bp": [round(float(v * 1e4), 2) for v in means.values],
        "p_pos_top": float((df[df.d == ndec - 1].r > 0).mean()),
        "p_pos_bot": float((df[df.d == 0].r > 0).mean()),
    }


def eval_pairs(feat, fwd):
    ic = spearman(feat, fwd)
    ds = decile_stats(feat, fwd)
    out = {"ic": ic}
    if ds:
        out.update(ds)
    return out


def fmt_cell(v):
    if v is None:
        return "  n/a "
    return f"{v:+.4f}" if isinstance(v, float) else str(v)


# ------------------------------------------------- monthly foreign flow ----
def monthly_foreign_flow(data: Path, px: pd.DataFrame):
    ft = pd.read_csv(data / "set-foreign-trade.csv", parse_dates=["date"])
    ft = ft.dropna(subset=["set_buy_mbath", "set_sell_mbath"]).copy()
    ft["month"] = ft["date"].dt.to_period("M")
    ft = ft.sort_values("month")

    buy = ft.set_buy_mbath.values
    sell = ft.set_sell_mbath.values
    net = buy - sell
    tot = buy + sell
    net_int = net / tot

    def zscore_trail(x, win, minp):
        out = np.full(len(x), np.nan)
        for i in range(len(x)):
            lo = max(0, i - win + 1)
            w = x[lo:i + 1]
            w = w[np.isfinite(w)]
            if len(w) >= minp and np.std(w) > 0:
                out[i] = (x[i] - w.mean()) / w.std(ddof=1)
        return out

    feats = {
        "net_int": net_int,
        "chg1": pd.Series(net_int).diff().values,
        "mom3": pd.Series(net_int).rolling(3, min_periods=1).sum().values,
        "fz12": zscore_trail(net_int, 12, 6),
        "fz24": zscore_trail(net_int, 24, 12),
    }
    months = list(ft["month"])
    cal = px.index

    fwd = {k: basket_fwd(px, k) for k in HORIZONS}

    results = {}
    for timing in ("mom_end", "pub15", "lag1"):
        sig_dates = []
        for m in months:
            p = m.to_timestamp()
            if timing == "mom_end":
                sd = last_td_of_month(cal, p.year, p.month)
            elif timing == "pub15":
                # realistic publication lag: monthly SET stats publish ~2
                # weeks after month-end -> first trading day >= 15th of t+1
                np_ = month_add(p, 1)
                pub = pd.Timestamp(np_.year, np_.month, 15)
                after = cal[cal >= pub]
                sd = after[0] if len(after) else None
            else:
                np_ = month_add(p, 1)
                sd = last_td_of_month(cal, np_.year, np_.month)
            sig_dates.append(sd)
        for fname, fvals in feats.items():
            for k in HORIZONS:
                xs, ys, yrs = [], [], []
                for m, sd, fv in zip(months, sig_dates, fvals):
                    if sd is None or sd not in fwd[k].index:
                        continue
                    y = fwd[k].loc[sd]
                    if np.isfinite(y) and np.isfinite(fv):
                        xs.append(fv)
                        ys.append(y)
                        yrs.append(m.year)
                key = f"{fname}|{timing}|fwd{k}"
                cell = eval_pairs(xs, ys)
                if timing == "pub15" and cell:
                    # per-year IC stability (nominal — months autocorrelated)
                    yics = {}
                    for yr in sorted(set(yrs)):
                        xi = [x for x, yy in zip(xs, yrs) if yy == yr]
                        yi = [y for y, yy in zip(ys, yrs) if yy == yr]
                        ic = spearman(xi, yi)
                        if ic is not None:
                            yics[str(yr)] = round(ic, 3)
                    if yics:
                        vals = list(yics.values())
                        cell["ic_by_year"] = yics
                        cell["ic_years_pos"] = int(sum(v > 0 for v in vals))
                        cell["ic_years_n"] = len(vals)
                results[key] = cell

    # sign accuracy: does sign(net_int) match sign(fwd1)?
    xs, ys = [], []
    for m, sd in zip(months, [last_td_of_month(cal, mm.to_timestamp().year, mm.to_timestamp().month) for mm in months]):
        if sd is not None and sd in fwd[1].index:
            y = fwd[1].loc[sd]
            if np.isfinite(y) and np.isfinite(net_int[months.index(m)]):
                xs.append(np.sign(net_int[months.index(m)]))
                ys.append(np.sign(y))
    sign_acc = float(np.mean(np.array(xs) * np.array(ys) > 0)) if xs else None

    # jump-activity conditioning (market level): split months by cross-
    # sectional mean |ret| tercile, re-run headline feature net_int|lag1|fwd5.
    mret = ret_mean_abs_by_month(px.pct_change(fill_method=None))
    cond = {}
    for terc, label in ((0, "low"), (2, "high")):
        xs, ys = [], []
        for i, m in enumerate(months):
            p = m.to_timestamp()
            np_ = month_add(p, 1)
            sd = last_td_of_month(cal, np_.year, np_.month)
            if sd is None or sd not in fwd[5].index or m not in mret.index:
                continue
            if int(mret.loc[m]) != terc:
                continue
            y = fwd[5].loc[sd]
            if np.isfinite(y) and np.isfinite(net_int[i]):
                xs.append(net_int[i])
                ys.append(y)
        cond[label] = eval_pairs(xs, ys)

    return {
        "n_months": int(len(ft)),
        "first_month": str(months[0]),
        "last_month": str(months[-1]),
        "cells": results,
        "sign_acc_fwd1_mom_end": sign_acc,
        "jump_activity_conditioning": cond,
    }


def ret_mean_abs_by_month(ret: pd.DataFrame):
    """Cross-sectional mean |daily ret| per calendar month -> tercile 0/1/2."""
    s = ret.abs().mean(axis=1)
    per_m = s.groupby(s.index.to_period("M")).mean()
    try:
        terc = pd.qcut(per_m.rank(method="first"), 3, labels=[0, 1, 2])
    except ValueError:
        terc = pd.Series(1, index=per_m.index)
    return terc


# ------------------------------------------------ wayback daily investor ---
def wayback_daily(data: Path, px: pd.DataFrame):
    net = pd.read_csv(data / "set-investor-type-wayback-net.csv", parse_dates=["date"])
    net = net[net.market == "SET"].sort_values("date")
    # foreign net share of gross type-imbalance (scale-free, no turnover denom)
    cols = ["institution_net_b", "proprietary_net_b", "foreign_net_b", "individual_net_b"]
    gross = net[cols].abs().sum(axis=1)
    net["foreign_share"] = net.foreign_net_b / gross.replace(0, np.nan)
    # z vs sample (n=26 -> descriptive only)
    for c in ["foreign_net_b", "institution_net_b", "proprietary_net_b",
              "individual_net_b", "foreign_share"]:
        mu, sd = net[c].mean(), net[c].std(ddof=1)
        net[c + "_z"] = (net[c] - mu) / sd if sd else np.nan

    cal = px.index
    fwd = {k: basket_fwd(px, k) for k in HORIZONS}
    res = {}
    for feat in ["foreign_net_b", "foreign_net_b_z", "foreign_share", "foreign_share_z",
                 "institution_net_b", "institution_net_b_z",
                 "individual_net_b", "individual_net_b_z",
                 "proprietary_net_b_z"]:
        for k in HORIZONS:
            xs, ys = [], []
            for _, r in net.iterrows():
                d = r.date
                if d in fwd[k].index and np.isfinite(fwd[k].loc[d]) and np.isfinite(r[feat]):
                    xs.append(r[feat])
                    ys.append(fwd[k].loc[d])
            res[f"{feat}|fwd{k}"] = eval_pairs(xs, ys)
    # sign hit-rate of foreign_net vs fwd1
    xs = np.sign(net.foreign_net_b.values)
    ys = []
    for _, r in net.iterrows():
        ys.append(np.sign(fwd[1].loc[r.date]) if r.date in fwd[1].index else np.nan)
    m = np.isfinite(ys)
    sign_acc = float(np.mean(xs[m] * np.array(ys)[m] > 0)) if m.any() else None
    # cluster structure: contiguous runs = ~4 independent eras
    dates = pd.to_datetime(net.date)
    gaps = dates.diff().dt.days.fillna(0)
    clusters = int((gaps > 10).sum()) + 1
    return {
        "n_days": int(len(net)),
        "first": str(dates.min().date()),
        "last": str(dates.max().date()),
        "clusters_approx": clusters,
        "cells": res,
        "sign_acc_fwd1": sign_acc,
    }


# --------------------------------------------- per-stock NVDR window ------
def per_stock_window(data: Path, px: pd.DataFrame, kind: str):
    """kind in {'nvdr','shortsales'}: per-day cross-sectional IC vs fwd returns
    plus jump-score conditioning for the 6-session window."""
    if kind == "nvdr":
        df = pd.read_csv(data / "set_nvdr_stock_daily.csv", parse_dates=["date"])
        df = df.rename(columns={"date": "date"})
        # intensity = net_value / total_value ; level = net_value
        df["feat_int"] = df.net_value / df.total_value.replace(0, np.nan)
        df["feat_lvl"] = df.net_value
        df["feat_chg"] = df.groupby("symbol")["feat_int"].diff()
        # trailing-window z of intensity (20 obs, min 10) — NOT the
        # specced trailing-YEAR z: only ~1mo of per-stock flow history
        # exists even after the --backfill-nvdr run; documented proxy.
        g_int = df.groupby("symbol")["feat_int"]
        rmean = g_int.transform(
            lambda s: s.shift(1).rolling(20, min_periods=10).mean())
        rstd = g_int.transform(
            lambda s: s.shift(1).rolling(20, min_periods=10).std(ddof=1))
        df["feat_z20"] = ((df.feat_int - rmean) / rstd).replace(
            [np.inf, -np.inf], np.nan)
        # market-cap-normalized flow: NVDR net THB / (paid-up shares x
        # close). paid_up_capital_shares comes from set_nvdr_outstanding;
        # close is joined per signal date below -> feat_mcap post-hoc.
        out = pd.read_csv(data / "set_nvdr_outstanding.csv",
                          parse_dates=["date"])
        out = out[["date", "symbol", "paid_up_capital_shares"]]
        df = df.merge(out.drop_duplicates(["date", "symbol"]),
                      on=["date", "symbol"], how="left")
        feat_cols = ["feat_int", "feat_lvl", "feat_chg", "feat_z20"]
        extra_num = ["net_value", "paid_up_capital_shares"]
    else:
        df = pd.read_csv(data / "set_short_sales_daily.csv", parse_dates=["trading_date"])
        df = df.rename(columns={"trading_date": "date"})
        df["feat_int"] = df.percent_volume / 100.0
        df["feat_lvl"] = df.total_short_position
        df["feat_chg"] = df.groupby("symbol")["feat_int"].diff()
        feat_cols = ["feat_int", "feat_lvl", "feat_chg"]
        extra_num = []

    dates = sorted(df.date.unique())
    cal_pos = {d: i for i, d in enumerate(px.index)}
    px = px.sort_index()

    # fwd returns per symbol for each signal date
    recs = []
    for d in dates:
        i = cal_pos.get(pd.Timestamp(d))
        if i is None:
            continue
        sub = df[df.date == d]
        for k in HORIZONS:
            j = i + k
            if j >= len(px.index):
                continue
            d2 = px.index[j]
            fut = px.loc[d2]
            cur = px.loc[pd.Timestamp(d)]
            fr = (fut / cur - 1.0)
            for _, r in sub.iterrows():
                sym = r["symbol"]
                if sym not in px.columns:
                    continue
                y = fr.get(sym, np.nan)
                if not np.isfinite(y):
                    continue
                rec = {"date": pd.Timestamp(d), "symbol": sym, "h": k, "fwd": y,
                       "close": cur.get(sym, np.nan)}
                for fc in feat_cols:
                    rec[fc] = r[fc]
                for c in extra_num:
                    rec[c] = r.get(c, np.nan)
                recs.append(rec)
    R = pd.DataFrame(recs)

    eval_feats = list(feat_cols)
    if kind == "nvdr" and {"net_value", "paid_up_capital_shares",
                           "close"}.issubset(R.columns):
        R["feat_mcap"] = (R.net_value
                          / (R.paid_up_capital_shares * R.close)
                          ).replace([np.inf, -np.inf], np.nan)
        eval_feats.append("feat_mcap")

    out = {"kind": kind, "n_symbol_days": int(len(df)),
           "dates": [str(pd.Timestamp(d).date()) for d in dates],
           "cells": {}, "per_day_ic": {}}

    for fc in eval_feats:
        for k in HORIZONS:
            sub = R[(R.h == k)].dropna(subset=[fc, "fwd"])
            # per-day ICs then mean
            ics = []
            for d, g in sub.groupby("date"):
                ic = spearman(g[fc], g.fwd)
                if ic is not None:
                    ics.append(ic)
            # pooled decile spread within day
            parts = []
            for d, g in sub.groupby("date"):
                gg = g.copy()
                if len(gg) < 50:
                    continue
                gg["dec"] = pd.qcut(gg[fc].rank(method="first"), 10,
                                    labels=False, duplicates="drop")
                parts.append(gg)
            spread = None
            if parts:
                P = pd.concat(parts)
                dm = P.groupby("dec").fwd.mean()
                if len(dm) == 10:
                    spread = float((dm.iloc[-1] - dm.iloc[0]) * 1e4)
            out["cells"][f"{fc}|fwd{k}"] = {
                "n": int(len(sub)),
                "ic_mean_per_day": float(np.mean(ics)) if ics else None,
                "ic_days": [round(float(v), 4) for v in ics],
                "decile_spread_bp": spread,
            }

    # ---- jump conditioning (NVDR only has enough rows; shortsales too) ----
    js = pd.read_csv(data / "set_jump_risk_scores.csv", parse_dates=["date"],
                     usecols=["date", "symbol", "score_h5"])
    ju = pd.read_csv(data / "set_jump_risk_scores_up.csv", parse_dates=["date"],
                     usecols=["date", "symbol", "score_h5"]).rename(
        columns={"score_h5": "score_up"})
    jd = pd.read_csv(data / "set_jump_risk_scores_dn.csv", parse_dates=["date"],
                     usecols=["date", "symbol", "score_h5"]).rename(
        columns={"score_h5": "score_dn"})
    jmp = js.merge(ju, on=["date", "symbol"]).merge(jd, on=["date", "symbol"])
    jmp["updn_imb"] = jmp.score_up - jmp.score_dn

    base = R[R.h == 1].merge(
        jmp[["date", "symbol", "score_h5", "updn_imb"]],
        on=["date", "symbol"], how="inner")

    def cond_block(mask, base):
        g = base[mask(base)]
        blk = {"n": int(len(g))}
        if len(g) < 30:
            blk["note"] = "insufficient n"
            return blk
        blk["ic_nvdr_int_vs_fwd1"] = spearman(g.feat_int, g.fwd)
        pos = g[g.feat_int > 0]
        neg = g[g.feat_int < 0]
        blk["p_pos_given_netbuy"] = float((pos.fwd > 0).mean()) if len(pos) else None
        blk["p_pos_given_netsell"] = float((neg.fwd > 0).mean()) if len(neg) else None
        blk["mean_fwd_bp_netbuy"] = float(pos.fwd.mean() * 1e4) if len(pos) else None
        blk["mean_fwd_bp_netsell"] = float(neg.fwd.mean() * 1e4) if len(neg) else None
        # directional resolution: does nvdr sign agree with fwd sign more
        # often inside high-jump subset?
        s = np.sign(g.feat_int) * np.sign(g.fwd)
        blk["sign_agree_rate"] = float((s > 0).mean())
        return blk

    # high magnitude-risk: score_h5 top tercile within each date
    base["jh_terc"] = base.groupby("date").score_h5.transform(
        lambda s: pd.qcut(s.rank(method="first"), 3, labels=[0, 1, 2]))
    # directional jump risk: |updn_imb| top tercile within each date
    base["imb_abs"] = base.updn_imb.abs()
    base["imb_terc"] = base.groupby("date").imb_abs.transform(
        lambda s: pd.qcut(s.rank(method="first"), 3, labels=[0, 1, 2]))

    out["jump_conditioning_fwd1"] = {
        "all": cond_block(lambda b: np.ones(len(b), bool), base),
        "high_jump_mag": cond_block(lambda b: b.jh_terc == 2, base),
        "low_jump_mag": cond_block(lambda b: b.jh_terc == 0, base),
        "high_dir_risk": cond_block(lambda b: b.imb_terc == 2, base),
        "low_dir_risk": cond_block(lambda b: b.imb_terc == 0, base),
    }
    # agreement with imbalance direction inside high dir-risk
    hi = base[base.imb_terc == 2]
    if len(hi) >= 30:
        agree = np.sign(hi.feat_int) == np.sign(hi.updn_imb)
        out["jump_conditioning_fwd1"]["high_dir_risk"]["nvdr_agrees_with_imbalance"] = {
            "agree_rate": float(agree.mean()),
            "fwd1_mean_bp_agree": float(hi[agree].fwd.mean() * 1e4),
            "fwd1_mean_bp_disagree": float(hi[~agree].fwd.mean() * 1e4),
            "n_agree": int(agree.sum()), "n_disagree": int((~agree).sum()),
        }

    # ---- big-move-day conditioning on the FULL cross-section ----
    # jump scores only cover ~29 names; |same-day ret| top-tercile per date
    # is the broad "jump day" proxy for all NVDR symbols.
    ret1 = px.pct_change(fill_method=None)
    b = R[R.h == 1].copy()
    rets = []
    for _, r in b.iterrows():
        try:
            rets.append(ret1.at[r.date, r.symbol])
        except KeyError:
            rets.append(np.nan)
    b["day_ret"] = rets
    b = b[np.isfinite(b.day_ret)]
    b["bm_terc"] = b.groupby("date").day_ret.apply(
        lambda s: pd.qcut(s.abs().rank(method="first"), 3, labels=[0, 1, 2])
    ).reset_index(level=0, drop=True)

    def bm_block(mask):
        g = b[mask(b)]
        blk = {"n": int(len(g))}
        if len(g) < 30:
            blk["note"] = "insufficient n"
            return blk
        blk["ic_feat_int_vs_fwd1"] = spearman(g.feat_int, g.fwd)
        pos, neg = g[g.feat_int > 0], g[g.feat_int < 0]
        blk["p_pos_given_netbuy"] = float((pos.fwd > 0).mean()) if len(pos) else None
        blk["p_pos_given_netsell"] = float((neg.fwd > 0).mean()) if len(neg) else None
        blk["mean_fwd_bp_netbuy"] = float(pos.fwd.mean() * 1e4) if len(pos) else None
        blk["mean_fwd_bp_netsell"] = float(neg.fwd.mean() * 1e4) if len(neg) else None
        s = np.sign(g.feat_int) * np.sign(g.fwd)
        blk["sign_agree_rate"] = float((s > 0).mean())
        # does NVDR flow agree with the day's move direction?
        agree = np.sign(g.feat_int) == np.sign(g.day_ret)
        blk["flow_agrees_with_daymove"] = float(agree.mean())
        return blk

    out["bigmove_day_conditioning_fwd1"] = {
        "all": bm_block(lambda x: np.ones(len(x), bool)),
        "bigmove_days": bm_block(lambda x: x.bm_terc == 2),
        "calm_days": bm_block(lambda x: x.bm_terc == 0),
    }
    return out


# ------------------------------------- accrued investor-type flow ------
def accrued_investor_type(flow_dir: Path, data: Path, px: pd.DataFrame):
    """set_flow_daily.csv + set_flow_monthly_api.csv — forward-accrual
    investor-type net flow (all 4 classes, net THB) written by
    experiments/fdi-sector-impact/research/fetch_set_investor_type.py
    (set-flow-daily job, armed ~2026-12-19). Daily rows are true daily
    net (the chart endpoint's trailing-5d window upserts by date);
    monthly rows are period=1Y monthly points. SET market only — MAI is
    too thin and shares the same signal.

    Coverage at 2026-12-29 pull: 10 daily obs (2026-12-14..12-28) and
    13 monthly obs (2025-12..2026-12) — both POST the 2025-11-16
    investor-type composition break, internally consistent. n this
    small is anecdote grade; measured anyway because these were the
    last unmeasured feasible cells (canonical-only until OPS-3588
    mirrors them to the tier)."""
    daily_path = flow_dir / "set_flow_daily.csv"
    monthly_path = flow_dir / "set_flow_monthly_api.csv"
    if not daily_path.exists() and not monthly_path.exists():
        return {"note": "set_flow_*.csv not found — canonical-only on "
                        "tony-dell until OPS-3588 tier-mirrors them"}
    TYPES = ["institution", "proprietary", "foreign", "individual"]
    fwd = {k: basket_fwd(px, k) for k in HORIZONS}
    cal = px.index
    out = {"source": "set_flow_daily.csv + set_flow_monthly_api.csv "
                     "(fetch_set_investor_type.py, set-flow-daily job)",
           "caveat": "n=10 daily / n=13 monthly obs — anecdote grade; "
                     "series starts 2025-12, after the 2025-11-16 "
                     "investor-type composition break"}

    def share_feats(df):
        """df: date x type net_thb -> per-type feature frames."""
        gross = df[TYPES].abs().sum(axis=1).replace(0, np.nan)
        share = df[TYPES].div(gross, axis=0)
        return share

    # ---- daily ----
    if daily_path.exists():
        d = pd.read_csv(daily_path, parse_dates=["date"])
        d = d[d.market == "SET"]
        piv = d.pivot_table(index="date", columns="investor_type",
                            values="net_thb", aggfunc="sum").sort_index()
        piv = piv.reindex(columns=TYPES)
        sh = share_feats(piv)
        cells = {}
        for t in TYPES:
            s = sh[t].dropna()
            if len(s) < 8:
                continue
            feats = {
                "share": s,
                "chg1": s.diff(),
                "z_full": (s - s.mean()) / s.std(ddof=1),
            }
            for fname, fv in feats.items():
                for k in HORIZONS:
                    xs, ys = [], []
                    for dt, v in fv.items():
                        if dt in fwd[k].index and np.isfinite(fwd[k].loc[dt]) \
                                and np.isfinite(v):
                            xs.append(v)
                            ys.append(fwd[k].loc[dt])
                    cells[f"{t}|{fname}|fwd{k}"] = eval_pairs(xs, ys)
        out["daily"] = {
            "n_days": int(len(piv)),
            "first": str(piv.index.min().date()),
            "last": str(piv.index.max().date()),
            "note": "signal date = flow date (EOD-known); panel ends "
                    "2026-12-25 so the 12-28 obs drops out of fwd cells",
            "cells": cells,
        }

    # ---- monthly (pub15 timing, same convention as monthly_foreign_flow)
    if monthly_path.exists():
        m = pd.read_csv(monthly_path, parse_dates=["date"])
        m = m[m.market == "SET"].copy()
        m["month"] = m["date"].dt.to_period("M")
        piv = m.pivot_table(index="month", columns="investor_type",
                            values="net_thb", aggfunc="sum").sort_index()
        piv = piv.reindex(columns=TYPES)
        sh = share_feats(piv)
        cells = {}
        for t in TYPES:
            s = sh[t].dropna()
            if len(s) < 8:
                continue
            # z vs PRIOR months only (shift(1) expanding, no look-ahead)
            sprior = s.shift(1)
            mu = sprior.expanding(min_periods=5).mean()
            sd = sprior.expanding(min_periods=5).std(ddof=1)
            z_prior = ((s - mu) / sd).replace([np.inf, -np.inf], np.nan)
            feats = {
                "share": s,
                "chg1": s.diff(),
                "mom3": s.rolling(3, min_periods=1).sum(),
                "z_prior": z_prior,
            }
            for fname, fv in feats.items():
                for k in HORIZONS:
                    xs, ys = [], []
                    for per, v in fv.items():
                        if not np.isfinite(v):
                            continue
                        p = per.to_timestamp()
                        np_ = month_add(p, 1)
                        pub = pd.Timestamp(np_.year, np_.month, 15)
                        after = cal[cal >= pub]
                        if not len(after):
                            continue
                        sd_ = after[0]
                        if sd_ in fwd[k].index and np.isfinite(fwd[k].loc[sd_]):
                            xs.append(v)
                            ys.append(fwd[k].loc[sd_])
                    cells[f"{t}|{fname}|pub15|fwd{k}"] = eval_pairs(xs, ys)
        # cross-check vs set-foreign-trade.csv foreign net (different
        # methodology — investor-type chart vs SET foreign buy/sell stat)
        xval = None
        try:
            ft = pd.read_csv(data / "set-foreign-trade.csv",
                             parse_dates=["date"])
            ft["month"] = ft["date"].dt.to_period("M")
            ft = ft.dropna(subset=["set_buy_mbath", "set_sell_mbath"])
            ft["net"] = ft.set_buy_mbath - ft.set_sell_mbath
            fnet = ft.groupby("month")["net"].sum()
            fforeign = m[m.investor_type == "foreign"].groupby(
                "month").net_thb.sum()
            both = pd.concat([fforeign.rename("api"),
                              fnet.rename("ft")], axis=1).dropna()
            if len(both) >= 6:
                xval = {"n_months": int(len(both)),
                        "spearman": spearman(both.api, both.ft),
                        "months": [str(x) for x in both.index]}
        except Exception as e:  # noqa: BLE001
            xval = {"error": str(e)}
        out["monthly"] = {
            "n_months": int(len(piv)),
            "first": str(piv.index.min()),
            "last": str(piv.index.max()),
            "cells": cells,
            "foreign_vs_set_foreign_trade_check": xval,
        }
    return out


# ------------------------------------------------- settrade_flow jsonl ----
def settrade_flow(data: Path, px: pd.DataFrame):
    fdir = data / "settrade_flow"
    out = {}
    cal_pos = {d: i for i, d in enumerate(px.index)}
    px = px.sort_index()
    for feed in ("biglot", "shortsales"):
        rows = []
        for p in sorted(fdir.glob(f"{feed}_*.jsonl")):
            for line in open(p):
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
        if not rows:
            continue
        df = pd.DataFrame(rows)
        df["date"] = pd.to_datetime(df.trade_date)
        val_col = "value" if "value" in df.columns else None
        df["feat"] = df[val_col] if val_col else df.volume
        recs = []
        for d, g in df.groupby("date"):
            i = cal_pos.get(d)
            if i is None or i + 1 >= len(px.index):
                continue
            cur, fut = px.loc[d], px.loc[px.index[i + 1]]
            fr = fut / cur - 1.0
            for _, r in g.iterrows():
                sym = r["symbol"]
                if sym in px.columns and np.isfinite(fr.get(sym, np.nan)):
                    recs.append({"feat": r.feat, "fwd": fr[sym]})
        R = pd.DataFrame(recs)
        out[feed] = {
            "n_symbol_days": int(len(df)),
            "dates": sorted(str(d.date()) for d in df.date.unique()),
            "fwd1": eval_pairs(R.feat, R.fwd) if len(R) else None,
        }
    return out


# ------------------------------------------------------------------ main --
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.environ.get(
        "DATA_DIR", "") + "/gold-thb-usd-causality/data")
    ap.add_argument("--flow-dir", default=None,
                    help="dir holding set_flow_daily.csv / "
                         "set_flow_monthly_api.csv (default: --data, "
                         "else experiments/fdi-sector-impact/data)")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    data = Path(args.data)
    if not (data / "set_pit_stocks").is_dir():
        # fallback: canonical exec-checkout layout
        data = Path(__file__).resolve().parents[1] / "gold-thb-usd-causality" / "data"
    print(f"[dig] data={data}", file=sys.stderr)

    flow_dir = Path(args.flow_dir) if args.flow_dir else data
    if not (flow_dir / "set_flow_daily.csv").exists():
        alt = (Path(__file__).resolve().parents[1]
               / "fdi-sector-impact" / "data")
        if (alt / "set_flow_daily.csv").exists():
            flow_dir = alt
    print(f"[dig] flow_dir={flow_dir}", file=sys.stderr)

    px, ret = load_panel(data)
    print(f"[dig] panel: {px.shape[0]} days x {px.shape[1]} syms "
          f"{px.index[0].date()}..{px.index[-1].date()}", file=sys.stderr)

    result = {
        "card": "set-investor-flow-direction-dig-072c65",
        "generated": str(pd.Timestamp.now()),
        "horizons_td": list(HORIZONS),
        "data_dir": str(data),
        "panel": {"days": int(px.shape[0]), "symbols": int(px.shape[1]),
                  "first": str(px.index[0].date()), "last": str(px.index[-1].date())},
        "monthly_foreign_flow": monthly_foreign_flow(data, px),
        "wayback_daily_investor_type": wayback_daily(data, px),
        "nvdr_per_stock": per_stock_window(data, px, "nvdr"),
        "short_sales": per_stock_window(data, px, "shortsales"),
        "accrued_investor_type_flow": accrued_investor_type(flow_dir, data, px),
        "settrade_flow": settrade_flow(data, px),
        "verdict_summary": (
            "Specced per-stock daily investor-flow history does not exist "
            "beyond the ~1-month set.or.th API window (NVDR/short-sales "
            "accrue forward-only from 2026-12-18; --backfill-nvdr reaches "
            "~1mo — 18 sessions 2026-11-30..12-28 as of 2026-12-29; "
            "investor-type daily is market-level trailing-5d; wayback is "
            "27 scattered days 2022-23). Only powered series = monthly "
            "foreign trade 1995->2026-11: weak positive pooled IC at "
            "realistic publication lag (fz24 pub15 IC +0.10/+0.10/+0.09 "
            "at fwd1/5/10d) but per-year sign ~coin-flip and consistent "
            "with prior OPS-2625 finding that forward corr is return "
            "autocorrelation, not flow information. 18-session NVDR "
            "per-stock window: fwd1 IC ~0.00-0.04 nil, fwd5 weak +0.02, "
            "fwd10 mixed; feat_z20 (trailing-20obs proxy for the "
            "specced trailing-year z) +0.04/+0.08 on 6/2 daily ICs = "
            "anecdote; flow does NOT resolve jump direction "
            "(sign-agree 0.40-0.55 in high-jump subsets vs 0.5 null; "
            "earlier 6d high-jump contrarian cell did not replicate). "
            "Direction-signal candidate: UNPROVEN — needs ~60+ "
            "sessions of accrued per-stock flow (OPS-3588 backfill + "
            "forward accrual) before a real test."
        ),
    }

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1, default=str))
    print(f"[dig] wrote {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
