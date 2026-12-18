#!/usr/bin/env python3
"""SET foreign-flow INDEX-LEVEL timing study — card
foreign-flow-signal-on-set-do-net-buys-s-b67e07 (OPS-2625).

Sibling coverage (same data, ran 2026-12-18):
  * experiments/fdi-sector-impact/research/flow_study.py
    (card lab-set-foreign-flow-signal) — CROSS-SECTIONAL sector-basket
    excess vs SET: signal survives; index level NULL; regime-gate
    interaction NULL on basket excess.
  * experiments/fdi-sector-impact/research/flow_rotation_overlay.py
    (card lab-flow-rotation-overlay) — rotation overlay vs SET50 BH:
    monitor-only.
This script covers what those did NOT: absolute index-level timing,
explicit lead-lag direction (does flow lead returns or chase them?),
decile/threshold tables on raw index returns, regime6m-gate x flow
interaction on the INDEX, and a veto-overlay counterfactual on the
actual sector-mom12 paper ledger (the card's "flow-confirmation veto"
spec).

DATA (all gitignored, copied from tony-dell live checkout):
  data/set-foreign-trade.csv            monthly SET foreign buy/sell,
                                       M THB, 1995-01..2026-11 (383)
  data/set.csv / set50.csv / set100.csv daily index bars
  data/set_sector_mom12_regime6m_ledger.csv
       ~/set-eval/paper/ledger_sector_sector-mom12_mom12_regime6m.csv
       (mark-only monthly ledger, 2007-01..2026-12, 239 rows)
  data/set-investor-type-wayback*.csv/json — investor-type snapshots

ALIGNMENT (publication-honest):
  setmktstat monthly flow for month t publishes ~weeks into t+1, so at
  the end of month t+1 the freshest knowable flow is month t. A
  month-end decision then earns month t+2. We call this lag=pub
  (primary). lag=opt assumes flow_t is usable for month t+1 returns
  (optimistic bound, kept for comparability with the literature).
  In code: feature at flow-month i predicts index return at i+1 (opt)
  or i+2 (pub).

FEATURES (identical conventions to flow_study.py):
  net_int = (buy-sell)/(buy+sell)         scale-free monthly intensity
  mom3    = sum(net_int, trailing 3m)     card's "3m cumulative flow"
  fz12/fz24 = z-score of net_int vs trailing 12/24m (min_periods half)

TESTS:
  T1 lead-lag: corr(feature_t, index_ret_{t+k}), k in -3..+3, per
     index; circular-shifted-flow placebo (k in 12..36m, B=300) null.
  T2 decile tables: feature decile -> next-window index return,
     opt+pub lags; spread D10-D1 with shifted-flow placebo p_beat.
  T3 regime6m x flow: 2x2 cells (gate up/down x fz24 sign) on SET and
     SET50 fwd returns + OLS ret ~ regime + fz24 + interaction.
  T4 sector-mom12 veto overlay: counterfactual eq on the real ledger.
     Knowable flow at ledger month-end M = flow month M-1. Vetoes:
       V1 fz24 < -1.0 | V2 mom3 < 0 | V3 net_int < 0  -> force flat.
     Cost model replicates set_sector_paper.py (COST=0.15% x |dw|,
     full-book transitions = 1.0). Baseline reconstruction is asserted
     against ledger eq. Placebo: circular flow shift 12..36m, B=300.

Outputs (data/, gitignored):
  set_flow_index_leadlag.csv, set_flow_index_deciles.csv,
  set_flow_regime6m.csv, set_flow_mom12_veto.json/.csv

Run: python3 research/set_foreign_flow_index.py [--boot 300] [--seed 11]
"""
import argparse
import json
import math
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(ROOT)
DATA = os.path.join(EXP, "data")

FLOW_CSV = os.path.join(DATA, "set-foreign-trade.csv")
INDEX_CSVS = {"SET": "set.csv", "SET50": "set50.csv",
              "SET100": "set100.csv"}
LEDGER_CSV = os.path.join(DATA, "set_sector_mom12_regime6m_ledger.csv")

COST = 0.0015            # set_sector_paper.py convention
Z_WINDOWS = (12, 24)
LAGS = {"opt": 1, "pub": 2}     # feature month i -> return month i+lag
DECILE_N = 10
BOOT = 300


# ---------------------------------------------------------------- flow --
def build_flow():
    df = pd.read_csv(FLOW_CSV, parse_dates=["date"])
    df = df.set_index("date").sort_index()
    buy = df["set_buy_mbath"].astype(float)
    sell = df["set_sell_mbath"].astype(float)
    f = pd.DataFrame(index=df.index)
    f["net_mbath"] = buy - sell
    f["gross_mbath"] = buy + sell
    f["net_int"] = f["net_mbath"] / f["gross_mbath"]
    f["mom3"] = f["net_int"].rolling(3, min_periods=3).sum()
    for w in Z_WINDOWS:
        mu = f["net_int"].rolling(w, min_periods=max(6, w // 2)).mean()
        sd = f["net_int"].rolling(w, min_periods=max(6, w // 2)).std(ddof=1)
        f[f"fz{w}"] = (f["net_int"] - mu) / sd
    return f


def shift_flow(flow_f, seed, rep):
    """Circular-shift net_int by k in [12,36] months, recompute features."""
    rng = np.random.default_rng(seed + rep)
    k = int(rng.integers(12, 37))
    f = flow_f.copy()
    f["net_int"] = np.roll(flow_f["net_int"].values, k)
    f["mom3"] = f["net_int"].rolling(3, min_periods=3).sum()
    for w in Z_WINDOWS:
        mu = f["net_int"].rolling(w, min_periods=max(6, w // 2)).mean()
        sd = f["net_int"].rolling(w, min_periods=max(6, w // 2)).std(ddof=1)
        f[f"fz{w}"] = (f["net_int"] - mu) / sd
    return f


# ------------------------------------------------------------- returns --
def monthly_index_returns(csv_name):
    """Month-end close-to-close simple returns, indexed by month-start
    Timestamp (same grid as the flow file)."""
    px = pd.read_csv(os.path.join(DATA, csv_name), parse_dates=["date"])
    px = px.set_index("date")["close"].astype(float).sort_index()
    me = px.groupby(px.index.to_period("M")).tail(1)   # last day / month
    # drop a trailing INCOMPLETE month (data ends mid-month)
    pend = me.index[-1].to_period("M").to_timestamp(how="end")
    if me.index[-1].normalize() < pend.normalize():
        me = me.iloc[:-1]
    r = me.pct_change()
    r.index = r.index.to_period("M").to_timestamp()
    return r.rename(csv_name)


def regime6m_states(set_ret):
    """sector-mom12 convention: month is 'up' when SET trailing-6m
    compounded monthly return > 0, known at that month-end."""
    mom6 = (1 + set_ret.fillna(0)).rolling(6).apply(
        np.prod, raw=True) - 1
    return (mom6 > 0)


# ----------------------------------------------------------------- T1 ---
def leadlag_table(flow_f, rets_by_idx, boot, seed):
    """corr(feature_t, ret_{t+k}) for k=-3..+3 per index."""
    feats = ["net_int", "mom3", "fz12", "fz24"]
    rows = []
    for idx_name, r in rets_by_idx.items():
        common = flow_f.index.intersection(r.dropna().index)
        for feat in feats:
            x = flow_f[feat].reindex(common)
            for k in range(-3, 4):
                y = r.shift(-k).reindex(common)   # ret_{t+k}
                d = pd.concat([x, y], axis=1).dropna()
                d.columns = ["x", "y"]
                if len(d) < 60:
                    continue
                pear = float(d["x"].corr(d["y"], method="pearson"))
                spear = float(d["x"].corr(d["y"], method="spearman"))
                n = int(len(d))
                t = pear * math.sqrt(n - 2) / math.sqrt(max(1e-12, 1 - pear**2))
                rows.append({"index": idx_name, "feature": feat,
                             "lag_k": k, "n": n,
                             "pearson": round(pear, 4),
                             "spearman": round(spear, 4),
                             "t_approx": round(t, 2)})
    ll = pd.DataFrame(rows)
    ll.to_csv(os.path.join(DATA, "set_flow_index_leadlag.csv"),
              index=False)

    # placebo: circular flow shift -> null dist of pearson per cell
    nulls = {}
    for rep in range(boot):
        sf = shift_flow(flow_f, seed, rep)
        for idx_name, r in rets_by_idx.items():
            common = flow_f.index.intersection(r.dropna().index)
            for feat in feats:
                x = sf[feat].reindex(common)
                for k in (-2, -1, 0, 1, 2, 3):
                    y = r.shift(-k).reindex(common)
                    d = pd.concat([x, y], axis=1).dropna()
                    if len(d) < 60:
                        continue
                    key = (idx_name, feat, k)
                    nulls.setdefault(key, []).append(
                        float(d.iloc[:, 0].corr(d.iloc[:, 1])))
        if (rep + 1) % 50 == 0:
            print(f"  leadlag placebo {rep+1}/{boot}", flush=True)
    pl = []
    for (idx_name, feat, k), dist in nulls.items():
        real = ll[(ll["index"] == idx_name)
                  & (ll["feature"] == feat)
                  & (ll["lag_k"] == k)]["pearson"]
        if len(real) == 0:
            continue
        rv = float(real.iloc[0])
        dist = np.array(dist)
        pl.append({"index": idx_name, "feature": feat, "lag_k": k,
                   "real": rv,
                   "null_mean": round(float(dist.mean()), 4),
                   "null_sd": round(float(dist.std()), 4),
                   "pctile": round(float((dist >= rv).mean()), 4)})
    pldf = pd.DataFrame(pl)
    pldf.to_csv(os.path.join(DATA, "set_flow_index_leadlag_placebo.csv"),
                index=False)
    return ll, pldf


# ----------------------------------------------------------------- T2 ---
def decile_cells(flow_f, r, lag, boot, seed):
    """Decile of feature -> forward index return. Returns rows +
    placebo spread distribution."""
    rows = []
    spreads = {}
    step = 1 if lag == "opt" else 2      # opt->ret_{i+1}, pub->ret_{i+2}
    y_all = r.shift(-step)
    for feat in ["net_int", "mom3", "fz12", "fz24"]:
        x = flow_f[feat]
        y = y_all
        d = pd.concat([x.rename("x"), y.rename("y")], axis=1).dropna()
        d = d[np.isfinite(d["x"]) & np.isfinite(d["y"])]
        if len(d) < 120:
            continue
        try:
            d["dec"] = pd.qcut(d["x"], DECILE_N, labels=False,
                               duplicates="drop")
        except ValueError:
            continue
        for dec in sorted(d["dec"].unique()):
            sub = d[d["dec"] == dec]
            rows.append({"feature": feat, "lag": lag,
                         "decile": int(dec) + 1,
                         "x_range": [round(float(sub["x"].min()), 4),
                                     round(float(sub["x"].max()), 4)],
                         "n": int(len(sub)),
                         "mean_ret": round(float(sub["y"].mean()), 5),
                         "median_ret": round(float(sub["y"].median()), 5),
                         "up_rate": round(float((sub["y"] > 0).mean()), 4)})
        g = d.groupby("dec")["y"].mean()
        if len(g) >= 2:
            spreads[feat] = float(g.max() - g.min())
    return rows, spreads


def decile_study(flow_f, rets_by_idx, boot, seed):
    all_rows = []
    real_spreads = {}   # (idx, feat, lag) -> spread
    for idx_name, r in rets_by_idx.items():
        for lag in ("opt", "pub"):
            rows, spreads = decile_cells(flow_f, r, lag, boot, seed)
            for row in rows:
                row["index"] = idx_name
                all_rows.append(row)
            for feat, sp in spreads.items():
                real_spreads[(idx_name, feat, lag)] = sp
    df = pd.DataFrame(all_rows)
    df.to_csv(os.path.join(DATA, "set_flow_index_deciles.csv"),
              index=False)

    # placebo: shifted flow -> spread distribution per cell
    pl = {k: [] for k in real_spreads}
    for rep in range(boot):
        sf = shift_flow(flow_f, seed, rep)
        for idx_name, r in rets_by_idx.items():
            for lag in ("opt", "pub"):
                _, spreads = decile_cells(sf, r, lag, 0, seed)
                for feat, sp in spreads.items():
                    pl[(idx_name, feat, lag)].append(sp)
        if (rep + 1) % 50 == 0:
            print(f"  decile placebo {rep+1}/{boot}", flush=True)
    out = []
    for (idx_name, feat, lag), sp in real_spreads.items():
        dist = np.array(pl.get((idx_name, feat, lag), []))
        if len(dist) == 0:
            continue
        out.append({"index": idx_name, "feature": feat, "lag": lag,
                    "spread": round(sp, 5),
                    "null_mean": round(float(dist.mean()), 5),
                    "null_sd": round(float(dist.std()), 5),
                    "p_beat": round(float((dist >= sp).mean()), 4)})
    pdf = pd.DataFrame(out)
    pdf.to_csv(os.path.join(DATA, "set_flow_index_deciles_placebo.csv"),
               index=False)
    return df, pdf


# ----------------------------------------------------------------- T3 ---
def regime_study(flow_f, rets_by_idx):
    """regime6m x flow 2x2 + OLS interaction, per index, pub lag."""
    set_ret = rets_by_idx["SET"]
    reg = regime6m_states(set_ret)          # state known at month-end m
    rows = []
    ols_rows = []
    for idx_name, r in rets_by_idx.items():
        step = LAGS["pub"]
        y = r.shift(-step)
        fz = flow_f["fz24"]
        d = pd.concat([y.rename("y"), fz.rename("fz")], axis=1).dropna()
        d = d[np.isfinite(d["y"]) & np.isfinite(d["fz"])]
        # regime state known at the DECISION month-end. pub lag: flow_t
        # is knowable at end of t+1, decision then earns ret_{t+2}; the
        # regime6m state usable at that decision uses SET returns
        # through t+1 -> reg.shift(-1) aligned to flow month t.
        reg_al = reg.shift(-1).reindex(d.index)
        d["reg_up"] = reg_al.values
        d = d.dropna(subset=["reg_up"])
        for up in (True, False):
            for pos in (True, False):
                sub = d[(d["reg_up"] == up) & ((d["fz"] > 0) == pos)]
                if len(sub) < 15:
                    continue
                rows.append({"index": idx_name,
                             "regime": "up" if up else "down",
                             "flow_fz24": "pos" if pos else "neg",
                             "n": int(len(sub)),
                             "mean_fwd_ret": round(float(sub["y"].mean()), 5),
                             "median_fwd_ret": round(float(sub["y"].median()), 5),
                             "up_rate": round(float((sub["y"] > 0).mean()), 4)})
        # OLS: y ~ 1 + reg_up + fz24 + reg_up*fz24  (standardized fz)
        dd = d.copy()
        dd["reg"] = dd["reg_up"].astype(float)
        dd["fz"] = dd["fz"]
        dd["x"] = dd["reg"] * dd["fz"]
        X = np.column_stack([np.ones(len(dd)), dd["reg"], dd["fz"],
                             dd["x"]])
        Y = dd["y"].values
        beta, res, rank, sv = np.linalg.lstsq(X, Y, rcond=None)
        resid = Y - X @ beta
        dof = len(Y) - X.shape[1]
        s2 = float(resid @ resid) / max(1, dof)
        cov = s2 * np.linalg.inv(X.T @ X)
        se = np.sqrt(np.diag(cov))
        for name, b, s in zip(["const", "reg_up", "fz24",
                               "reg_x_fz24"], beta, se):
            ols_rows.append({"index": idx_name, "term": name,
                             "coef": round(float(b), 6),
                             "se": round(float(s), 6),
                             "t": round(float(b / s), 2) if s > 0 else None,
                             "n": int(len(dd))})
    cells = pd.DataFrame(rows)
    cells.to_csv(os.path.join(DATA, "set_flow_regime6m.csv"), index=False)
    ols = pd.DataFrame(ols_rows)
    ols.to_csv(os.path.join(DATA, "set_flow_regime6m_ols.csv"),
               index=False)
    return cells, ols


# ----------------------------------------------------------------- T4 ---
def load_ledger():
    led = pd.read_csv(LEDGER_CSV, parse_dates=["date", "earn_month"])
    return led.sort_values("date").reset_index(drop=True)


def knowable_flow(flow_f, ledger):
    """Flow month knowable at ledger month-end M = M-1 (pub-lag
    honest). Returns DataFrame aligned to ledger rows."""
    fm = ledger["date"].dt.to_period("M") - 1
    fidx = pd.PeriodIndex(fm, freq="M").to_timestamp()
    out = pd.DataFrame(index=ledger.index)
    for c in ("net_int", "mom3", "fz12", "fz24", "net_mbath"):
        out[c] = flow_f[c].reindex(fidx).values
    return out


def veto_equity(led, veto):
    """Counterfactual eq under a boolean veto mask (True = force flat).

    Cost model replicates set_sector_paper.py: COST x sum|dw| on group
    weights; full-book transitions (flat<->invested) = 1.0. Validated
    against ledger eq when veto is all-False."""
    port = led["port_ret_mo"].astype(float).values
    invested = led["invested"].astype(int).values
    to = led["turnover"].astype(float).values
    state = ((invested == 1) & (~veto)).astype(int)
    eq = 1.0
    eqs = []
    rets = []
    prev_state = 0
    for i in range(len(led)):
        if state[i] == 1 and prev_state == 1:
            to_eff = to[i]                    # normal churn
        elif state[i] != prev_state:
            to_eff = 1.0                      # full exit/entry
        else:
            to_eff = 0.0
        eq *= 1 - COST * to_eff
        r = port[i] if state[i] == 1 else 0.0
        eq *= 1 + r
        eqs.append(eq)
        rets.append(r)
        prev_state = state[i]
    return np.array(eqs), np.array(rets), state


def perf(eq, label=""):
    """Stats from an equity curve (np.array of cumulative eq values)."""
    eq = np.asarray(eq, dtype=float)
    peak = np.maximum.accumulate(eq)
    maxdd = float(np.max(1 - eq / peak)) if len(eq) else np.nan
    n = len(eq)
    total = float(eq[-1] - 1) if n else np.nan
    ann = float((1 + total) ** (12 / n) - 1) if n and total > -1 else np.nan
    # monthly returns implied
    mr = np.diff(np.concatenate([[1.0], eq])) / np.concatenate(
        [[1.0], eq[:-1]])
    mr = mr[np.isfinite(mr)]
    sd = float(np.std(mr, ddof=1)) if len(mr) > 2 else np.nan
    sharpe = float(np.mean(mr) / sd * math.sqrt(12)) \
        if sd and sd > 0 else np.nan
    return {"label": label, "n_months": n, "total_ret": round(total, 4),
            "cagr": round(ann, 4), "sharpe": round(sharpe, 3),
            "maxdd": round(maxdd, 4)}


def veto_study(flow_f, led, boot, seed):
    ff = knowable_flow(flow_f, led)
    vetoes = {
        "V1_fz24_lt_-1": (ff["fz24"] < -1.0).fillna(False).values,
        "V2_mom3_lt_0": (ff["mom3"] < 0).fillna(False).values,
        "V3_netint_lt_0": (ff["net_int"] < 0).fillna(False).values,
    }
    # baseline reconstruction check (eq curve must reproduce ledger eq)
    base_eq, base_rets, base_state = veto_equity(
        led, np.zeros(len(led), bool))
    led_eq = led["eq"].astype(float).values
    recon_err = float(np.max(np.abs(base_eq - led_eq)))

    out = {"ledger_rows": int(len(led)),
           "ledger_window": [str(led["date"].min().date()),
                             str(led["date"].max().date())],
           "reconstruction_max_abs_err": recon_err,
           "baseline_check_vs_ledger": bool(recon_err < 1e-9),
           "variants": {}}
    base_stats = perf(base_eq, "baseline")
    out["baseline"] = base_stats

    real_deltas = {}
    for name, v in vetoes.items():
        eq, rets, state = veto_equity(led, v)
        st = perf(eq, name)
        inv = led["invested"].astype(int).values == 1
        vetoed_ret = led["port_ret_mo"].astype(float).values[v & inv]
        kept_ret = led["port_ret_mo"].astype(float).values[
            inv & ~v]
        port_v = led["port_ret_mo"].astype(float).values
        dt_v = led["date"].values
        era = {}
        for half, cond in (("pre2017", dt_v < np.datetime64("2017-01-01")),
                           ("post2017", dt_v >= np.datetime64("2017-01-01"))):
            vd = port_v[(v & inv) & cond]
            kd = port_v[(inv & ~v) & cond]
            era[half] = {
                "n_vetoed": int(len(vd)),
                "vetoed_mean_ret": round(float(np.mean(vd)), 5)
                if len(vd) else None,
                "kept_mean_ret": round(float(np.mean(kd)), 5)
                if len(kd) else None,
            }
        st.update({
            "n_vetoed_invested_months": int((v & inv).sum()),
            "n_kept_invested_months": int((inv & ~v).sum()),
            "vetoed_mean_port_ret": round(float(np.mean(vetoed_ret)), 5)
            if len(vetoed_ret) else None,
            "kept_mean_port_ret": round(float(np.mean(kept_ret)), 5)
            if len(kept_ret) else None,
            "vetoed_hit": round(float(np.mean(np.array(vetoed_ret) > 0)), 4)
            if len(vetoed_ret) else None,
            "era_split": era,
            "delta_total_vs_base": round(float(eq[-1] - base_eq[-1]), 4),
            "delta_sharpe": round(
                st["sharpe"] - base_stats["sharpe"], 3),
        })
        out["variants"][name] = st
        real_deltas[name] = (float(eq[-1] - base_eq[-1]),
                             st["sharpe"] - base_stats["sharpe"])

    # placebo: shift the FLOW series, rebuild knowable features, re-veto
    pl = {name: {"dtotal": [], "dsharpe": []} for name in vetoes}
    for rep in range(boot):
        sf = shift_flow(flow_f, seed, rep)
        sff = knowable_flow(sf, led)
        for name in vetoes:
            if name == "V1_fz24_lt_-1":
                v = (sff["fz24"] < -1.0).fillna(False).values
            elif name == "V2_mom3_lt_0":
                v = (sff["mom3"] < 0).fillna(False).values
            else:
                v = (sff["net_int"] < 0).fillna(False).values
            eq, rets, _ = veto_equity(led, v)
            st = perf(eq, name)
            pl[name]["dtotal"].append(float(eq[-1] - base_eq[-1]))
            pl[name]["dsharpe"].append(st["sharpe"] - base_stats["sharpe"])
        if (rep + 1) % 50 == 0:
            print(f"  veto placebo {rep+1}/{boot}", flush=True)

    for name in vetoes:
        dt = np.array(pl[name]["dtotal"])
        ds = np.array(pl[name]["dsharpe"])
        rd_total, rd_sh = real_deltas[name]
        out["variants"][name]["placebo"] = {
            "p_delta_total": round(float((dt >= rd_total).mean()), 4),
            "p_delta_sharpe": round(float((ds >= rd_sh).mean()), 4),
            "null_dtotal_mean": round(float(dt.mean()), 4),
            "null_dtotal_sd": round(float(dt.std()), 4),
            "null_dsharpe_mean": round(float(ds.mean()), 3),
        }

    # per-month detail for the report
    flow_month_lbl = (led["date"].dt.to_period("M") - 1).astype(str)
    detail = pd.DataFrame({
        "date": led["date"].dt.strftime("%Y-%m-%d"),
        "earn_month": led["earn_month"].dt.strftime("%Y-%m-%d"),
        "regime_up": led["regime_up"].astype(int),
        "invested": led["invested"].astype(int),
        "port_ret_mo": led["port_ret_mo"].astype(float),
        "flow_month": flow_month_lbl.values,
        "flow_net_int": ff["net_int"].round(4),
        "flow_mom3": ff["mom3"].round(4),
        "flow_fz12": ff["fz12"].round(3),
        "flow_fz24": ff["fz24"].round(3),
    })
    for name, v in vetoes.items():
        detail[name] = v.astype(int)
    detail.to_csv(os.path.join(DATA, "set_flow_mom12_veto_monthly.csv"),
                  index=False)

    with open(os.path.join(DATA, "set_flow_mom12_veto.json"), "w") as fh:
        json.dump(out, fh, indent=2, default=str)
    return out, detail


# ------------------------------------------------------------- investor --
def investor_type_coverage():
    """Quantify the wayback investor-type snapshots (card ask #3)."""
    res = {}
    net = os.path.join(DATA, "set-investor-type-wayback-net.csv")
    summ = os.path.join(DATA, "set-investor-type-wayback-summary.csv")
    wdir = os.path.join(DATA, "set-investor-type-wayback")
    if os.path.exists(net):
        df = pd.read_csv(net)
        res["wayback_net"] = {
            "rows": int(len(df)),
            "date_min": str(df["date"].min()),
            "date_max": str(df["date"].max()),
            "n_dates": int(df["date"].nunique()),
            "markets": sorted(df["market"].unique().tolist()),
            "src_counts": df["src"].value_counts().to_dict(),
        }
    if os.path.exists(summ):
        df = pd.read_csv(summ)
        res["wayback_summary"] = {
            "rows": int(len(df)),
            "dates": sorted(df["date"].unique().tolist()),
            "markets": sorted(df["market"].unique().tolist()),
        }
    if os.path.isdir(wdir):
        res["wayback_json_files"] = len(os.listdir(wdir))
    return res


# ----------------------------------------------------------------- main --
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--boot", type=int, default=BOOT)
    ap.add_argument("--seed", type=int, default=11)
    args = ap.parse_args()

    flow_f = build_flow()
    print(f"flow: {len(flow_f)} months "
          f"{flow_f.index[0].date()}..{flow_f.index[-1].date()}")

    rets_by_idx = {name: monthly_index_returns(fn)
                   for name, fn in INDEX_CSVS.items()}
    for name, r in rets_by_idx.items():
        print(f"  {name}: {int(r.notna().sum())} monthly returns "
              f"{r.dropna().index[0].date()}..{r.dropna().index[-1].date()}")

    led = load_ledger()
    print(f"ledger: {len(led)} rows "
          f"{led['date'].min().date()}..{led['date'].max().date()}")

    print("\n== T1 lead-lag ==")
    ll, llp = leadlag_table(flow_f, rets_by_idx, args.boot, args.seed)
    print("== T2 decile tables ==")
    dec, decp = decile_study(flow_f, rets_by_idx, args.boot, args.seed)
    print("== T3 regime6m x flow ==")
    cells, ols = regime_study(flow_f, rets_by_idx)
    print("== T4 sector-mom12 veto overlay ==")
    veto, detail = veto_study(flow_f, led, args.boot, args.seed)
    inv_cov = investor_type_coverage()

    # console digest
    pd.set_option("display.width", 200)
    print("\n=== T1 lead-lag (pub-relevant lags, SET) ===")
    show = ll[(ll["index"] == "SET") & (ll["lag_k"].isin([-1, 0, 1, 2]))]
    print(show[["feature", "lag_k", "n", "pearson", "spearman"]]
          .to_string(index=False))
    print("\n=== T1 placebo pctiles (|pctile-0.5| largest) ===")
    print(llp.reindex((llp["pctile"] - 0.5).abs()
                      .sort_values(ascending=False).index)
          .head(12).to_string(index=False))
    print("\n=== T2 decile placebo (sorted by p_beat) ===")
    print(decp.sort_values("p_beat").head(15).to_string(index=False))
    print("\n=== T3 regime6m x flow cells (SET, pub) ===")
    print(cells[cells["index"] == "SET"].to_string(index=False))
    print("\n=== T3 OLS (pub lag) ===")
    print(ols.to_string(index=False))
    print("\n=== T4 veto variants ===")
    for name, st in veto["variants"].items():
        print(f"{name}: {st}")
    print(f"baseline: {veto['baseline']}")
    print(f"recon_err={veto['reconstruction_max_abs_err']:.2e} "
          f"investor_coverage={inv_cov}")

    summary = {
        "card": "foreign-flow-signal-on-set-do-net-buys-s-b67e07",
        "date": "2026-12-18",
        "flow_months": [str(flow_f.index[0].date()),
                        str(flow_f.index[-1].date())],
        "investor_type_coverage": inv_cov,
        "veto": veto,
    }
    with open(os.path.join(DATA, "set_flow_index_study.json"), "w") as fh:
        json.dump(summary, fh, indent=2, default=str)


if __name__ == "__main__":
    main()
