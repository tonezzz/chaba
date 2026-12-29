#!/usr/bin/env python3
"""Strict validation + mechanism batch for the SET USD-pressure regime.

Card: set-usd-pressure-strict-validation (OPS-3365)
Idea: set-usd-pressure-rotation

Primary upgrades over research/usd_pressure_rotation.py:
  * siamchart SET panel, split-artifact-masked at the member-day level
    (|daily log return| > 0.4 masked, same convention as flow_study.py)
  * basket/cross-sectional rotation tests, not only single names
  * forward risk outcomes (volatility, max drawdown, tail loss)
  * signal decomposition, interactions, onset/exit shape
  * circular-shift placebos + BH-FDR disclosure for key tests
  * control regressions, explicit PTT excess outcomes, frozen-rule era replication,
    and simple expanding-window walk-forward checks

This is still research evidence, not a production trading model. Raw
siamchart closes do not adjust dividends or ordinary corporate actions;
the split mask removes the verified large split/consolidation artifacts
but is not a full total-return series.
"""
import argparse
import json
import math
import os
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-lab-strict"}
SPLIT_RET_CAP = 0.4
HORIZONS = (21, 63)

CYCLICAL_CORE = [
    "PTT", "PTTEP", "PTTGC", "TOP", "BCP", "IRPC", "IVL",
    "DELTA", "HANA", "KCE", "COM7",
    "SCC", "SCCC", "CK", "BEM", "AMATA", "WHA", "LH", "AP", "SPALI",
]
DEFENSIVE_CORE = [
    "BDMS", "BH", "RAM", "PR9", "CPALL", "CPF", "OSP", "ADVANC", "TRUE",
]
DEFENSIVE_BROAD_EXTRA = ["GPSC", "RATCH", "CKP", "EGCO", "BGRIM", "GULF"]
EXPORTER_INDUSTRIAL = ["DELTA", "HANA", "KCE", "IVL", "PTTGC"]
PETROCHEM = ["IRPC", "IVL", "PTT", "PTTEP", "PTTGC", "TOP", "BCP"]
SINGLE_NAMES = ["PTT", "PTTGC", "IVL", "PTTEP", "DELTA", "BDMS", "CPALL"]


def yahoo(sym, rng="10y"):
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
           f"?range={rng}&interval=1d&events=history")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as resp:
        js = json.loads(resp.read().decode())["chart"]
    if js.get("error"):
        raise RuntimeError(f"{sym}: {js['error']}")
    res = js["result"][0]
    ts = res.get("timestamp") or []
    q = res["indicators"]["quote"][0]
    adj = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose")
    close = adj if adj and any(x is not None for x in adj) else q["close"]
    rows = []
    for t, c in zip(ts, close):
        if c is not None:
            rows.append((pd.Timestamp(datetime.fromtimestamp(t, timezone.utc).date()), float(c)))
    s = pd.Series(dict(rows)).sort_index()
    return s[~s.index.duplicated(keep="last")]


def read_price_csv(path, col="close"):
    df = pd.read_csv(path, parse_dates=["date"]).sort_values("date")
    s = df.set_index("date")[col].astype(float)
    return s[~s.index.duplicated(keep="last")]


def first_existing(paths):
    for p in paths:
        if p and Path(p).exists():
            return Path(p)
    return None


def resolve_data_dirs(args):
    home = Path.home()
    data_env = os.environ.get("DATA_DIR")
    fdi = first_existing([
        args.fdi_data,
        Path(data_env) / "fdi-sector-impact" / "data" if data_env else None,
        home / "CascadeProjects" / "chaba-data" / "fdi-sector-impact" / "data",
        Path(args.gold_data).parent.parent / "fdi-sector-impact" / "data" if args.gold_data else None,
    ])
    gold = first_existing([
        args.gold_data,
        Path(data_env) / "gold-thb-usd-causality" / "data" if data_env else None,
        home / "CascadeProjects" / "chaba-data" / "gold-thb-usd-causality" / "data",
        home / "CascadeProjects" / "chaba" / "experiments" / "gold-thb-usd-causality" / "data",
        Path("data"),
    ])
    if fdi is None or not (fdi / "set_stocks" / "SET.csv").exists():
        raise RuntimeError("fdi data tier with set_stocks/SET.csv not found")
    if gold is None:
        raise RuntimeError("gold-lab data dir not found")
    return fdi, gold


def load_macro(gold_dir, end=None):
    out = {}
    errors = {}
    p = gold_dir / "usd_thb.csv"
    if p.exists():
        out["usdthb"] = read_price_csv(p)
    else:
        out["usdthb"] = yahoo("THB=X")
    p = gold_dir / "xau_usd.csv"
    if p.exists():
        out["gold"] = read_price_csv(p)
    else:
        out["gold"] = yahoo("GC=F")
    for key, sym in [("dxy", "DX-Y.NYB"), ("brent", "BZ=F"), ("us10y", "^TNX")]:
        p = gold_dir / f"{key}.csv"
        if p.exists():
            out[key] = read_price_csv(p)
            continue
        try:
            out[key] = yahoo(sym)
        except Exception as e:
            errors[key] = str(e)
    missing = [k for k in ("usdthb", "gold", "dxy", "brent", "us10y") if k not in out]
    if missing:
        raise RuntimeError(f"missing macro series: {missing}; errors={errors}")
    if end:
        end = pd.Timestamp(end)
        out = {k: s.loc[:end] for k, s in out.items()}
    return out, errors


def member_logret(path, cal):
    if not path.exists():
        return None
    s = read_price_csv(path).reindex(cal).ffill()
    r = np.log(s / s.shift(1))
    r = r.where(r.abs() <= SPLIT_RET_CAP)
    return r


def basket_from_returns(member_rets):
    rets = {t: r for t, r in member_rets.items() if r is not None and r.notna().sum() > 100}
    if not rets:
        return None, []
    P = pd.DataFrame(rets)
    min_mem = max(1, int(math.ceil(len(rets) / 2)))
    n_ok = P.notna().sum(axis=1)
    ser = P.mean(axis=1, skipna=True).where(n_ok >= min_mem)
    ser.name = "basket"
    return ser, sorted(rets)


def build_panels(fdi_dir):
    stock_dir = fdi_dir / "set_stocks"
    bench = read_price_csv(stock_dir / "SET.csv")
    cal = bench.index
    smap_path = Path(__file__).resolve().parents[2] / "fdi-sector-impact" / "sector_map.yml"
    smap = yaml.safe_load(open(smap_path))["th"]

    custom = {
        "cyclical_core": CYCLICAL_CORE,
        "defensive_core": DEFENSIVE_CORE,
        "defensive_broad": DEFENSIVE_CORE + DEFENSIVE_BROAD_EXTRA,
        "exporter_industrial": EXPORTER_INDUSTRIAL,
        "petrochem": PETROCHEM,
    }
    tickers = sorted({t for ts in list(smap.values()) + list(custom.values()) + [SINGLE_NAMES]
                      for t in ts})
    member = {}
    for t in tickers:
        r = member_logret(stock_dir / f"{t}.csv", cal)
        if r is not None:
            member[t] = r

    panels = {}
    members_used = {}
    for name, ts in {**smap, **custom}.items():
        ser, used = basket_from_returns({t: member.get(t) for t in ts})
        if ser is not None:
            panels[name] = ser
            members_used[name] = used
    for t in SINGLE_NAMES:
        if t in member:
            panels[t] = member[t].rename(t)
    panels["SET"] = np.log(bench / bench.shift(1)).rename("SET")
    return bench, panels, members_used, smap


def fwd_logret(ret, h):
    out = 0.0
    for i in range(1, h + 1):
        out = out + ret.shift(-i)
    return out


def fwd_vol(ret, h):
    x = ret.shift(-1)
    return x.rolling(h).std(ddof=1).shift(-(h - 1)) * math.sqrt(252)


def fwd_risk_path(ret, h):
    """Return (maxdd, worst5) over t+1..t+h; loop is fine at this scale."""
    vals = ret.to_numpy(dtype=float)
    n = len(vals)
    maxdd = np.full(n, np.nan)
    worst5 = np.full(n, np.nan)
    for i in range(n - h - 1):
        seg = vals[i + 1:i + h + 1]
        if np.isnan(seg).any():
            continue
        cum = np.concatenate([[0.0], np.cumsum(seg)])
        peak = np.maximum.accumulate(cum)
        maxdd[i] = float(np.min(cum - peak))
        w5 = pd.Series(seg).rolling(5).sum().min()
        worst5[i] = float(w5)
    return pd.Series(maxdd, index=ret.index), pd.Series(worst5, index=ret.index)


def cstats(df, sig, outcome):
    x = df[[sig, outcome]].dropna()
    a = x.loc[x[sig], outcome]
    b = x.loc[~x[sig], outcome]
    if len(a) < 3 or len(b) < 3:
        return None
    diff = a.mean() - b.mean()
    se = math.sqrt(a.var() / len(a) + b.var() / len(b))
    return {
        "n_true": int(len(a)), "n_false": int(len(b)),
        "mean_true": float(a.mean()), "mean_false": float(b.mean()),
        "median_true": float(a.median()), "median_false": float(b.median()),
        "hit_true": float((a > 0).mean()), "hit_false": float((b > 0).mean()),
        "diff": float(diff),
        "t_approx": float(diff / se) if se and se > 0 else None,
    }


def sample_nonoverlap(df, sig, outcome, horizon):
    return df[[sig, outcome]].dropna().iloc[::horizon]


def split_nonoverlap(x, sig, outcome):
    if len(x) < 20:
        return {"available": False}
    half = len(x) // 2
    out = {}
    for label, z in [("first", x.iloc[:half]), ("second", x.iloc[half:])]:
        st = cstats(z, sig, outcome)
        out[label] = None if st is None else {
            "diff": st["diff"], "t_approx": st["t_approx"], "n_true": st["n_true"]}
    vals = [out[k]["diff"] for k in ("first", "second") if out.get(k)]
    out["negative_replicates"] = bool(len(vals) == 2 and all(v < 0 for v in vals))
    out["positive_replicates"] = bool(len(vals) == 2 and all(v > 0 for v in vals))
    out["available"] = True
    return out


def year_signs(x, sig, outcome):
    rows = []
    for yr, z in x.groupby(x.index.year):
        st = cstats(z, sig, outcome)
        if st and st["n_true"] >= 2 and st["n_false"] >= 2:
            rows.append({"year": int(yr), "diff": st["diff"], "n_true": st["n_true"]})
    if not rows:
        return {"n_years": 0, "negative_years": 0, "positive_years": 0, "rows": []}
    return {
        "n_years": len(rows),
        "negative_years": sum(r["diff"] < 0 for r in rows),
        "positive_years": sum(r["diff"] > 0 for r in rows),
        "rows": rows,
    }


def directional_effect(raw_diff, direction):
    if raw_diff is None:
        return None
    return -raw_diff if direction == "negative" else raw_diff


def circular_shift_placebo(x, sig, outcome, direction, boot=200, seed=7):
    if len(x) < 20:
        return {"available": False}
    y = x[outcome].to_numpy(dtype=float)
    s = x[sig].to_numpy(dtype=bool)
    real = cstats(x, sig, outcome)
    if not real:
        return {"available": False}
    real_eff = directional_effect(real["diff"], direction)
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(boot):
        lo = max(5, len(x) // 20)
        hi = max(lo + 1, len(x) - lo)
        k = int(rng.integers(lo, hi))
        ss = np.roll(s, k)
        a, b = y[ss], y[~ss]
        if len(a) < 3 or len(b) < 3:
            continue
        vals.append(directional_effect(float(a.mean() - b.mean()), direction))
    if not vals:
        return {"available": False}
    p = float((1 + sum(v >= real_eff for v in vals)) / (len(vals) + 1))
    return {
        "available": True, "boot": len(vals), "real_effect": real_eff,
        "placebo_mean": float(np.mean(vals)), "placebo_p90": float(np.quantile(vals, 0.9)),
        "p_one_sided": p,
    }


def bh_qvals(pvals):
    p = np.asarray(pvals, dtype=float)
    n = len(p)
    order = np.argsort(p)
    q = np.empty(n)
    prev = 1.0
    for rank, idx in enumerate(order[::-1], start=1):
        i = n - rank + 1
        val = p[idx] * n / i
        prev = min(prev, val)
        q[idx] = min(1.0, prev)
    return q


def normal_p_two(t):
    if t is None or not np.isfinite(t):
        return None
    return float(math.erfc(abs(t) / math.sqrt(2)))


def summarize_cell(df, sig, outcome, horizon, direction, boot=200, seed=7):
    base = cstats(df, sig, outcome)
    x = sample_nonoverlap(df, sig, outcome, horizon)
    non = cstats(x, sig, outcome)
    if not base or not non:
        return None
    plac = circular_shift_placebo(x, sig, outcome, direction, boot=boot, seed=seed)
    return {
        "overlap": base, "nonoverlap": non,
        "effect": directional_effect(non["diff"], direction),
        "direction": direction,
        "split": split_nonoverlap(x, sig, outcome),
        "years": year_signs(x, sig, outcome),
        "placebo": plac,
    }


def signed_t_stat(raw_t, direction):
    if raw_t is None:
        return None
    return -raw_t if direction == "negative" else raw_t


def phase_robustness(df, key_rows):
    """Directional sign/t distribution across all non-overlap phase offsets."""
    out = {}
    for spec in key_rows:
        h = spec["horizon"]
        vals = []
        for phase in range(h):
            x = df[[spec["signal"], spec["outcome"]]].dropna().iloc[phase::h]
            st = cstats(x, spec["signal"], spec["outcome"])
            if not st:
                continue
            vals.append({
                "phase": phase,
                "diff": st["diff"],
                "effect": directional_effect(st["diff"], spec["direction"]),
                "t": signed_t_stat(st["t_approx"], spec["direction"]),
                "n_true": st["n_true"],
            })
        if not vals:
            continue
        eff = np.array([v["effect"] for v in vals if v["effect"] is not None], dtype=float)
        ts = np.array([v["t"] for v in vals if v["t"] is not None], dtype=float)
        out[spec["id"]] = {
            "n_phases": int(len(vals)),
            "effect_positive_frac": float((eff > 0).mean()) if len(eff) else None,
            "effect_median": float(np.median(eff)) if len(eff) else None,
            "effect_min": float(np.min(eff)) if len(eff) else None,
            "effect_max": float(np.max(eff)) if len(eff) else None,
            "signed_t_median": float(np.median(ts)) if len(ts) else None,
            "signed_t_min": float(np.min(ts)) if len(ts) else None,
            "signed_t_max": float(np.max(ts)) if len(ts) else None,
        }
    return out


def ols_fit(y, X, names):
    z = pd.concat([y.rename("y"), X], axis=1).dropna()
    if len(z) < len(names) + 8:
        return {"available": False, "n": int(len(z))}
    yy = z["y"].to_numpy(dtype=float)
    XX = np.column_stack([np.ones(len(z))] + [z[c].to_numpy(dtype=float) for c in names])
    beta = np.linalg.pinv(XX.T @ XX) @ XX.T @ yy
    resid = yy - XX @ beta
    dof = max(1, len(z) - XX.shape[1])
    sigma2 = float(resid.T @ resid / dof)
    cov = sigma2 * np.linalg.pinv(XX.T @ XX)
    se = np.sqrt(np.maximum(np.diag(cov), 0))
    sst = float(((yy - yy.mean()) ** 2).sum())
    r2 = 1.0 - float(resid.T @ resid) / sst if sst > 0 else None
    out = {"available": True, "n": int(len(z)), "r2": r2, "terms": {}}
    for i, name in enumerate(["const"] + names):
        out["terms"][name] = {
            "coef": float(beta[i]),
            "se": float(se[i]),
            "t": float(beta[i] / se[i]) if se[i] > 0 else None,
        }
    return out


def load_flow_state(gold_dir, idx):
    p = gold_dir / "set-foreign-trade.csv"
    state = pd.Series(False, index=idx)
    diag = {"available": False, "path": str(p)}
    if not p.exists():
        return state, diag
    f = pd.read_csv(p, parse_dates=["date"]).set_index("date").sort_index()
    buy = f["set_buy_mbath"].astype(float)
    sell = f["set_sell_mbath"].astype(float)
    net_int = (buy - sell) / (buy + sell)
    mu = net_int.rolling(12, min_periods=6).mean()
    sd = net_int.rolling(12, min_periods=6).std(ddof=1)
    fz12 = (net_int - mu) / sd
    active = {}
    for dt, z in fz12.items():
        if np.isfinite(z):
            active[(dt.to_period("M") + 2).to_timestamp()] = bool(z < -1.5)
    months = idx.to_period("M").to_timestamp()
    state = pd.Series([active.get(pd.Timestamp(m), False) for m in months], index=idx)
    diag.update({"available": True, "rows": int(len(f)), "last": str(f.index[-1].date()),
                 "lag_convention": "flow month t active in calendar month t+2"})
    return state.astype(bool), diag


def build_frame(fdi_dir, gold_dir, end=None):
    bench, panels, members_used, smap = build_panels(fdi_dir)
    idx = bench.index
    macro, macro_errors = load_macro(gold_dir, end=end)
    df = pd.DataFrame(index=idx)
    df["set_px"] = bench
    for k, s in macro.items():
        df[k] = s.shift(1).reindex(idx, method="ffill")
    for k in ("usdthb", "gold", "dxy", "brent"):
        df[f"{k}_r21"] = df[k].pct_change(21)
        df[f"{k}_r63"] = df[k].pct_change(63)
    df["us10y_d21"] = df["us10y"].diff(21)
    df["gold_thb"] = df["gold"] * df["usdthb"]
    df["gold_thb_r21"] = df["gold_thb"].pct_change(21)
    df["set_r21"] = df["set_px"].pct_change(21)
    df["set_r63"] = df["set_px"].pct_change(63)
    df["usd_pressure"] = (df["usdthb_r21"] > 0) & (df["dxy_r21"] > 0)
    df["thb_up"] = df["usdthb_r21"] > 0
    df["dxy_up"] = df["dxy_r21"] > 0
    df["foreign_sell"], flow_diag = load_flow_state(gold_dir, idx)
    df["usd_x_foreign"] = df["usd_pressure"] & df["foreign_sell"]

    for name, ret in panels.items():
        df[f"r_{name}"] = ret
    df["r_def_cyc_spread"] = df["r_defensive_core"] - df["r_cyclical_core"]
    df["r_gold_thb"] = np.log(df["gold_thb"] / df["gold_thb"].shift(1))
    df["r_PTT_exSET"] = df["r_PTT"] - df["r_SET"]
    df["r_PTT_expetro"] = df["r_PTT"] - df["r_petrochem"]

    extra_return_series = ["def_cyc_spread", "gold_thb", "PTT_exSET", "PTT_expetro"]
    for h in HORIZONS:
        for name in list(panels) + extra_return_series:
            df[f"fwd_{name}_{h}"] = fwd_logret(df[f"r_{name}"], h)
        for name in ("SET", "cyclical_core", "defensive_core"):
            df[f"vol_{name}_{h}"] = fwd_vol(df[f"r_{name}"], h)
            dd, w5 = fwd_risk_path(df[f"r_{name}"], h)
            df[f"maxdd_{name}_{h}"] = dd
            df[f"worst5_{name}_{h}"] = w5
            df[f"tail5_{name}_{h}"] = (w5 < -0.05).astype(float).where(w5.notna())
    meta = {
        "members_used": members_used,
        "sector_map_baskets": sorted(smap),
        "macro_errors": macro_errors,
        "foreign_flow": flow_diag,
        "price_end": str(idx[-1].date()),
        "macro_end": {k: str(s.index[-1].date()) for k, s in macro.items()},
    }
    return df, panels, meta


def key_test_grid(df, boot, seed):
    tests = []
    def add(tid, outcome_base, direction, group, confirmatory=True):
        for h in HORIZONS:
            tests.append({
                "id": f"{tid}_h{h}", "group": group, "horizon": h,
                "outcome": f"{outcome_base}_{h}", "direction": direction,
                "signal": "usd_pressure", "confirmatory": confirmatory,
            })
    add("set_abs", "fwd_SET", "negative", "return")
    add("cyclical_abs", "fwd_cyclical_core", "negative", "return")
    add("defensive_abs", "fwd_defensive_core", "positive", "rotation", confirmatory=False)
    add("def_cyc_spread", "fwd_def_cyc_spread", "positive", "rotation")
    add("ptt_abs", "fwd_PTT", "negative", "return", confirmatory=False)
    add("pttgc_abs", "fwd_PTTGC", "negative", "return", confirmatory=False)
    add("ivl_abs", "fwd_IVL", "negative", "return", confirmatory=False)
    add("delta_abs", "fwd_DELTA", "negative", "return", confirmatory=False)
    add("ptt_exset", "fwd_PTT_exSET", "negative", "excess", confirmatory=False)
    add("ptt_expetro", "fwd_PTT_expetro", "negative", "excess", confirmatory=False)
    add("goldthb_abs", "fwd_gold_thb", "positive", "gold")
    add("set_vol", "vol_SET", "positive", "risk")
    add("set_maxdd", "maxdd_SET", "negative", "risk")
    add("set_tail5", "tail5_SET", "positive", "risk")
    rows = []
    for i, spec in enumerate(tests):
        cell = summarize_cell(df, spec["signal"], spec["outcome"], spec["horizon"],
                              spec["direction"], boot=boot, seed=seed + i)
        if cell:
            rows.append({**spec, **cell})
    conf_rows = [r for r in rows if r.get("confirmatory")]
    pvals = [r["placebo"].get("p_one_sided") for r in conf_rows if r["placebo"].get("available")]
    if len(pvals) == len(conf_rows) and conf_rows:
        qs = bh_qvals(pvals)
        for r, q in zip(conf_rows, qs):
            r["bh_q"] = float(q)
    return rows


def basket_scan(df, basket_names):
    rows = []
    for name in basket_names:
        for outcome_kind in ("fwd",):
            col = f"{outcome_kind}_{name}_21"
            if col not in df:
                continue
            cell = summarize_cell(df, "usd_pressure", col, 21, "negative", boot=80, seed=100 + len(rows))
            if not cell:
                continue
            non = cell["nonoverlap"]
            rows.append({
                "basket": name, "horizon": 21,
                "diff": non["diff"], "t_approx": non["t_approx"],
                "n_true": non["n_true"], "hit_true": non["hit_true"],
                "negative_replicates": cell["split"].get("negative_replicates"),
                "placebo_p": cell["placebo"].get("p_one_sided"),
                "p_norm": normal_p_two(non["t_approx"]),
            })
    pvals = [r["p_norm"] if r["p_norm"] is not None else 1.0 for r in rows]
    if rows:
        qs = bh_qvals(pvals)
        for r, q in zip(rows, qs):
            r["bh_q_norm"] = float(q)
    return sorted(rows, key=lambda r: r["diff"])


def state_table(df):
    h = 21
    states = {
        "both_usd_pressure": df["thb_up"] & df["dxy_up"],
        "thb_only": df["thb_up"] & ~df["dxy_up"],
        "dxy_only": ~df["thb_up"] & df["dxy_up"],
        "neither": ~df["thb_up"] & ~df["dxy_up"],
    }
    out = {}
    cols = {
        "SET": f"fwd_SET_{h}", "cyclical": f"fwd_cyclical_core_{h}",
        "defensive": f"fwd_defensive_core_{h}", "spread": f"fwd_def_cyc_spread_{h}",
        "gold_thb": f"fwd_gold_thb_{h}",
    }
    for state, mask in states.items():
        row = {"n": int(mask.sum())}
        for label, col in cols.items():
            x = df.loc[mask, col].dropna()
            row[label] = {"mean": float(x.mean()), "median": float(x.median()), "n": int(len(x))} if len(x) else None
        out[state] = row
    return out


def interaction_table(df):
    h = 21
    sig = df["usd_pressure"]
    out = {}
    for name, mask in {
        "usdP_set_up": sig & (df["set_r63"] > 0),
        "usdP_set_down": sig & (df["set_r63"] <= 0),
        "usdP_foreign_sell": sig & df["foreign_sell"],
        "usdP_no_foreign_sell": sig & ~df["foreign_sell"],
        "no_usdP_foreign_sell": ~sig & df["foreign_sell"],
    }.items():
        row = {"n": int(mask.sum())}
        for label, col in {"SET": f"fwd_SET_{h}", "cyclical": f"fwd_cyclical_core_{h}",
                           "defensive": f"fwd_defensive_core_{h}", "spread": f"fwd_def_cyc_spread_{h}"}.items():
            x = df.loc[mask, col].dropna()
            row[label] = {"mean": float(x.mean()), "median": float(x.median()), "n": int(len(x))} if len(x) else None
        out[name] = row
    return out


def timing_shape(df):
    sig = df["usd_pressure"].fillna(False).astype(bool)
    onset = sig & ~sig.shift(1, fill_value=False)
    ep = onset.cumsum()
    day_in = pd.Series(0, index=df.index)
    for epno, z in sig.groupby(ep):
        if epno > 0 and z.any():
            pos = np.arange(1, len(z) + 1)
            day_in.loc[z.index] = np.where(z.to_numpy(), pos, 0)
    exit0 = ~sig & sig.shift(1, fill_value=False)
    exep = exit0.cumsum()
    day_out = pd.Series(0, index=df.index)
    for epno, z in (~sig).groupby(exep):
        if epno > 0 and z.any():
            pos = np.arange(1, len(z) + 1)
            day_out.loc[z.index] = np.where(z.to_numpy(), pos, 0)
    masks = {
        "onset_day_1_5": (day_in >= 1) & (day_in <= 5),
        "persistent_day_6_21": (day_in >= 6) & (day_in <= 21),
        "persistent_day_22_plus": day_in >= 22,
        "exit_day_1_10": (day_out >= 1) & (day_out <= 10),
        "outside": (~sig) & ((day_out == 0) | (day_out > 10)),
    }
    out = {}
    for name, mask in masks.items():
        row = {"n": int(mask.sum())}
        for label in ("SET", "cyclical_core", "defensive_core", "def_cyc_spread"):
            col = f"fwd_{label}_21"
            x = df.loc[mask, col].dropna()
            row[label] = {"mean": float(x.mean()), "median": float(x.median()), "n": int(len(x))} if len(x) else None
        out[name] = row
    return out


def control_regressions(df):
    h = 21
    xall = sample_nonoverlap(df, "usd_pressure", f"fwd_SET_{h}", h).index
    z = df.loc[xall].copy()
    controls = ["set_r63", "brent_r21", "us10y_d21", "gold_r21"]
    outcomes = {
        "SET": f"fwd_SET_{h}", "cyclical": f"fwd_cyclical_core_{h}",
        "defensive": f"fwd_defensive_core_{h}", "spread": f"fwd_def_cyc_spread_{h}",
        "PTT": f"fwd_PTT_{h}",
    }
    out = {}
    for label, ycol in outcomes.items():
        X1 = z[["usd_pressure"] + controls].copy()
        X1["usd_pressure"] = X1["usd_pressure"].astype(float)
        X2 = z[["usdthb_r21", "dxy_r21"] + controls].copy()
        out[label] = {
            "dummy_model": ols_fit(z[ycol], X1, ["usd_pressure"] + controls),
            "continuous_model": ols_fit(z[ycol], X2, ["usdthb_r21", "dxy_r21"] + controls),
        }
    return out


def wf_predict(train, row, features, min_obs=24):
    z = train[["y"] + features].dropna()
    if len(z) < max(min_obs, len(features) + 8):
        return np.nan
    xx = row[features]
    if features and not np.isfinite(xx.astype(float).to_numpy()).all():
        return np.nan
    yy = z["y"].to_numpy(dtype=float)
    XX = np.column_stack([np.ones(len(z))] + [z[c].to_numpy(dtype=float) for c in features])
    beta = np.linalg.pinv(XX.T @ XX) @ XX.T @ yy
    xr = np.concatenate([[1.0], row[features].astype(float).to_numpy()]) if features else np.array([1.0])
    return float(xr @ beta)


def walkforward_eval(df, outcome, h=21, min_train=60):
    """Expanding-window OOS value of the frozen binary feature.

    Compares mean-only and control-only expanding forecasts with versions
    that include usd_pressure. Positive improvement means lower OOS MSE.
    Phase 0 is the canonical non-overlap slice; all-phase summaries show
    whether the conclusion is an artifact of window alignment.
    """
    controls = ["set_r63", "brent_r21", "us10y_d21", "gold_r21"]
    models = {
        "mean": [],
        "signal": ["usd_pressure"],
        "controls": controls,
        "signal_controls": ["usd_pressure"] + controls,
    }
    cols = ["usd_pressure", outcome] + controls
    phase_rows = []
    for phase in range(h):
        x0 = df[cols].copy()
        x0["usd_pressure"] = x0["usd_pressure"].astype(float)
        x0 = x0.rename(columns={outcome: "y"}).dropna(subset=["y"]).iloc[phase::h].copy()
        if len(x0) < min_train + 12:
            continue
        pred_rows = []
        for i in range(min_train, len(x0)):
            train = x0.iloc[:i]
            row = x0.iloc[i]
            pr = {"y": float(row["y"]), "date": str(x0.index[i].date())}
            for mname, feats in models.items():
                pr[mname] = wf_predict(train, row, feats)
            pred_rows.append(pr)
        P = pd.DataFrame(pred_rows)
        met = {"phase": phase, "models": {}}
        for mname in models:
            z = P[["y", mname]].replace([np.inf, -np.inf], np.nan).dropna()
            if len(z) < 8:
                met["models"][mname] = {"available": False, "n": int(len(z))}
                continue
            err = z["y"] - z[mname]
            met["models"][mname] = {
                "available": True, "n": int(len(z)),
                "mse": float((err ** 2).mean()), "mae": float(err.abs().mean()),
                "bias": float(err.mean()),
            }
        def imp(a, b):
            ma, mb = met["models"].get(a) or {}, met["models"].get(b) or {}
            if not (ma.get("available") and mb.get("available")) or mb.get("mse") == 0:
                return None
            return 1.0 - ma["mse"] / mb["mse"]
        met["signal_vs_mean_mse_improve"] = imp("signal", "mean")
        met["incremental_vs_controls_mse_improve"] = imp("signal_controls", "controls")
        phase_rows.append(met)
    if not phase_rows:
        return {"available": False}
    def vals(key):
        return np.array([r[key] for r in phase_rows if r.get(key) is not None], dtype=float)
    out = {"available": True, "h": h, "min_train": min_train,
           "n_phases": int(len(phase_rows)), "phase0": phase_rows[0],
           "phases": phase_rows}
    for key, label in [("signal_vs_mean_mse_improve", "signal_vs_mean"),
                       ("incremental_vs_controls_mse_improve", "incremental_vs_controls")]:
        v = vals(key)
        out[label] = {
            "median_mse_improve": float(np.median(v)) if len(v) else None,
            "min_mse_improve": float(np.min(v)) if len(v) else None,
            "max_mse_improve": float(np.max(v)) if len(v) else None,
            "positive_frac": float((v > 0).mean()) if len(v) else None,
        }
    return out


def walkforward_batch(df):
    outcomes = {
        "SET": "fwd_SET_21",
        "cyclical": "fwd_cyclical_core_21",
        "def_cyc_spread": "fwd_def_cyc_spread_21",
        "PTT": "fwd_PTT_21",
    }
    return {label: walkforward_eval(df, col) for label, col in outcomes.items()}


def era_replication(df, key_rows):
    eras = {
        "pre2021": (None, "2020-12-31"),
        "2021_2023": ("2021-01-01", "2023-12-31"),
        "2024_plus": ("2024-01-01", None),
    }
    out = {}
    for row in key_rows:
        if row["horizon"] != 21:
            continue
        x = sample_nonoverlap(df, row["signal"], row["outcome"], 21)
        er = {}
        for name, (lo, hi) in eras.items():
            z = x.copy()
            if lo:
                z = z.loc[pd.Timestamp(lo):]
            if hi:
                z = z.loc[:pd.Timestamp(hi)]
            st = cstats(z, row["signal"], row["outcome"])
            er[name] = None if not st else {"diff": st["diff"], "t": st["t_approx"], "n_true": st["n_true"]}
        out[row["id"]] = er
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fdi-data", default=None)
    ap.add_argument("--gold-data", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--end", default=None)
    ap.add_argument("--boot", type=int, default=200)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    fdi_dir, gold_dir = resolve_data_dirs(args)
    df, panels, meta = build_frame(fdi_dir, gold_dir, end=args.end)
    valid = df.dropna(subset=["usdthb_r21", "dxy_r21", "gold_r21", "set_r63"]).copy()
    # Boolean state becomes False during warmup without this explicit valid-frame trim.
    valid = valid.loc[valid["usdthb"].notna() & valid["dxy"].notna()]

    key_rows = key_test_grid(valid, boot=args.boot, seed=args.seed)
    scan_names = [n for n in panels if n not in SINGLE_NAMES + ["SET"]]
    result = {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "script": "research/usd_pressure_strict.py",
            "fdi_data": str(fdi_dir), "gold_data": str(gold_dir),
            "end": args.end,
            "n_rows": int(len(valid)), "first": str(valid.index[0].date()), "last": str(valid.index[-1].date()),
            "usd_pressure_freq": float(valid["usd_pressure"].mean()),
            "split_mask": f"|daily log return| > {SPLIT_RET_CAP} masked per member-day",
            "timing": "all macro series lagged one trading day before Thai-close alignment",
            **meta,
        },
        "key_tests": key_rows,
        "basket_scan": basket_scan(valid, scan_names),
        "state_decomposition": state_table(valid),
        "interactions": interaction_table(valid),
        "timing_shape": timing_shape(valid),
        "control_regressions": control_regressions(valid),
        "era_replication": era_replication(valid, key_rows),
        "phase_robustness": phase_robustness(valid, key_rows),
        "walkforward": walkforward_batch(valid),
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(result, indent=2))
    print(f"wrote {args.out}: {len(key_rows)} key tests, {len(result['basket_scan'])} basket-scan rows")
    for row in key_rows:
        if row["horizon"] == 21:
            print(row["id"], "diff", round(row["nonoverlap"]["diff"] * 100, 2),
                  "t", round(row["nonoverlap"]["t_approx"] or 0, 2),
                  "p", row["placebo"].get("p_one_sided"), "q", round(row.get("bh_q", 1), 3))


if __name__ == "__main__":
    main()
