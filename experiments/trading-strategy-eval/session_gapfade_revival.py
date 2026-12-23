#!/usr/bin/env python3
"""Session gap-fade revival eval — card god-session-gap-fade-revival
(2026-12-18). Follow-up to god-session-intraday-h0-eval1: the only real
gross effect on ~2y of 1h bars was the stock lunch-gap fade
(+13.5bp liq / +15.7bp all, day-t 7.5/9.9, IS/OOS stable), REJECTED at
the 30bp RT flat cost bar (breakeven ~14-16bp).

Pre-registration: strategy-registry.json -> strategies["session-intraday"]
.exact_rules.revival_2026_12_18 (frozen BEFORE scoring; commit on this
branch precedes the run). Scored variants: 4 rules x 3 tiers on 1h +
gapdn-long-15m on liq = 13 (trials 1106 -> 1119).

Frozen rules (see registry for verbatim spec):
  gapdn-long       lunch_gap<0 -> long pm_open -> day_close
  gapdn-deep       lunch_gap<=-1% -> long pm_open -> day_close
  gapdn-long-lim10 lunch_gap<0 -> resting limit pm_open*0.999, 14:00-bar
                   window only, fill iff low(14:00)<=limit, entry=limit
  gapdn-long-lim25 same at pm_open*0.9975
  gapdn-long-15m   liq tier, precise window: gap vs first 15m bar >=14:30,
                   long if gap<0 (provisional ~40-60d)

Costs: headline net at registry 30bp RT flat for ALL variants
(conservative — ignores maker rebate on passive entries). Every variant
is ALSO rescored on RT grid {5,10,15,20,25,30}bp; cost-grid rescores are
not new scored variants (registry counter_rule).

Limit-fill modeling on 1h bars: fill iff low(14:00 bar) <= limit, entry
at limit exactly (resting order crosses at limit; open=pm_open>limit so
no open-through ambiguity). Adverse-selection read: filled-days market-
entry gross vs all-gap-down-days market-entry gross.

Data/stats identical to eval1: set_intraday archive (gitignored; copy
from tony-dell exec checkout), day-level collapse, IS/OOS split,
clustered_edge vs unconditional pm_ret baseline (nw_lag=4), regime/year
splits, portfolio Sharpe/maxDD.

Run:
  python experiments/trading-strategy-eval/session_gapfade_revival.py \
    --data experiments/gold-thb-usd-causality/data/set_intraday \
    --out docs/reports/trading-strategy-eval
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import session_intraday_eval1 as e1  # noqa: E402
from clustered_edge import day_baselines, daily_collapsed_edge  # noqa: E402

REPO = ROOT.parent.parent
DEFAULT_DATA = REPO / "experiments" / "gold-thb-usd-causality" / "data" / "set_intraday"
DEFAULT_OUT = REPO / "docs" / "reports" / "trading-strategy-eval"

ICT = e1.ICT
IDX_SYMBOLS = e1.IDX_SYMBOLS
NON_STOCK = e1.NON_STOCK
MIN_DAYS = e1.MIN_DAYS
NW_LAG = e1.NW_LAG
ANN = e1.ANN
COST_GRID_BP = [5, 10, 15, 20, 25, 30]
DEEP_GAP = -0.01
LIM_LEVELS = {"gapdn-long-lim10": 0.001, "gapdn-long-lim25": 0.0025}


# ------------------------------------------------------- 1h per-day -------

def day_row_revival(g):
    """Slim symbol-day row for the revival slate: gap fields + 14:00-bar
    low for limit-fill modeling + day_close (auc-aware, same as eval1)."""
    g = g.sort_values("ts")
    b = {h: e1.bar_labelled(g, h * 60) for h in (10, 11, 12, 13, 14, 15, 16)}
    if b[10] is None or b[16] is None:
        return None
    auc = g[g["hm"] >= 16 * 60 + 24]
    has_auc = len(auc) > 0
    auc_close = float(auc["close"].iloc[-1]) if has_auc else np.nan

    am_close = np.nan
    for h in (12, 11, 10):
        if b[h] is not None:
            am_close = float(b[h]["close"])
            break
    pm_open = float(b[14]["open"]) if b[14] is not None else np.nan
    low14 = float(b[14]["low"]) if b[14] is not None else np.nan
    close16 = float(b[16]["close"])
    day_close = auc_close if has_auc else close16
    lunch_gap = (pm_open / am_close - 1
                 if np.isfinite(pm_open) and np.isfinite(am_close) and am_close
                 else np.nan)
    pm_ret = (day_close / pm_open - 1
              if np.isfinite(pm_open) and pm_open else np.nan)

    row = {"date": g["date"].iloc[0], "day_vol": float(g["volume"].sum()),
           "pm_open": pm_open, "low14": low14, "day_close": day_close,
           "lunch_gap": lunch_gap, "pm_ret": pm_ret}

    gapdn = np.isfinite(lunch_gap) and lunch_gap < 0
    mkt_pnl = (day_close / pm_open - 1
               if np.isfinite(pm_open) and pm_open else np.nan)
    row["gapdn_long_pnl"] = mkt_pnl if gapdn else np.nan
    row["gapdn_deep_pnl"] = (mkt_pnl
                             if np.isfinite(lunch_gap) and lunch_gap <= DEEP_GAP
                             else np.nan)
    for key, lvl in LIM_LEVELS.items():
        if not gapdn or not np.isfinite(low14) or low14 <= 0:
            row[key + "_pnl"] = np.nan
            continue
        limit = pm_open * (1 - lvl)
        filled = low14 <= limit
        row[key + "_pnl"] = ((day_close / limit - 1) if filled else np.nan)
        row[key + "_limit"] = limit if filled else np.nan
        row[key + "_filled"] = bool(filled)
    return row


def build_panel(data_dir):
    rows = []
    for f in sorted(Path(data_dir).glob("*_1h.csv")):
        sym = e1.symbol_from_file(f.name)
        df = e1.load_bars(f)
        for d, g in df.groupby("date", sort=True):
            r = day_row_revival(g)
            if r:
                r["symbol"] = sym
                rows.append(r)
    p = pd.DataFrame(rows)
    p["date"] = pd.to_datetime(p["date"])
    return p.sort_values(["symbol", "date"]).reset_index(drop=True)


# ------------------------------------------------------------- 15m ---------

def day_row_15m_dn(g):
    """15m symbol-day for gapdn-long-15m: precise afternoon open."""
    g = g.sort_values("ts")
    morn = g[g["hm"] < 13 * 60]
    aft = g[g["hm"] >= 14 * 60 + 30]
    if len(morn) < 3 or len(aft) < 1:
        return None
    morn_close = float(morn["close"].iloc[-1])
    aft_open = float(aft["open"].iloc[0])
    day_close = float(g["close"].iloc[-1])
    if not (morn_close and aft_open):
        return None
    gap = aft_open / morn_close - 1
    pnl = (day_close / aft_open - 1
           if np.isfinite(gap) and gap < 0 else np.nan)
    return {"date": g["date"].iloc[0], "gapdn15_pnl": pnl,
            "gap15": gap, "day_close": day_close, "pm_ret": np.nan}


def build_panel_15m(data_dir, wanted):
    rows = []
    for f in sorted(Path(data_dir).glob("*_15m.csv")):
        sym = e1.symbol_from_file(f.name)
        if sym not in wanted:
            continue
        df = e1.load_bars(f)
        for d, g in df.groupby("date", sort=True):
            r = day_row_15m_dn(g)
            if r:
                r["symbol"] = sym
                rows.append(r)
    p = pd.DataFrame(rows)
    if len(p):
        p["date"] = pd.to_datetime(p["date"])
    return p.sort_values(["symbol", "date"]).reset_index(drop=True)


# ------------------------------------------------------------- scoring -----

VARIANTS = [
    ("gapdn-long",      "gapdn_long_pnl",  "pm_ret", "gap-down-long (lunch_gap<0, long pm_open->day_close)"),
    ("gapdn-deep",      "gapdn_deep_pnl",  "pm_ret", "deep gap-down-long (lunch_gap<=-1%)"),
    ("gapdn-long-lim10","gapdn-long-lim10_pnl", "pm_ret", "gap-down-long limit entry -10bp (14:00-bar window)"),
    ("gapdn-long-lim25","gapdn-long-lim25_pnl", "pm_ret", "gap-down-long limit entry -25bp (14:00-bar window)"),
]

COST_GRID = COST_GRID_BP


def cost_rt_from_bp(bp):
    side = bp / 2 * 1e-4
    return (1 - side) ** 2 - 1


def fill_stats(panel, mask, key):
    """Adverse-selection / fill diagnostics for a limit variant."""
    tr = panel[mask]
    elig = tr[(tr["lunch_gap"] < 0) & tr["pm_open"].notna()
              & tr["day_close"].notna() & tr["low14"].notna()]
    if elig.empty:
        return {}
    filled_col = key + "_filled"
    filled = elig[elig[filled_col].fillna(False)]
    mkt_all = (elig["day_close"] / elig["pm_open"] - 1)
    mkt_filled = ((filled["day_close"] / filled["pm_open"] - 1)
                  if len(filled) else pd.Series(dtype=float))
    lim_pnl = filled[key + "_pnl"] if len(filled) else pd.Series(dtype=float)
    return {
        "n_eligible": int(len(elig)),
        "n_filled": int(len(filled)),
        "fill_rate": float(len(filled) / len(elig)) if len(elig) else None,
        "gross_bp_all_gapdn_mkt": float(mkt_all.mean() * 1e4),
        "gross_bp_filleddays_mkt": (float(mkt_filled.mean() * 1e4)
                                    if len(mkt_filled) else None),
        "gross_bp_filled_lim": (float(lim_pnl.mean() * 1e4)
                                if len(lim_pnl) else None),
        "entry_improvement_bp": (float(((filled["pm_open"] / filled[key + "_limit"]) - 1).mean() * 1e4)
                                 if len(filled) else None),
    }


def score_with_cost(panel, mask, pnl_col, base_col, label, cost_rt):
    saved = e1.COST_RT
    e1.COST_RT = cost_rt
    try:
        return e1.score_variant(panel, mask, pnl_col, base_col, label)
    finally:
        e1.COST_RT = saved


def regime_splits(panel, mask, pnl_col):
    sub = panel[mask]
    tr = sub[sub[pnl_col].notna()].copy()
    if tr.empty:
        return {}
    tr["net"] = tr[pnl_col] + e1.COST_RT
    reg = {}
    for rg, g in tr.groupby("set_regime"):
        if len(g) >= 10:
            reg[rg] = {"n": int(len(g)),
                       "net_bp": float(g["net"].mean() * 1e4),
                       "hit": float((g["net"] > 0).mean())}
    yrs = {}
    for y, g in tr.groupby(tr["date"].dt.year.astype(str)):
        yrs[y] = {"n": int(len(g)),
                  "net_bp": float(g["net"].mean() * 1e4),
                  "hit": float((g["net"] > 0).mean())}
    # gap-size tercile read on gapdn-long (diagnostic, not a variant)
    return {"set_trend": reg, "year": yrs}


def slim_cost_row(r):
    return {"rt_bp": None,  # filled by caller
            "net_bp": r.get("net_bp"),
            "day_net_mean_bp": r.get("day_net_mean_bp"),
            "day_net_t_days": r.get("day_net_t_days"),
            "hit_net": r.get("hit_net"),
            "portfolio_sharpe": (r.get("portfolio") or {}).get("sharpe_ann"),
            "portfolio_maxdd_pct": (r.get("portfolio") or {}).get("maxdd_pct")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(DEFAULT_DATA))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--panel-cache", default="",
                    help="pickle path to cache the built 1h panel")
    args = ap.parse_args()

    cache = Path(args.panel_cache) if args.panel_cache else None
    if cache and cache.exists():
        print(f"loading cached panel {cache}", flush=True)
        panel = pd.read_pickle(cache)
    else:
        print("building 1h revival panel...", flush=True)
        panel = build_panel(args.data)
        if cache:
            cache.parent.mkdir(parents=True, exist_ok=True)
            panel.to_pickle(cache)
    print(f"panel: {len(panel)} symbol-days, {panel['symbol'].nunique()} symbols, "
          f"{panel['date'].min().date()} -> {panel['date'].max().date()}", flush=True)

    is_idx = panel["symbol"].isin(IDX_SYMBOLS)
    stocks = panel[~panel["symbol"].str.startswith("^")
                  & (~panel["symbol"].isin(NON_STOCK))].copy()
    liq = stocks[stocks["day_vol"] > 0].copy()
    liq["turnover"] = liq["day_close"] * liq["day_vol"]
    med_to = liq.groupby("symbol")["turnover"].median()
    med_days = liq.groupby("symbol")["date"].nunique()
    med_to = med_to[med_days >= MIN_DAYS].sort_values(ascending=False)
    liq20 = set(med_to.head(20).index)
    print("liq20:", sorted(liq20), flush=True)

    sym_days = stocks.groupby("symbol")["date"].nunique()
    all_syms = set(sym_days[sym_days >= MIN_DAYS].index)
    tiers = {"idx": is_idx,
             "liq": panel["symbol"].isin(liq20),
             "all": panel["symbol"].isin(all_syms)}

    set_close = (panel[panel["symbol"] == "^SET.BK"]
                 .set_index("date")["day_close"].sort_index())
    sma50 = set_close.rolling(50, min_periods=20).mean()
    panel["set_regime"] = panel["date"].map((set_close > sma50).map({True: "bull", False: "bear"}))

    out = {"meta": {
        "card": "god-session-gap-fade-revival",
        "date": "2026-12-18",
        "parent": "god-session-intraday-h0-eval1",
        "data": "set_intraday 1h primary + 15m liq sensitivity",
        "cost_rt_headline": e1.COST_RT,
        "cost_grid_bp": COST_GRID,
        "panel": {"symbol_days": int(len(panel)),
                  "symbols": int(panel["symbol"].nunique()),
                  "first": str(panel["date"].min().date()),
                  "last": str(panel["date"].max().date())},
        "liq20": sorted(liq20),
        "notes": [
            "pre-registered in strategy-registry.json revival_2026_12_18 BEFORE scoring (trials 1106->1119)",
            "headline net at 30bp RT flat for all variants; cost grid {5..30}bp is a rescore, not new variants",
            "limit variants: fill iff low(14:00 bar)<=limit, entry=limit; unfilled=no trade",
            "stock tiers survivorship-flagged (current SET100 constituents)",
        ]},
        "tiers": {}}

    for tname, mask in tiers.items():
        tres = {}
        for key, pnl_col, base_col, label in VARIANTS:
            r = score_with_cost(panel, mask, pnl_col, base_col, label, e1.COST_RT)
            r["regimes"] = regime_splits(panel, mask, pnl_col)
            if key.startswith("gapdn-long-lim"):
                r["fill"] = fill_stats(panel, mask, key)
            # cost grid rescore (same variant, not new trials)
            grid = []
            for bp in COST_GRID:
                gr = score_with_cost(panel, mask, pnl_col, base_col, label,
                                     cost_rt_from_bp(bp))
                row = slim_cost_row(gr)
                row["rt_bp"] = bp
                grid.append(row)
            r["cost_grid"] = grid
            tres[key] = r
            print(f"  {tname:4s} {key:18s} n={r.get('n_trades',0):6d} "
                  f"gross={r.get('gross_bp',0):+8.2f}bp "
                  f"net={r.get('net_bp',0):+8.2f}bp "
                  f"t_gross={r.get('day_gross_t_days')}", flush=True)
        out["tiers"][tname] = tres

    # ---------------- 15m sensitivity: gapdn-long on liq ----------------
    print("building 15m liq panel...", flush=True)
    p15 = build_panel_15m(args.data, liq20 | set(IDX_SYMBOLS))
    sens = {}
    if len(p15):
        p15["date"] = pd.to_datetime(p15["date"])
        liq_mask = p15["symbol"].isin(liq20)
        r = score_with_cost(p15, liq_mask, "gapdn15_pnl", None,
                            "gap-down-long (15m precise window, liq)", e1.COST_RT)
        r["provisional"] = "15m depth ~40-60d - sensitivity only"
        # idx reference on same window
        ridx = score_with_cost(p15, p15["symbol"].isin(IDX_SYMBOLS),
                               "gapdn15_pnl", None,
                               "gap-down-long (15m precise window, idx)", e1.COST_RT)
        ridx["provisional"] = "15m depth ~40-60d - sensitivity only"
        sens = {"gapdn-long-15m": {"liq": r, "idx": ridx},
                "depth_days": int(p15["date"].nunique()),
                "symbols": int(p15["symbol"].nunique())}
        print(f"  15m   gapdn-long-15m liq n={r.get('n_trades',0)} "
              f"gross={r.get('gross_bp')}bp net={r.get('net_bp')}bp", flush=True)
    out["sensitivity_15m"] = sens

    out_path = Path(args.out) / "session-gapfade-revival-2026-12-18.json"
    out_path.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print("wrote", out_path)


if __name__ == "__main__":
    main()
