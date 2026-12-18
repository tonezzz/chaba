#!/usr/bin/env python3
"""surrogate_screen.py — cheap-feature surrogate for edge-screen outcomes.

Card trading-surrogate-model (OPS-2583), program edge-exhaust-signal-geometry.

Question: can a surrogate trained on ALREADY-SCORED screen cells predict
outcomes well enough to prioritize which parameter variants are worth
physically running? Training data = the edge-exhaust census artifacts:

  * docs/reports/edge-exhaust/*.json + grid CSVs (clustered_edge screen
    outputs: spectral, candlestick, ordinal-grammar, causality,
    intraday-structure, determinism panel, lyapunov, tda-pilot)
  * docs/reports/2026-12-14-* signal-screen / regime-calendar /
    screen-robust grids
  * trading-strategy-eval book scorecards + parameter grids
    (respec-liqgate, mom6-pit, vi-th-pit-book, sector-mom12-pit,
    sector-rotation, sector-ls, cost-model-v2, registry/scoreboard)

Constraint (card spec): features must be computable WITHOUT running the
screen — grid/screen metadata plus simple price stats from tracked CSVs
(SET/MAI/SET50 index snapshots, XAU/USD, USD/THB, EUR/USD, Kasset NAVs,
Thai-stock basket). Gitignored lab data (set_pit_stocks, dxy.csv,
set_intraday) is NOT required; assets without in-repo prices get NaN
stats which HistGradientBoosting handles natively.

Validation: leave-one-family-out. For each held-out family the surrogate
is trained on all other families, then scored on:
  * pooled R2 vs the within-(family,group) rank target y_rank
  * per-family Spearman(rank(pred), raw headline metric y)
  * per-family AUC where a binary survive/fdr flag exists
Gate from the card spec: pooled held-out R2 < 0.3 => approach fails.

Run from repo root (needs pandas/numpy/scipy/sklearn):
    python3 experiments/trading-strategy-eval/surrogate_screen.py \
        --out-json docs/reports/edge-exhaust/surrogate-2026-12-18.json
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[2]
R = REPO / "docs/reports"
EE = R / "edge-exhaust"
TSE = R / "trading-strategy-eval"
GOLD = REPO / "experiments/gold-thb-usd-causality/data"
BASKET = REPO / ".dispatch-scratch/mai-proxy/basket"
KASSET = REPO / "experiments/kasset-fund-recon/inputs/kasset-nav"

HURST_W126 = TSE / "hurst-regime-w126-2026-12-15.json"
HURST_W252 = TSE / "hurst-regime-w252-2026-12-15.json"

# ------------------------------------------------------------ price stats --

def _read_close(path: Path, close_col: str = "close") -> pd.Series | None:
    try:
        df = pd.read_csv(path)
    except Exception:
        return None
    dcol = next((c for c in df.columns if c.lower() in
                 ("date", "trade_date", " trades")), df.columns[0])
    if close_col not in df.columns:
        close_col = next((c for c in df.columns
                          if c.lower() in ("close", "nav", "price")), None)
        if close_col is None:
            return None
    s = pd.to_numeric(df[close_col], errors="coerce")
    idx = pd.to_datetime(df[dcol], errors="coerce")
    out = pd.Series(s.values, index=idx).dropna().sort_index()
    out = out[~out.index.duplicated(keep="last")]
    return out[out > 0]


def _stats_from_close(px: pd.Series) -> dict:
    r = px.pct_change().dropna()
    if len(r) < 60:
        return {}
    dr = np.log(px).diff().dropna()
    full_std = float(dr.std())
    recent = dr.iloc[-126:]
    # variance ratio q=5: persistence/mean-reversion gauge
    q = 5
    rsum = dr.rolling(q).sum().dropna()
    vr = float(rsum.var() / (q * dr.var())) if dr.var() > 0 else np.nan
    # max drawdown on price
    roll_max = px.cummax()
    mdd = float(((px / roll_max) - 1.0).min())
    ann = float(dr.mean() / dr.std() * math.sqrt(252)) if dr.std() > 0 else np.nan
    return {
        "px_n": int(len(px)),
        "px_years": round((px.index[-1] - px.index[0]).days / 365.25, 1),
        "px_ann_vol": round(float(dr.std() * math.sqrt(252)), 4),
        "px_absret": round(float(dr.abs().mean()), 5),
        "px_total_ret": round(float(px.iloc[-1] / px.iloc[0] - 1.0), 3),
        "px_drift_t": round(ann, 3),
        "px_vol_ratio": round(float(recent.std() / full_std), 3)
        if full_std > 0 else np.nan,
        "px_vr5": round(vr, 3) if np.isfinite(vr) else np.nan,
        "px_maxdd": round(mdd, 3),
    }


def _combine(a: pd.Series, b: pd.Series) -> pd.Series:
    j = pd.concat([a.rename("x"), b.rename("t")], axis=1).dropna()
    if j.empty:
        return pd.Series(dtype=float)
    j["xt"] = j["x"] * j["t"]
    return j["xt"].sort_index()


def load_price_stats() -> dict:
    """series_key -> stats dict, from tracked CSVs only."""
    raw = {}

    def add(key, series):
        if series is not None and len(series) > 60:
            raw[key] = series

    add("set", _read_close(BASKET / "SET.csv"))
    add("mai", _read_close(BASKET / "MAI.csv"))
    add("set50", _read_close(BASKET / "SET50.csv"))
    add("xau", _read_close(GOLD / "xau_usd.csv"))
    add("thb", _read_close(GOLD / "usd_thb.csv"))
    add("eurusd", _read_close(GOLD / "usd_eur.csv"))
    if "xau" in raw and "thb" in raw:
        add("xau_thb", _combine(raw["xau"], raw["thb"]))
    for kf, fname in [("kfa", "K-FIXED-A.csv"), ("kwp", "K-WPBALANCED.csv"),
                      ("kfx", "K-FIXEDPRO.csv"), ("ktreasury", "K-TREASURY.csv")]:
        add(kf, _read_close(KASSET / fname, close_col="nav"))

    # Thai-stock universe pseudo-series: cross-sectional medians of stats
    stock_stats = []
    for f in sorted(BASKET.glob("*.csv")):
        if f.stem.upper() in ("SET", "MAI", "SET50", "EURO"):
            continue
        s = _read_close(f)
        if s is not None and len(s) > 250:
            st = _stats_from_close(s)
            if st:
                stock_stats.append(st)
    if stock_stats:
        med = {k: float(np.nanmedian([s[k] for s in stock_stats]))
               for k in stock_stats[0]}
        med["px_n"] = len(stock_stats)
        raw["__thuniv_stats__"] = med

    out = {k: _stats_from_close(s) for k, s in raw.items()
           if not k.startswith("__")}
    if "__thuniv_stats__" in raw:
        out["thuniv"] = raw["__thuniv_stats__"]

    # merge published hurst-DFA means (already computed price stats)
    for hf in (HURST_W126, HURST_W252):
        if not hf.exists():
            continue
        try:
            h = json.loads(hf.read_text())
        except Exception:
            continue
        for a, blk in h.get("descriptive", {}).items():
            key = {"xau_usd": "xau", "usd_thb": "thb"}.get(a, a)
            if key in out and "h_dfa" in blk:
                out[key].setdefault("px_h_dfa", blk["h_dfa"].get("mean"))
                out[key].setdefault("px_h_trend_pct",
                                    blk.get("regime_dfa_pct_time", {})
                                    .get("trending"))
    return out


ASSET_ALIASES = {
    "set": "set", "SET": "set",
    "mai": "mai", "MAI": "mai",
    "set50": "set50", "SET50": "set50", "s50": "set50", "S50": "set50",
    "set100": "thuniv", "SET100": "thuniv",
    "xau": "xau", "xauusd": "xau", "xau_usd": "xau", "XAU": "xau",
    "gc_f": "xau", "gc_f_1h": "xau", "gold": "xau", "gold-xau-thb": "xau_thb",
    "xau_thb": "xau_thb", "xauthb": "xau_thb", "XAUTHB": "xau_thb",
    "thb": "thb", "usdthb": "thb", "usd_thb": "thb", "USDTHB": "thb",
    "eurusd": "eurusd", "usd_eur": "eurusd", "EURUSD": "eurusd", "EURO": "eurusd",
    "dxy": None,
    "set-ew": "set", "set_ew": "set",
    "idx_set": "set", "idx_set100": "thuniv", "idx_set50": "set50",
    "idx_mai": "mai", "idx_tdex": "thuniv", "set_l20": "set",
    "stocks_pooled": "thuniv",
    "tdx": None, "sethd": None,
    "k-fa": "kfa", "k-fx": "kfx", "k-wp": "kwp", "k-treasury": "ktreasury",
    "K-FA": "kfa", "K-FX": "kfx", "K-WP": "kwp", "K-FX?": "kfx",
    "vi-th": "thuniv", "vi": "thuniv", "vi-us": None,
    "sector": "thuniv", "industry": "thuniv",
    "thai-stocks": "thuniv", "equity-universe": "thuniv",
    "goldthb": "xau_thb",
}

ASSET_CLASS = {
    "set": "th-index", "mai": "th-index", "set50": "th-index",
    "thuniv": "stock-universe", "xau": "metal", "xau_thb": "metal-fx",
    "thb": "fx-thb", "eurusd": "fx-usd", "dxy": "fx-dollar",
    "kfa": "fund", "kfx": "fund", "kwp": "fund", "ktreasury": "fund",
    "tdx": "th-index", "sethd": "th-etf",
}


def asset_key(asset: str):
    return ASSET_ALIASES.get(str(asset).strip().lower(),
                             ASSET_ALIASES.get(str(asset).strip(), None))


def asset_class(asset: str) -> str:
    k = asset_key(asset)
    if k is None:
        return "unknown"
    return ASSET_CLASS.get(k, "other")


# ------------------------------------------------------------- features ----

def parse_signal(sig: str) -> dict:
    """Parse screen signal names like 'px>sma20', 'mom63>0', 't50&m20',
    'ens>=2' into indicator/lookback/direction features."""
    s = str(sig).strip().lower()
    out = {"sig_indicator": "other", "sig_lookback": np.nan,
           "sig_direction": "other", "sig_n_members": np.nan}
    if s.startswith("ens"):
        m = re.search(r">=\s*(\d+)", s)
        out["sig_indicator"] = "ensemble"
        out["sig_direction"] = "mom"
        out["sig_n_members"] = float(m.group(1)) if m else np.nan
        return out
    # split on '&' for composites like t50&m20
    parts = [p for p in re.split(r"[&|]", s) if p]
    lbs = []
    inds = []
    for p in parts:
        m = re.match(r"([a-zA-Z]+)\s*([><=!]+)\s*(-?[\d.]+)", p.strip())
        if m:
            name, op, val = m.group(1), m.group(2), m.group(3)
            inds.append(name)
            try:
                lbs.append(float(val))
            except ValueError:
                pass
            if "mom" in name:
                out["sig_direction"] = "mom"
            elif "rsi" in name:
                out["sig_direction"] = "mom" if ">" in op and float(val) >= 50 \
                    else ("rev" if "<" in op else "mom")
            elif "sma" in name or name == "px":
                out["sig_direction"] = "mom" if ">" in op else "rev"
        else:
            m2 = re.match(r"([a-zA-Z]+)", p.strip())
            if m2:
                inds.append(m2.group(1))
    if inds:
        out["sig_indicator"] = inds[0]
    # lookback = max numeric param seen (sma20 -> 20; t50&m20 -> 50)
    cand = [v for v in lbs]
    if cand:
        out["sig_lookback"] = max(cand)
    if out["sig_indicator"] == "other" and parts:
        out["sig_indicator"] = parts[0][:12]
    return out


def band_days(band: str) -> float:
    m = re.match(r"(\d+)-(\d+)d", band)
    if m:
        lo, hi = float(m.group(1)), float(m.group(2))
        return math.sqrt(lo * hi)
    m = re.match(r"(\d+)d\+", band)
    if m:
        return float(m.group(1)) * 1.5
    return np.nan


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return np.nan


def _i(x):
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return -1


# ------------------------------------------------------------ row builders --
# Each loader appends dicts: {family, variant, group, rank_sub, y, y_bin,
#                             feats:{...}}

def row(family, variant, group, y, feats, y_bin=None, rank_sub=None):
    if y is None or (isinstance(y, float) and not math.isfinite(y)):
        return None
    return {"family": family, "variant": str(variant), "group": group,
            "rank_sub": rank_sub or group, "y": float(y),
            "y_bin": y_bin, "feats": feats}


def base_feats(asset=None, **kw):
    f = {}
    if asset is not None:
        k = asset_key(asset)
        f["asset"] = str(asset)
        f["asset_key"] = k if k else "none"
        f["asset_class"] = asset_class(asset)
    f.update(kw)
    return f


BARS_TO_DAYS = {4: 0.5, 7: 1.0, 35: 5.0, 175: 21.0}


def load_signal_csv(path, family, horizon_col, intraday=False):
    rows = []
    df = pd.read_csv(path)
    for _, r in df.iterrows():
        pf = parse_signal(r["signal"])
        sig = str(r["signal"])
        mem = np.nan
        m = re.match(r"ens>=\s*(\d+)", sig)
        if m:
            mem = float(m.group(1))
        hv = _f(r.get("horizon", r.get(horizon_col)))
        if intraday:
            hv = BARS_TO_DAYS.get(int(hv), hv / 7.0) if hv == hv else hv
        feats = base_feats(
            r["asset"], horizon_d=hv,
            lookback_d=pf["sig_lookback"], direction=pf["sig_direction"],
            sig_indicator=pf["sig_indicator"], universe_n=np.nan,
            cost_bp=np.nan, n_members=mem if mem == mem else pf["sig_n_members"],
        )
        rows.append(row(family, f"{r['asset']}|{sig}|h{r.get(horizon_col,'')}",
                        family, _f(r["edge_all"]), feats,
                        y_bin=(str(r.get("survive", "")).lower() == "true"
                               if "survive" in r else None)))
    return [x for x in rows if x]


def load_regime_calendar():
    rows = []
    df = pd.read_csv(R / "2026-12-14-regime-calendar-grid.csv")
    for _, r in df.iterrows():
        pf = parse_signal(r["signal"])
        feats = base_feats(r["asset"], horizon_d=_f(r["horizon"]),
                           lookback_d=pf["sig_lookback"],
                           direction=pf["sig_direction"],
                           sig_indicator=pf["sig_indicator"],
                           regime=str(r["regime"]))
        rows.append(row("regime-calendar",
                        f"{r['asset']}|{r['signal']}|h{r['horizon']}|{r['regime']}",
                        "regime-calendar", _f(r["edge_vs_uncond"]), feats))
    return [x for x in rows if x]


def load_robust():
    rows = []
    df = pd.read_csv(R / "2026-12-14-screen-robust-costs.csv")
    for _, r in df.iterrows():
        pf = parse_signal(r["signal"])
        feats = base_feats(r["asset"], horizon_d=_f(r["horizon"]),
                           lookback_d=pf["sig_lookback"],
                           direction=pf["sig_direction"],
                           sig_indicator=pf["sig_indicator"],
                           cls=str(r["cls"]), cost_bp=_f(r["cost_bps_side"]))
        rows.append(row("robust-costs",
                        f"{r['asset']}|{r['signal']}|h{r['horizon']}|{r['cls']}|c{r['cost_bps_side']}",
                        "robust-costs", _f(r["net_sharpe"]), feats))
    df = pd.read_csv(R / "2026-12-14-screen-robust-ensemble.csv")
    for _, r in df.iterrows():
        feats = base_feats(r["asset"], horizon_d=_f(r["horizon"]),
                           direction="mom", sig_indicator="ensemble",
                           n_members=float(len(str(r.get("members", ""))
                                                .split("|"))),
                           cls="ensemble")
        rows.append(row("robust-ensemble",
                        f"{r['asset']}|{r['signal']}|h{r['horizon']}",
                        "robust-ensemble", _f(r["net_sharpe"]), feats))
    return [x for x in rows if x]


def load_spectral():
    rows = []
    d = json.loads((EE / "spectral-screen-2026-12-15.json").read_text())
    for pass_name, p in d["passes"].items():
        for kind in ("evt_cells", "allday_cells", "vol_cells"):
            for cell, st in p.get(kind, {}).items():
                parts = cell.split("|")
                # series|pass|band|flavor-side|h<h>
                if len(parts) != 5:
                    continue
                series, _p, band, flavor, hh = parts
                hz = _f(hh.lstrip("h"))
                flavor_kind = "vol" if "vol" in flavor else (
                    "mom" if flavor.startswith("mom") else "rev")
                side = ""
                m = re.search(r"-(up|dn)$", flavor)
                if m:
                    side = m.group(1)
                direction = {"mom": "mom", "rev": "rev", "vol": "vol"}[flavor_kind]
                feats = base_feats(
                    series, horizon_d=hz, lookback_d=band_days(band),
                    direction=direction, sig_indicator="spectral",
                    band=band, cell_kind=kind.split("_")[0],
                    side=side, is_lookahead=1 if pass_name == "zp" else 0,
                    flavor=flavor_kind)
                grp = f"spectral|{kind.split('_')[0]}"
                sv = st.get("survives")
                rows.append(row("spectral", f"{pass_name}|{cell}", grp,
                                _f(st.get("edge")), feats,
                                y_bin=(bool(sv) if sv is not None else None)))
    # mom6 allday reference cells
    for cell, st in d.get("mom6_allday_cells", {}).items():
        parts = cell.split("|")
        if len(parts) != 4:
            continue
        series, _sig, _allday, hh = parts
        feats = base_feats(series, horizon_d=_f(hh.lstrip("h")),
                           lookback_d=126.0, direction="mom",
                           sig_indicator="mom6", cell_kind="allday",
                           is_lookahead=0)
        rows.append(row("spectral", f"mom6|{cell}", "spectral|allday",
                        _f(st.get("edge")), feats))
    return [x for x in rows if x]


def load_candlestick():
    rows = []
    d = json.loads((EE / "candlestick-screen-2026-12-15.json").read_text())
    for leg_name, leg in d["legs"].items():
        uni = _i(leg.get("symbols", 0))
        asset = "thuniv" if "pit" in leg_name or "daily" in leg_name \
            else "thuniv"
        for cell, st in leg.get("grid", {}).items():
            det, hh = cell.rsplit("|", 1)
            feats = base_feats(
                asset, horizon_d=_f(hh.lstrip("h")), direction="event",
                sig_indicator="candlestick", pattern=det, leg=leg_name,
                universe_n=float(uni), cost_bp=30.0)
            grp = f"candlestick|{leg_name}"
            rows.append(row("candlestick", f"{leg_name}|{cell}", grp,
                            _f(st.get("edge")), feats,
                            y_bin=bool(st.get("survives"))))
    return [x for x in rows if x]


def load_ordinal_grammar():
    rows = []
    d = json.loads((EE / "ordinal-grammar-2026-12-15.json").read_text())
    tgt_h = {"ret1": 1.0, "ret5": 5.0, "ret20": 20.0, "rv20": np.nan}
    for r in d:
        pat = str(r["pattern"])
        digs = [int(c) for c in pat if c.isdigit()]
        n_up = sum(1 for c in digs if c >= 2)
        n_dn = sum(1 for c in digs if c <= 0)
        runs = 1 + sum(1 for a, b in zip(digs, digs[1:]) if a != b) \
            if len(digs) > 1 else 1
        feats = base_feats(
            r["asset"], horizon_d=tgt_h.get(r["target"], np.nan),
            lookback_d=float(r["n"]), direction="pattern",
            sig_indicator="ordinal-grammar", alphabet_a=_f(r["a"]),
            ngram_n=_f(r["n"]), pattern_len=len(pat),
            pat_up_frac=(n_up / len(digs)) if digs else np.nan,
            pat_runs=float(runs), target=r["target"])
        grp = f"ordinal-grammar|{r['target']}"
        rows.append(row("ordinal-grammar",
                        f"{r['asset']}|a{r['a']}|n{r['n']}|{pat}|{r['target']}",
                        grp, _f(r["t"]), feats,
                        y_bin=bool(r.get("fdr_pass"))))
    return [x for x in rows if x]


def load_causality():
    rows = []
    df = pd.read_csv(EE / "causality-screen-2026-12-15-grid.csv")
    for _, r in df.iterrows():
        src, dst = str(r["pair"]).split("->")
        feats = base_feats(
            dst, horizon_d=_f(r["horizon"]), lookback_d=_f(r["lag"]),
            direction="causal", sig_indicator="transfer-entropy",
            asset_src=src, asset_dst=dst)
        grp = f"causality|h{_i(r['horizon'])}"
        rows.append(row("causality", f"{r['pair']}|l{r['lag']}|h{r['horizon']}",
                        grp, _f(r["te"]), feats))
    return [x for x in rows if x]


def load_intraday_hours():
    rows = []
    df = pd.read_csv(EE / "intraday-structure-2026-12-15-hours.csv")
    for _, r in df.iterrows():
        feats = base_feats(r["series"], horizon_d=0.04,
                           lookback_d=np.nan, direction="session",
                           sig_indicator="intraday-hour",
                           hour_ict=_f(r["hour_ict"]),
                           n_days=_f(r["n_days"]))
        rows.append(row("intraday-hours",
                        f"{r['series']}|h{r['hour_ict']}",
                        "intraday-hours", _f(r["edge_bp"]), feats))
    return [x for x in rows if x]


def load_determinism_panel():
    rows = []
    path = EE / "determinism-screen-2026-12-15-panel.csv.gz"
    df = pd.read_csv(path)
    # subsample dates to keep row count sane? keep all — 6k rows fine
    for _, r in df.iterrows():
        feats = base_feats(
            r["asset"], horizon_d=20.0, lookback_d=_f(r["window"]),
            direction="state", sig_indicator="determinism",
            det=_f(r["det"]), lam=_f(r["lam"]), rr=_f(r["rr"]),
            lbar=_f(r["lbar"]), vg_g=_f(r["vg_g"]), vg_h=_f(r["vg_h"]),
            vg_deg=_f(r["vg_deg"]), mtf_score=_f(r["mtf_score"]))
        grp = f"detpanel|{r['asset']}|w{_i(r['window'])}"
        rows.append(row("determinism-panel",
                        f"{r['asset']}|w{_i(r['window'])}|{r['date']}",
                        grp, _f(r["ret20"]), feats))
    return [x for x in rows if x]


def load_lyapunov():
    rows = []
    d = json.loads((EE / "lyapunov-2026-12-15.json").read_text())
    for r in d:
        p = max(_f(r.get("p_lam")), 1e-12)
        sig = min(-math.log10(p), 12.0)
        feats = base_feats(r["asset"], horizon_d=np.nan,
                           lookback_d=np.nan, direction="diag",
                           sig_indicator="lyapunov", tau=_f(r.get("tau")),
                           embed_win=_f(r.get("win")), m=_f(r.get("m")),
                           lam=_f(r.get("lam")), cd=_f(r.get("cd")))
        rows.append(row("lyapunov",
                        f"{r['asset']}|w{_i(r.get('win'))}|t{_i(r.get('tau'))}|m{_i(r.get('m'))}",
                        "lyapunov", sig, feats))
    return [x for x in rows if x]


def load_tda_pilot():
    rows = []
    d = json.loads((EE / "tda-pilot-2026-12-18.json").read_text())
    for r in d["results"]:
        n_ep = _f(r.get("n_episodes"))
        pre = _f(r.get("n_pre_hit"))
        y = pre / n_ep if n_ep and n_ep > 0 else np.nan
        mv = re.match(r"m(\d+)_t(\d+)", str(r.get("variant", "")))
        feats = base_feats(r["series"], horizon_d=250.0,
                           lookback_d=250.0, direction="diag",
                           sig_indicator="tda-pilot",
                           embed_m=_f(mv.group(1)) if mv else np.nan,
                           embed_tau=_f(mv.group(2)) if mv else np.nan,
                           feature=str(r.get("feature", "")),
                           far=_f(r.get("far")), far_rv20=_f(r.get("far_rv20")),
                           rho_rv20=_f(r.get("rho_rv20")))
        grp = f"tda|{r['series']}"
        rows.append(row("tda-pilot",
                        f"{r['series']}|{r['variant']}|{r['feature']}",
                        grp, y, feats))
    return [x for x in rows if x]


def load_session_intraday():
    rows = []
    for fn, ev in [("session-intraday-h0-eval1-2026-12-15.json", "h0-eval1"),
                   ("session-gapfade-revival-2026-12-18.json", "gapfade-revival")]:
        p = TSE / fn
        if not p.exists():
            continue
        d = json.loads(p.read_text())
        for tier, strats in d.get("tiers", {}).items():
            uni = {"idx": 1.0, "liq": 20.0, "all": 106.0}.get(tier, np.nan)
            for sname, s in strats.items():
                feats = base_feats("thuniv", horizon_d=0.04,
                                   lookback_d=np.nan,
                                   direction=("rev" if "rev" in sname or
                                              "fade" in sname else "mom"),
                                   sig_indicator=f"session-{sname}",
                                   tier=tier, universe_n=uni,
                                   eval_name=ev)
                rows.append(row("session-intraday",
                                f"{ev}|{tier}|{sname}",
                                f"session-intraday|{ev}",
                                _f(s.get("day_net_mean_bp")), feats))
    return [x for x in rows if x]


def load_mai_grid():
    rows = []
    df = pd.read_csv(EE / "mai-dual-mom-2026-12-15-grid.csv")
    for _, r in df.iterrows():
        feats = base_feats("mai", horizon_d=63.0,
                           lookback_d=_f(r["mom_n"]), direction="mom",
                           sig_indicator="dual-momentum",
                           sma_exit=_f(r["sma_exit"]), thb_filter=str(r["thb"]),
                           cost_pct=_f(r["cost_pct"]))
        rows.append(row("mai-dual-mom-grid",
                        f"m{_i(r['mom_n'])}|s{_i(r['sma_exit'])}|{r['thb']}|c{r['cost_pct']}",
                        "mai-dual-mom-grid", _f(r["sharpe"]), feats))
    return [x for x in rows if x]


def load_mom6_pit():
    rows = []
    d = json.loads((EE / "mom6-pit-2026-12-15.json").read_text())
    for r in d.get("perturbation", []):
        feats = base_feats("thuniv", horizon_d=126.0,
                           lookback_d=_f(r.get("lb")), direction="mom",
                           sig_indicator="stock-mom6",
                           topn=_f(r.get("topn")), min_to=_f(r.get("min_to")),
                           cost_per_side=_f(r.get("cost_per_side", 0.0015)))
        rows.append(row("mom6-pit-grid",
                        f"lb{_i(r.get('lb'))}|tn{_i(r.get('topn'))}|to{_f(r.get('min_to'))}",
                        "mom6-pit-grid", _f(r.get("sharpe")), feats))
    return [x for x in rows if x]


def load_vi_book():
    rows = []
    for fn in ["vi-th-pit-book-2026-12-15.json",
               "vi-th-pit-book-costv2-2026-12-15.json"]:
        p = EE / fn
        if not p.exists():
            continue
        d = json.loads(p.read_text())
        tag = "costv2" if "costv2" in fn else "pit"
        for key, cell in d.get("grid_pit", {}).items():
            scorer, gate, m = (key.split("|") + ["", "", ""])[:3]
            feats = base_feats("vi-th", horizon_d=252.0, lookback_d=np.nan,
                               direction="value-mom", sig_indicator="vi-book",
                               scorer=scorer, gate=_f(gate[1:]) if gate else np.nan,
                               min_hold=_f(m[1:]) if m else np.nan,
                               eval_tag=tag)
            rows.append(row("vi-th-book-grid", f"{tag}|{key}",
                            "vi-th-book-grid", _f(cell.get("sharpe")), feats))
        for key, cell in d.get("sims", {}).items():
            uni, scorer = (key.split(":") + [""])[:2]
            feats = base_feats("vi-th", horizon_d=252.0, lookback_d=np.nan,
                               direction="value-mom", sig_indicator="vi-book",
                               scorer=scorer, universe_tag=uni, eval_tag=tag)
            rows.append(row("vi-th-book-grid", f"{tag}|sim|{key}",
                            "vi-th-book-grid", _f(cell.get("sharpe")), feats))
    return [x for x in rows if x]


def _metric_cell(cell):
    for k in ("sharpe", "ann_pct", "t_stat", "excess", "capture_median_pct"):
        if isinstance(cell, dict) and k in cell:
            return _f(cell[k]), k
    return np.nan, None


def load_sector_mom12_pit():
    rows = []
    d = json.loads((EE / "sector-mom12-pit-2026-12-15.json").read_text())

    def emit(path, cell, gran, timing):
        if not isinstance(cell, dict):
            return
        if "sharpe" in cell:
            variant = path[-1] if path else "cell"
            overlay = variant == "overlay"
            feats = base_feats("sector", horizon_d=252.0,
                               lookback_d=12.0 * 21.0, direction="mom",
                               sig_indicator="sector-mom12",
                               granularity=gran, timing=timing,
                               overlay=overlay, metric="sharpe")
            rows.append(row("sector-mom12-pit",
                            f"{gran}|{timing}|{'|'.join(path)}",
                            "sector-mom12-pit|sharpe",
                            _f(cell.get("sharpe")), feats))
        else:
            for k, v in cell.items():
                if isinstance(v, dict) and k not in (
                        "bench_buyhold", "ew_all_pit", "veto_months",
                        "invested_months", "per_year_sum_pct"):
                    emit(path + [k], v, gran, timing)

    for gran, g in d.get("levels", {}).items():
        for timing in ("eop", "bop"):
            t = g.get(timing)
            if isinstance(t, dict):
                for k, v in t.items():
                    if isinstance(v, dict):
                        emit([k], v, gran, timing)
    return [x for x in rows if x]


def load_sector_rotation():
    rows = []
    p = R / "set-sector-rotation-2026-12-14.json"
    if not p.exists():
        return rows
    d = json.loads(p.read_text())
    for lb, cell in d.get("h2", {}).items():
        if not isinstance(cell, dict):
            continue
        # cells like spread_all / coarse / fine
        subs = cell if any(isinstance(v, dict) and "ann_pct" in v
                           for v in cell.values()) else {"all": cell}
        for sub, m in subs.items():
            if not isinstance(m, dict):
                continue
            y = _f(m.get("ann_pct", m.get("t_stat")))
            if not np.isfinite(y):
                continue
            lbm = 21.0 if lb == "mom1" else 63.0 if lb == "mom3" else \
                126.0 if lb == "mom6" else 252.0 if lb == "mom12" else np.nan
            feats = base_feats("sector", horizon_d=63.0, lookback_d=lbm,
                               direction="mom", sig_indicator="sector-rotation",
                               lookback=lb, granularity=sub,
                               demeaned=("demean" in lb))
            rows.append(row("sector-rotation",
                            f"h2|{lb}|{sub}", "sector-rotation", y, feats))
    return [x for x in rows if x]


def load_sector_ls():
    rows = []
    p = R / "set-sector-ls-2026-12-15.json"
    if not p.exists():
        return rows
    d = json.loads(p.read_text())
    lbm = {"mom1": 21.0, "mom3": 63.0, "mom6": 126.0, "mom12": 252.0}
    for gran, g in d.get("levels", {}).items():
        for lb, variants in g.get("lookbacks", {}).items():
            for vname, cell in variants.items():
                if not isinstance(cell, dict) or "ann_pct" not in cell:
                    continue
                regime = "all"
                if vname == "regime_up":
                    regime = "up"
                elif vname == "regime_down":
                    regime = "down"
                elif vname.startswith("net"):
                    regime = vname
                feats = base_feats("sector", horizon_d=63.0,
                                   lookback_d=lbm.get(lb, np.nan),
                                   direction="mom", sig_indicator="sector-ls",
                                   granularity=gran, lookback=lb,
                                   cost_model=vname, regime=regime)
                rows.append(row("sector-ls",
                                f"{gran}|{lb}|{vname}", "sector-ls",
                                _f(cell.get("ann_pct")), feats))
    return [x for x in rows if x]


def load_respec_liqgate():
    rows = []
    p = TSE / "respec-liqgate" / "respec-scorecards.json"
    if not p.exists():
        return rows
    d = json.loads(p.read_text())
    head = d.get("oracle_headline", {})
    for vid, v in d.get("variants", {}).items():
        h = head.get(vid, {})
        param = _f(v.get("param"))
        for uni, y in [("set100", _f(h.get("capture_median_pct"))),
                       ("set50", _f(h.get("set50_sensitivity")))]:
            if not np.isfinite(y):
                continue
            feats = base_feats("thuniv", horizon_d=126.0, lookback_d=126.0,
                               direction="mom", sig_indicator="mom6-liqgate",
                               gate=str(v.get("gate", "none")),
                               gate_param=param, universe_tag=uni)
            rows.append(row("respec-liqgate", f"{vid}|{uni}",
                            "respec-liqgate", y, feats))
    return [x for x in rows if x]


def load_cost_model_v2():
    rows = []
    p = EE / "cost-model-v2-2026-12-15.json"
    if not p.exists():
        return rows
    d = json.loads(p.read_text())
    for strat, s in d.get("survivors", {}).items():
        legs = s.get("legs") or s.get("legs_cagr_excess") or {}
        for leg, cell in legs.items():
            if not isinstance(cell, dict):
                continue
            y = _f(cell.get("sharpe", cell.get("excess")))
            metric = "sharpe" if "sharpe" in cell else "excess"
            if not np.isfinite(y):
                continue
            mult = 2.0 if "x2" in leg else 1.0
            gran = "name" if "name" in leg else "sector"
            feats = base_feats(
                "vi-th" if "vi" in strat or "dividend" in strat
                else "sector",
                horizon_d=252.0, lookback_d=np.nan, direction="value-mom",
                sig_indicator="cost-model-v2", strategy=strat, cost_leg=leg,
                cost_mult=mult, selection=gran, metric=metric)
            rows.append(row("cost-model-v2", f"{strat}|{leg}",
                            f"cost-model-v2|{metric}", y, feats))
    return [x for x in rows if x]


BOOK_ASSET = [
    ("vi", "vi-th"), ("gold", "xau_thb"), ("xau", "xau_thb"),
    ("sector", "thuniv"), ("god-pit", "thuniv"), ("neglect", "thuniv"),
    ("liquidity", "thuniv"), ("momentum", "thuniv"), ("mom", "thuniv"),
    ("mean-reversion", "thuniv"), ("mr-", "thuniv"), ("session", "thuniv"),
    ("candlestick", "thuniv"), ("mai", "mai"), ("set-", "thuniv"),
]


def _book_asset_hint(text: str) -> str:
    t = text.lower()
    for kw, a in BOOK_ASSET:
        if kw in t:
            return a
    return "thuniv"


def _walk_scorecard_metrics(obj, path=(), ctx=None, out=None,
                            depth=0):
    """Recursively find dicts carrying a headline metric (sharpe, else
    excess/cagr). Skips benchmark/oracle/hindsight/per-year subtrees —
    those are comparators or non-variants."""
    if out is None:
        out = []
    if ctx is None:
        ctx = {}
    if depth > 5 or not isinstance(obj, dict):
        return out
    p = "/".join(str(x) for x in path)
    if any(b in p.lower() for b in ("bench", "oracle", "hindsight",
                                    "per_year", "by_year", "daily_bp")):
        return out
    new_ctx = dict(ctx)
    for k in ("id", "strategy", "strategy_id", "universe", "window",
              "card"):
        if k in obj and isinstance(obj[k], (str, int, float)):
            new_ctx.setdefault(k, obj[k])
    sharpe = obj.get("sharpe")
    if isinstance(sharpe, (int, float)) and not isinstance(sharpe, bool):
        out.append({"path": p, "metric": "sharpe", "y": float(sharpe),
                    "ctx": new_ctx, "cell": obj})
        return out  # don't descend into a metric dict's children
    if "excess" in obj and isinstance(obj.get("years", obj.get("n_periods")),
                                      (int, float)):
        out.append({"path": p, "metric": "excess", "y": float(obj["excess"]),
                    "ctx": new_ctx, "cell": obj})
        return out
    for k, v in obj.items():
        if isinstance(v, dict):
            _walk_scorecard_metrics(v, path + (k,), new_ctx, out, depth + 1)
        elif isinstance(v, list):
            for i, item in enumerate(v[:60]):
                if isinstance(item, dict):
                    _walk_scorecard_metrics(item, path + (f"{k}[{i}]",),
                                            new_ctx, out, depth + 1)
    return out


def load_book_scorecards():
    rows = []
    seen = set()

    def emit(vid, y, metric, feats, source):
        if not np.isfinite(y):
            return
        key = (vid, metric, round(float(y), 4))
        if key in seen:
            return
        seen.add(key)
        grp = f"book-scorecards|{metric}"
        rows.append(row("book-scorecards", vid, grp, y,
                        {**feats, "metric": metric, "src": source}))

    def book_feats(vid, metric, cell, source):
        strat = str(cell.get("ctx", {}).get("strategy") or
                    cell.get("ctx", {}).get("id") or vid)
        hint = f"{strat} {vid} {source}"
        return base_feats(_book_asset_hint(hint), horizon_d=np.nan,
                          lookback_d=np.nan, direction="value-mom",
                          sig_indicator=f"book:{strat[:40]}",
                          strategy=strat[:60], src_tag=source,
                          universe_tag=str(cell.get("ctx", {})
                                           .get("universe", ""))[:40])

    # --- registry: emit rows only where the registry itself carries
    # metrics (pit_rescore sharpe per universe); param metadata still
    # attached via exact_rules regex below for strategies that have none.
    reg = json.loads((REPO / "experiments/trading-strategy-eval/"
                      "strategy-registry.json").read_text())
    for s in reg.get("strategies", []):
        sid = s.get("id", "?")
        mech = str(s.get("edge_hypothesis", "")).lower()
        mech_kw = [t for kw, t in
                   [("momentum", "momentum"), ("reversal", "reversal"),
                    ("value", "value"), ("quality", "quality"),
                    ("liquidity", "liquidity"), ("neglect", "neglect"),
                    ("volatil", "vol"), ("dividend", "dividend"),
                    ("overnight", "overnight"), ("season", "seasonality"),
                    ("yield", "yield"), ("earnings", "earnings")]
                   if kw in mech]
        # numeric params from exact_rules json text
        er_txt = json.dumps(s.get("exact_rules") or {})
        days = [int(m.group(1)) for m in
                re.finditer(r'"(?:\w*window\w*|lookback|_days|days)"\s*:\s*(\d+)',
                            er_txt)]
        tops = [int(g) for m in
                re.finditer(r'"top_?n?"?\s*:\s*(\d+)|top\s+(\d+)', er_txt)
                for g in m.groups() if g is not None]
        lb = max(days) if days else np.nan
        uni_n = float(tops[0]) if tops else np.nan
        hm = {"H1-days": 1.0, "H1-weeks": 5.0, "H1-3-months": 63.0,
              "H2-weeks-to-H3-months": 63.0, "H3-months": 63.0,
              "H6-months": 126.0, "H1-year": 252.0}.get(
                  str(s.get("primary_horizon", "")), np.nan)
        base_f = dict(
            reg_asset_class=str(s.get("asset_class", "")),
            horizon_tag=str(s.get("primary_horizon", "")),
            horizon_d=hm,
            universe_tag=str((s.get("universe") or {}).get("primary", "")),
            status=str(s.get("status", "")), mechanism="|".join(mech_kw)
            or "other", lookback_d=lb, universe_n=uni_n,
            direction="value-mom", sig_indicator=f"registry:{sid}")
        pr = s.get("pit_rescore") or {}
        for sub in ("set100_pit", "set50_pit", "current_constituent"):
            cell = pr.get(sub)
            if isinstance(cell, dict) and "sharpe" in cell:
                emit(f"registry|{sid}|{sub}", _f(cell["sharpe"]), "sharpe",
                     {**base_f, "asset": "thuniv",
                      "asset_key": "thuniv", "asset_class": "stock-universe",
                      "pit_tag": sub}, "registry-pit")
        # recursive metric hunt inside evaluation/paper_summary/basket_oracle
        for fld in ("evaluation", "paper_summary", "basket_oracle",
                    "executable_proxy"):
            sub = s.get(fld)
            if isinstance(sub, dict):
                for hit in _walk_scorecard_metrics(sub, depth=0)[:4]:
                    emit(f"registry|{sid}|{fld}|{hit['path'][-40:]}",
                         hit["y"], hit["metric"],
                         {**base_f, "asset": "thuniv",
                          "asset_key": "thuniv",
                          "asset_class": "stock-universe",
                          "pit_tag": fld}, "registry")

    # --- vi scoreboard forward books
    p = R / "vi-scoreboard-2026-12-15.json"
    if p.exists():
        d = json.loads(p.read_text())
        for v in d.get("variants", []):
            y = _f(v.get("excess_pct", v.get("excess")))
            if not np.isfinite(y):
                y = _f(v.get("ret_pct")) - _f(v.get("bench_pct"))
            vid = str(v.get("id", "?"))
            emit(f"scoreboard|{vid}", y, "excess",
                 base_feats("vi-th", horizon_d=np.nan, lookback_d=np.nan,
                            direction="value-mom",
                            sig_indicator=f"book:{v.get('family','')}",
                            book=str(v.get("book", "")),
                            tag=str(v.get("tag", "")),
                            days_live=_f(v.get("days_live"))),
                 f"scoreboard-{v.get('evidence','?')}")

    # --- vi-eval-costv2 strategy legs
    p = EE / "vi-eval-costv2-2026-12-15.json"
    if p.exists():
        d = json.loads(p.read_text())
        for sid, s in d.get("strategies", {}).items():
            for leg, cell in s.get("legs", {}).items():
                if not isinstance(cell, dict):
                    continue
                y = _f(cell.get("excess", cell.get("cagr")))
                emit(f"vieval|{sid}|{leg}", y, "excess",
                     base_feats("vi-th", horizon_d=252.0, lookback_d=np.nan,
                                direction="value-mom",
                                sig_indicator=f"vieval:{sid}",
                                cost_leg=leg), "vi-eval-costv2")

    # --- generic scorecard JSON extractor (scorecards, pit rescores,
    # sector basket, mai proxy, god-pit floors, TR wave1)
    score_files = []
    score_files += list(TSE.glob("*/scorecard.json"))
    score_files += list(TSE.glob("*/sector-basket-*.json"))
    score_files += list(TSE.glob("mai-proxy-2026-12-15/*.json"))
    score_files += [
        TSE / "wave1-scorecards.json",
        TSE / "total-return-2026-12-15/wave1-scorecard-tr/wave1-scorecards.json",
        TSE / "total-return-2026-12-15/pit-scorecard-tr/pit-scorecard.json",
        TSE / "total-return-2026-12-15/pit-scorecard-rawbreaks/pit-scorecard.json",
        R / "god-pit-liquidity-premium-2026-12-15/pit-scorecard.json",
        R / "god-pit-liquidity-premium-2026-12-15-scrub/scrub-scorecard.json",
        R / "neglect-liquidity-pit-universe-2026-12-14/pit-scorecard.json",
        R / "set-sector-paper-sector-mom12-regime6m-2026-12-14.json",
    ]
    for p in score_files:
        if not p.exists():
            continue
        try:
            d = json.loads(p.read_text())
        except Exception:
            continue
        rel = str(p.relative_to(REPO))
        top_strat = ""
        if isinstance(d, dict):
            top_strat = str(d.get("strategy") or d.get("strategy_id") or "")
        for hit in _walk_scorecard_metrics(d)[:80]:
            ctx = hit.get("ctx", {})
            strat = str(ctx.get("strategy") or ctx.get("id") or
                        top_strat or p.stem)
            vid = f"scorecard|{p.stem}|{strat}|{hit['path'][-50:]}"
            emit(vid, hit["y"], hit["metric"],
                 {**book_feats(vid, hit["metric"], hit, rel),
                  "metric": hit["metric"], "src": rel[-40:]}, rel)
    return [x for x in rows if x]


LOADERS = [
    lambda: load_signal_csv(R / "2026-12-14-signal-screen-grid-daily.csv",
                            "sig-daily", "horizon"),
    lambda: load_signal_csv(R / "2026-12-14-signal-screen-grid-intraday.csv",
                            "sig-intraday", "horizon_bars", intraday=True),
    lambda: load_signal_csv(R / "2026-12-14-gold-intraday-grid.csv",
                            "sig-gold1h", "horizon_bars", intraday=True),
    load_regime_calendar,
    load_robust,
    load_spectral,
    load_candlestick,
    load_ordinal_grammar,
    load_causality,
    load_intraday_hours,
    load_determinism_panel,
    load_lyapunov,
    load_tda_pilot,
    load_session_intraday,
    load_mai_grid,
    load_mom6_pit,
    load_vi_book,
    load_sector_mom12_pit,
    load_sector_rotation,
    load_sector_ls,
    load_respec_liqgate,
    load_cost_model_v2,
    load_book_scorecards,
]


# ------------------------------------------------------------------ model --

def build_frame(rows, price_stats):
    df = pd.DataFrame(rows)
    # explode feats
    fdf = pd.json_normalize(df["feats"]).add_prefix("f_")
    df = pd.concat([df.drop(columns=["feats"]), fdf], axis=1)
    # attach asset price stats
    for skey, st in price_stats.items():
        mask = df["f_asset_key"] == skey
        for k, v in st.items():
            col = f"ast_{k}"
            df.loc[mask, col] = v
    # categorical -> string for dummies (keep NaN as pd.NA)
    cat_cols = [c for c in df.columns if c.startswith("f_") and
                df[c].dtype == object]
    for c in cat_cols:
        df[c] = df[c].astype("string").replace(
            {"nan": pd.NA, "None": pd.NA, "": pd.NA})
    # numeric coercion for f_ cols that are object-but-numeric
    for c in df.columns:
        if c.startswith("f_") and df[c].dtype == object:
            num = pd.to_numeric(df[c], errors="coerce")
            if num.notna().sum() > df[c].notna().sum() * 0.8:
                df[c] = num
    # 'string' dtype cols also count as categorical downstream
    for c in df.columns:
        if c.startswith("f_") and str(df[c].dtype) == "string":
            num = pd.to_numeric(df[c], errors="coerce")
            if num.notna().sum() > df[c].notna().sum() * 0.8:
                df[c] = num
    return df


def midrank_pct(s: pd.Series) -> pd.Series:
    """Midrank percentile in (0,1)."""
    return s.rank(method="average", pct=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-json", required=True)
    ap.add_argument("--out-csv", default=None,
                    help="optional path for the assembled variant table")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()

    print("loading price stats...", file=sys.stderr)
    price_stats = load_price_stats()
    print(f"  {len(price_stats)} series", file=sys.stderr)

    rows = []
    fam_counts = {}
    for loader in LOADERS:
        try:
            rs = loader()
        except Exception as e:  # noqa: BLE001
            print(f"  loader {loader.__name__} FAILED: {e}", file=sys.stderr)
            continue
        rows.extend(rs)
        for r in rs:
            fam_counts[r["family"]] = fam_counts.get(r["family"], 0) + 1
    print(f"assembled {len(rows)} variant rows", file=sys.stderr)
    for f, n in sorted(fam_counts.items()):
        print(f"  {f:24s} {n}", file=sys.stderr)

    df = build_frame(rows, price_stats)
    if a.out_csv:
        df.to_csv(a.out_csv, index=False)
        print(f"wrote {a.out_csv} ({len(df)} rows)", file=sys.stderr)
    # y_rank: midrank pct of y within (family, group)
    df["y_rank"] = df.groupby(["family", "group"])["y"].transform(midrank_pct)

    feat_cols = [c for c in df.columns
                 if c.startswith("f_") or c.startswith("ast_")]
    # drop pure-id cols
    drop = {"f_asset", "f_asset_key", "f_variant"}
    feat_cols = [c for c in feat_cols if c not in drop]

    X_all = df[feat_cols].copy()
    # one-hot categoricals: anything non-numeric/non-bool (pandas 3 uses
    # 'str' dtype for strings — dtype==object no longer catches them)
    from pandas.api.types import is_bool_dtype, is_numeric_dtype
    cat_cols = [c for c in feat_cols
                if not (is_numeric_dtype(X_all[c]) or
                        is_bool_dtype(X_all[c]))]
    X = pd.get_dummies(X_all, columns=cat_cols, dummy_na=False)
    X = X.astype(float)
    y_rank = df["y_rank"].to_numpy()
    families = df["family"].to_numpy()
    y_raw = df["y"].to_numpy()
    groups = df["group"].to_numpy()
    rank_subs = df["rank_sub"].to_numpy()
    y_bin = df["y_bin"]

    print(f"feature matrix {X.shape}", file=sys.stderr)

    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.metrics import r2_score, roc_auc_score
    from scipy.stats import spearmanr

    fams = sorted(set(families))
    oof_rank = np.full(len(df), np.nan)
    fold_metrics = []
    per_family_spearman = {}
    per_family_auc = {}

    for fam in fams:
        tr = families != fam
        te = families == fam
        if tr.sum() < 50 or te.sum() < 3:
            continue
        model = HistGradientBoostingRegressor(
            max_iter=300, learning_rate=0.06, max_leaf_nodes=31,
            min_samples_leaf=20, l2_regularization=1.0,
            random_state=a.seed)
        model.fit(X.iloc[tr], y_rank[tr])
        pred = model.predict(X.iloc[te])
        oof_rank[te] = pred
        yt = y_rank[te]
        yt_raw = y_raw[te]
        r2 = r2_score(yt, pred) if np.std(yt) > 0 else np.nan
        # spearman within family, per rank_sub group then pooled
        sub_sps = []
        sub_df = pd.DataFrame({"p": pred, "y": yt_raw, "g": groups[te],
                               "rs": rank_subs[te]})
        for gname, gg in sub_df.groupby("rs"):
            if len(gg) >= 10 and gg["y"].nunique() > 2 and \
                    gg["p"].nunique() > 2:
                sub_sps.append(spearmanr(gg["p"], gg["y"]).statistic)
        sp = float(np.nanmean(sub_sps)) if sub_sps else np.nan
        per_family_spearman[fam] = {
            "spearman": round(sp, 4) if np.isfinite(sp) else None,
            "n_subgroups": len(sub_sps), "r2_rank": round(r2, 4)
            if np.isfinite(r2) else None, "n": int(te.sum())}
        # AUC on binary flag within family
        b = y_bin[te]
        if b is not None and b.notna().sum() > 10 and \
                b[b.notna()].nunique() == 2:
            try:
                auc = roc_auc_score(b[b.notna()].astype(int),
                                    pred[b.notna().to_numpy()])
                per_family_auc[fam] = round(float(auc), 4)
            except Exception:
                pass
        fold_metrics.append({"family": fam, "n_test": int(te.sum()),
                             "r2": round(r2, 4) if np.isfinite(r2) else None,
                             "spearman": per_family_spearman[fam]["spearman"]})
        print(f"  fold {fam:24s} n={te.sum():5d} R2={r2:+.3f} "
              f"spear={sp:+.3f}", file=sys.stderr)

    mask = np.isfinite(oof_rank)
    pooled_r2 = r2_score(y_rank[mask], oof_rank[mask])
    pooled_spearman = spearmanr(oof_rank[mask], y_rank[mask]).statistic
    # screens-only pooled (exclude determinism-panel row-level family)
    smask = mask & (families != "determinism-panel")
    screens_r2 = r2_score(y_rank[smask], oof_rank[smask]) \
        if smask.sum() > 100 else np.nan

    # pooled model WITH family dummies (ceiling reference)
    Xf = pd.concat([X.reset_index(drop=True),
                    pd.get_dummies(pd.Series(families, name="family"))
                    .reset_index(drop=True)], axis=1)
    full = HistGradientBoostingRegressor(
        max_iter=300, learning_rate=0.06, max_leaf_nodes=31,
        min_samples_leaf=20, l2_regularization=1.0, random_state=a.seed)
    full.fit(Xf, y_rank)
    insample_r2 = r2_score(y_rank, full.predict(Xf))

    # permutation importance on a subsample (in-sample model; used only
    # to describe which feature groups the surrogate leans on)
    perm = {}
    try:
        from sklearn.inspection import permutation_importance
        rng = np.random.default_rng(a.seed)
        sub_idx = rng.choice(len(Xf), size=min(4000, len(Xf)),
                             replace=False)
        Xs = Xf.iloc[sub_idx]
        ys = y_rank[sub_idx]
        pi = permutation_importance(full, Xs, ys, n_repeats=2,
                                    random_state=a.seed, scoring="r2",
                                    n_jobs=-1)
        order = np.argsort(-pi.importances_mean)
        perm = {str(Xf.columns[i]): round(float(pi.importances_mean[i]), 4)
                for i in order[:25]}
    except Exception as e:  # noqa: BLE001
        print(f"  permutation importance skipped: {e}", file=sys.stderr)

    sps = [v["spearman"] for v in per_family_spearman.values()
           if v["spearman"] is not None]
    spearman_summary = {
        "median": round(float(np.median(sps)), 4) if sps else None,
        "mean": round(float(np.mean(sps)), 4) if sps else None,
        "n_families_scored": len(sps),
        "n_spearman_gt_0": int(sum(s > 0 for s in sps)),
        "n_spearman_gt_0.3": int(sum(s > 0.3 for s in sps)),
        "n_spearman_gt_0.5": int(sum(s > 0.5 for s in sps)),
    }

    out = {
        "schema_version": "surrogate-screen/v1",
        "card": "trading-surrogate-model",
        "ref": "OPS-2583",
        "generated": pd.Timestamp.now().isoformat(timespec="seconds"),
        "n_rows": int(len(df)),
        "n_features": int(X.shape[1]),
        "families": {f: int((families == f).sum()) for f in fams},
        "target": "y_rank = midrank pct of family headline metric within "
                  "(family,group); headline metrics per family in loader",
        "validation": "leave-one-family-out HistGradientBoostingRegressor",
        "results": {
            "pooled_oof_r2_rank": round(float(pooled_r2), 4),
            "pooled_oof_spearman_rank": round(float(pooled_spearman), 4),
            "screens_only_oof_r2_rank": round(float(screens_r2), 4)
            if np.isfinite(screens_r2) else None,
            "insample_r2_with_family": round(float(insample_r2), 4),
            "within_family_spearman_summary": spearman_summary,
            "top_permutation_features": perm,
            "gate_r2_0.3": bool(pooled_r2 >= 0.3),
            "per_family": per_family_spearman,
            "per_family_auc": per_family_auc,
            "folds": fold_metrics,
        },
        "feature_cols": list(X.columns),
    }
    Path(a.out_json).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out_json).write_text(json.dumps(out, indent=1, default=str))
    print(f"wrote {a.out_json}", file=sys.stderr)
    print(f"POOLED OOF R2={pooled_r2:.3f} spearman={pooled_spearman:.3f} "
          f"screens-only R2={screens_r2:.3f} gate(>=0.3)={pooled_r2>=0.3}",
          file=sys.stderr)


if __name__ == "__main__":
    main()
