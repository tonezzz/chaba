#!/usr/bin/env python3
"""Session/Intraday God eval1 — score the four pre-registered H0 candidate
setups on the set_intraday archive (card god-session-intraday-h0-eval1,
2026-12-15).

Pre-registration: strategy-registry.json -> strategies["session-intraday"]
(frozen BEFORE this script was run; commit 2b0c13a). Scored variants:
7 rules x 3 universe tiers on 1h + orb15/gap15-fade sensitivity on idx.

Data: experiments/gold-thb-usd-causality/data/set_intraday/*_{1h,15m}.csv
(ts epoch UTC, ICT=UTC+7 session labels; copied read-only from the tony-dell
exec checkout — gitignored runtime data).

Window definitions follow session_intraday_baseline.py exactly where they
overlap (am_close=close(12:00 bar), pm_open=open(14:00 bar) ~14:30 proxy,
day_close = last >=16:30 print else close(16:00 bar)).

Costs: 0.15%/side = ~30bp RT flat (registry convention), additive on the
trade return. No bid/ask in bars -> conservative flat-spread assumption;
gross stats and breakeven-RT are reported so sub-cost vs no-edge is
distinguishable. Day-level clustered stats: per-date cross-sectional mean
of net pnl -> t/hit over days (symbol-days on one date are cross-correlated);
clustered_edge.daily_collapsed_edge vs the same-window unconditional
baseline (nw_lag=4) as secondary. Split-half IS/OOS sign check on anything
claimed. Regime splits: calendar year + SET 50d-SMA trend regime.

Known data limits (verified 2026-12-15): closing-auction prints (ICT>=16:30)
exist on ~2/483 days in 1h and ~2/40 in 15m -> auc-mom is effectively
unscorable and is reported as such; "close drift" is tested as drift INTO
the close (close-trend). 15m depth ~40d, 5m ~20d -> sensitivity only.

Run:
  uv run --no-project --with pandas --with numpy \
    python experiments/trading-strategy-eval/session_intraday_eval1.py \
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
from clustered_edge import daily_collapsed_edge, day_baselines  # noqa: E402

REPO = ROOT.parent.parent
DEFAULT_DATA = REPO / "experiments" / "gold-thb-usd-causality" / "data" / "set_intraday"
DEFAULT_OUT = REPO / "docs" / "reports" / "trading-strategy-eval"

ICT = "Asia/Bangkok"
COST_SIDE = 0.0015
COST_RT = (1 - COST_SIDE) ** 2 - 1          # ~ -0.2997% per round trip
MIN_DAYS = 120
IDX_SYMBOLS = ["^SET.BK", "^SET50.BK", "^SET100.BK", "^MAI.BK", "TDEX.BK"]
NON_STOCK = {"TDEX.BK"}
SPLIT_FRAC = 0.5
NW_LAG = 4
ANN = np.sqrt(252)

ORB_SCAN_LABELS = [11, 12, 14, 15, 16]       # 13:00 lunch/pre-open bar excluded


# ------------------------------------------------------------------ load ---

def load_bars(path):
    df = pd.read_csv(path)
    df["ts"] = pd.to_datetime(df["ts"], unit="s", utc=True)
    df["ict"] = df["ts"].dt.tz_convert(ICT)
    df["date"] = df["ict"].dt.date
    df["hm"] = df["ict"].dt.hour * 60 + df["ict"].dt.minute
    df["hod"] = df["hm"] / 60.0
    return df.sort_values("ts").reset_index(drop=True)


def bar_labelled(g, hhmm):
    """Bar whose ICT label (hour:minute) equals hhmm 'HH:MM' -> minutes int."""
    m = g[np.isclose(g["hm"], hhmm)]
    return m.iloc[0] if len(m) else None


# ------------------------------------------------------- 1h per-day -------

def day_row_1h(g):
    """One symbol-day of features + gross variant P&L (1h bars)."""
    g = g.sort_values("ts")
    b = {h: bar_labelled(g, h * 60) for h in (10, 11, 12, 13, 14, 15, 16)}
    if b[10] is None or b[16] is None:
        return None
    auc = g[g["hm"] >= 16 * 60 + 24]          # >=16:24 catches 16:30 prints
    has_auc = len(auc) > 0
    auc_close = float(auc["close"].iloc[-1]) if has_auc else np.nan

    day_open = float(b[10]["open"])
    or_hi = float(b[10]["high"])
    or_lo = float(b[10]["low"])
    close10 = float(b[10]["close"])
    first1h = close10 / day_open - 1 if day_open else np.nan

    am_close = np.nan
    for h in (12, 11, 10):
        if b[h] is not None:
            am_close = float(b[h]["close"])
            break
    pm_open = float(b[14]["open"]) if b[14] is not None else np.nan
    pm_mid = float(b[14]["close"]) if b[14] is not None else np.nan
    close15 = float(b[15]["close"]) if b[15] is not None else np.nan
    open16 = float(b[16]["open"])
    close16 = float(b[16]["close"])
    last1h = close16 / open16 - 1 if open16 else np.nan

    day_close = auc_close if has_auc else close16
    lunch_gap = pm_open / am_close - 1 if np.isfinite(pm_open) and np.isfinite(am_close) and am_close else np.nan
    pm_ret = day_close / pm_open - 1 if np.isfinite(pm_open) and pm_open else np.nan
    rest_ret = day_close / close10 - 1 if close10 else np.nan
    close_win = day_close / open16 - 1 if open16 else np.nan
    pm_first = close15 / pm_open - 1 if np.isfinite(close15) and np.isfinite(pm_open) and pm_open else np.nan
    auc_ret = day_close / close16 - 1 if has_auc and close16 else np.nan

    day_vol = float(g["volume"].sum())

    row = {
        "date": g["date"].iloc[0], "n_bars": int(len(g)),
        "day_open": day_open, "or_hi": or_hi, "or_lo": or_lo,
        "close10": close10, "first1h": first1h,
        "am_close": am_close, "pm_open": pm_open, "close15": close15,
        "open16": open16, "close16": close16, "day_close": day_close,
        "has_auc": has_auc, "day_vol": day_vol,
        "lunch_gap": lunch_gap, "pm_ret": pm_ret, "rest_ret": rest_ret,
        "close_win": close_win, "pm_first": pm_first, "auc_ret": auc_ret,
        "last1h": last1h,
    }

    # ---- variant gross P&L (NaN = not eligible) ----
    # orb1h: first close beyond OR hi/lo among scan bars -> enter at that close
    orb_dir, orb_entry = 0.0, np.nan
    if np.isfinite(or_hi) and or_hi > or_lo:
        for h in ORB_SCAN_LABELS:
            bb = b[h]
            if bb is None:
                continue
            c = float(bb["close"])
            if c > or_hi:
                orb_dir, orb_entry = 1.0, c
                break
            if c < or_lo:
                orb_dir, orb_entry = -1.0, c
                break
    row["orb_dir"], row["orb_entry"] = orb_dir, orb_entry
    row["orb_pnl"] = (orb_dir * (day_close / orb_entry - 1)
                      if orb_dir != 0 and np.isfinite(orb_entry) and orb_entry else np.nan)

    def signed(sig, window_ret):
        if not (np.isfinite(sig) and sig != 0 and np.isfinite(window_ret)):
            return np.nan
        return np.sign(sig) * window_ret

    row["fh1_cont_pnl"] = signed(first1h, rest_ret)
    row["fh1_rev_pnl"] = -row["fh1_cont_pnl"] if np.isfinite(row["fh1_cont_pnl"]) else np.nan
    row["gap_fade_pnl"] = signed(-lunch_gap if np.isfinite(lunch_gap) else np.nan, pm_ret)
    row["gap_cont_pnl"] = signed(lunch_gap, pm_ret)
    # auc-mom: only defined when an auction print exists
    row["auc_mom_pnl"] = (signed(last1h, auc_ret)
                          if has_auc else np.nan)
    row["close_trend_pnl"] = signed(pm_first, close_win)
    return row


def build_panel_1h(data_dir):
    rows = []
    for f in sorted(Path(data_dir).glob("*_1h.csv")):
        sym = symbol_from_file(f.name)
        df = load_bars(f)
        for d, g in df.groupby("date", sort=True):
            r = day_row_1h(g)
            if r:
                r["symbol"] = sym
                rows.append(r)
    p = pd.DataFrame(rows)
    p["date"] = pd.to_datetime(p["date"])
    return p.sort_values(["symbol", "date"]).reset_index(drop=True)


def symbol_from_file(fn):
    """set_bk_1h.csv -> ^SET.BK ; delta_bk_1h.csv -> DELTA.BK"""
    stem = fn.rsplit("_", 2)[0]           # strip _1h.csv / _15m.csv
    stem = stem.replace("_bk", "")
    if stem in ("set", "set50", "set100", "mai", "tdex"):
        return "^" + stem.upper().replace("SET50", "SET50") + ".BK" \
            if stem != "tdex" else "TDEX.BK"
    # generic: X_bk -> X.BK  (file names are lowercased ticker)
    return stem.upper() + ".BK"


# ------------------------------------------------------------- stats -------

def ann_t(x):
    x = pd.Series(x).dropna()
    n = len(x)
    if n < 10:
        return {"n": int(n), "mean": None, "t": None, "hit": None}
    sd = x.std(ddof=1)
    t = x.mean() / (sd / np.sqrt(n)) if sd > 0 else np.nan
    return {"n": int(n), "mean": float(x.mean()), "t": float(t),
            "hit": float((x > 0).mean())}


def day_collapse(df, col):
    """Per-date cross-sectional mean -> stats over days (clustered unit)."""
    d = df[["date", col]].dropna()
    if d.empty:
        return {"n_days": 0}
    per_day = d.groupby("date")[col].mean().sort_index()
    a = ann_t(per_day)
    mid_pos = int(len(per_day) * SPLIT_FRAC)
    mid = per_day.index[min(mid_pos, len(per_day) - 1)]
    ins, oos = per_day[per_day.index <= mid], per_day[per_day.index > mid]
    return {"n_days": int(len(per_day)),
            "mean_bp": float(per_day.mean() * 1e4),
            "median_bp": float(per_day.median() * 1e4),
            "t_days": a["t"], "hit_days": a["hit"],
            "mean_is_bp": float(ins.mean() * 1e4) if len(ins) else None,
            "mean_oos_bp": float(oos.mean() * 1e4) if len(oos) else None,
            "same_sign": bool(np.sign(ins.mean()) == np.sign(oos.mean()))
            if len(ins) and len(oos) else None,
            "daily_net_bp": [round(float(v) * 1e4, 3) for v in per_day.values],
            "daily_dates": [str(d.date()) for d in per_day.index]}


def equity_stats(daily_bp_series):
    """daily_bp_series: pd.Series date->mean net pnl (decimal)."""
    if daily_bp_series.empty:
        return {}
    r = daily_bp_series.astype(float)
    eq = (1 + r).cumprod()
    sd = r.std(ddof=1)
    sharpe = float(r.mean() / sd * ANN) if sd and sd > 0 else None
    peak = eq.cummax()
    maxdd = float((eq / peak - 1).min())
    return {"total_ret_pct": float((eq.iloc[-1] - 1) * 100),
            "sharpe_ann": sharpe,
            "maxdd_pct": float(maxdd * 100),
            "n_days": int(len(r)),
            "avg_daily_bp": float(r.mean() * 1e4),
            "exposure_pct": float((r != 0).mean() * 100)}


def score_variant(panel, tier_mask, pnl_col, base_col, label):
    """Score one variant on one tier. pnl_col = gross pnl; base_col = the
    unconditional same-window return used for the clustered-edge baseline."""
    tr = panel[tier_mask].copy()
    elig = tr[pnl_col].notna()
    trades = tr[elig].copy()
    trades["net"] = trades[pnl_col] + COST_RT
    res = {"label": label, "pnl_col": pnl_col,
           "n_symbol_days": int(len(tr)),
           "n_trades": int(len(trades)),
           "traded_frac": float(len(trades) / len(tr)) if len(tr) else None,
           "n_dates": int(trades["date"].nunique()) if len(trades) else 0}
    if trades.empty:
        res["verdict_hint"] = "no trades"
        return res
    res["gross_bp"] = float(trades[pnl_col].mean() * 1e4)
    res["net_bp"] = float(trades["net"].mean() * 1e4)
    res["hit_net"] = float((trades["net"] > 0).mean())
    res["hit_gross"] = float((trades[pnl_col] > 0).mean())
    res["breakeven_rt_bp"] = float(trades[pnl_col].mean() * 1e4)  # RT cost that zeroes net
    # day-level clustered stats on NET and GROSS (gross separates
    # "no edge" from "real-but-sub-cost edge")
    trades["gross"] = trades[pnl_col]
    for tag, col in (("net", "net"), ("gross", "gross")):
        dc = day_collapse(trades, col)
        for k in ("n_days", "mean_bp", "median_bp", "t_days", "hit_days",
                  "mean_is_bp", "mean_oos_bp", "same_sign"):
            res[f"day_{tag}_{k}"] = dc.get(k)
        res[f"day_{tag}_daily_bp"] = dc.get("daily_net_bp")
        res[f"day_{tag}_dates"] = dc.get("daily_dates")
    # clustered edge vs unconditional same-window baseline (gross signed pnl)
    sig_pairs = [(d, v) for d, v in zip(trades["date"], trades[pnl_col])]
    bdf = tr[["date", base_col]].dropna() if base_col and base_col in tr.columns else pd.DataFrame()
    if not bdf.empty:
        base_map = day_baselines([(d, v) for d, v in zip(bdf["date"], bdf[base_col])])
        edge = daily_collapsed_edge(sig_pairs, base_map, nw_lag=NW_LAG)
        res["edge"] = {"edge_bp": float(edge["edge"] * 1e4) if np.isfinite(edge["edge"]) else None,
                       "t": edge["t"], "n_days": edge["n_days"],
                       "p": edge["p"] if edge["p"] < 0.2 else None}
    # portfolio equity: daily mean net over trades, 0 on flat days
    daily = trades.groupby("date")["net"].mean()
    all_dates = pd.DatetimeIndex(sorted(tr["date"].unique()))
    daily = daily.reindex(all_dates, fill_value=0.0)
    res["portfolio"] = equity_stats(daily)
    res["trades_per_day"] = float(len(trades) / trades["date"].nunique()) if trades["date"].nunique() else None
    return res


VARIANTS = [
    # (key, pnl_col, baseline window col, short label)
    ("orb1h",        "orb_pnl",        None,         "opening-range breakout (1h OR)"),
    ("fh1-cont",     "fh1_cont_pnl",   "rest_ret",   "first-hour momentum continuation"),
    ("fh1-rev",      "fh1_rev_pnl",    "rest_ret",   "first-hour momentum reversal"),
    ("gap-fade",     "gap_fade_pnl",   "pm_ret",     "lunch-gap fade"),
    ("gap-cont",     "gap_cont_pnl",   "pm_ret",     "lunch-gap continuation"),
    ("auc-mom",      "auc_mom_pnl",    "auc_ret",    "close-auction momentum (needs 16:30 print)"),
    ("close-trend",  "close_trend_pnl", "close_win",  "afternoon-trend drift into close"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(DEFAULT_DATA))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    args = ap.parse_args()

    print("building 1h panel...", flush=True)
    panel = build_panel_1h(args.data)
    print(f"panel: {len(panel)} symbol-days, {panel['symbol'].nunique()} symbols, "
          f"{panel['date'].min().date()} -> {panel['date'].max().date()}")

    # ---- tiers ----
    is_idx = panel["symbol"].isin(IDX_SYMBOLS)
    stocks = panel[~panel["symbol"].str.startswith("^") &
                  (~panel["symbol"].isin(NON_STOCK))].copy()
    # liquidity: median daily turnover (day_close proxy via day_vol>0 days)
    liq = stocks[stocks["day_vol"] > 0].copy()
    liq["turnover"] = liq["day_close"] * liq["day_vol"]
    med_to = liq.groupby("symbol")["turnover"].median()
    med_days = liq.groupby("symbol")["date"].nunique()
    med_to = med_to[med_days >= MIN_DAYS].sort_values(ascending=False)
    liq20 = set(med_to.head(20).index)
    print("liq20:", sorted(liq20))

    # `all` tier: stocks with >=MIN_DAYS symbol-days (baseline convention)
    sym_days = stocks.groupby("symbol")["date"].nunique()
    all_syms = set(sym_days[sym_days >= MIN_DAYS].index)
    all_mask = panel["symbol"].isin(all_syms)
    tiers = {
        "idx": is_idx,
        "liq": panel["symbol"].isin(liq20),
        "all": all_mask,
    }

    # SET trend regime for splits: ^SET.BK day_close vs 50d SMA
    set_close = (panel[panel["symbol"] == "^SET.BK"]
                 .set_index("date")["day_close"].sort_index())
    sma50 = set_close.rolling(50, min_periods=20).mean()
    regime = (set_close > sma50).map({True: "bull", False: "bear"})
    panel["set_regime"] = panel["date"].map(regime)

    out = {"meta": {
        "card": "god-session-intraday-h0-eval1",
        "date": "2026-12-15",
        "data": "set_intraday 1h primary; 15m idx sensitivity",
        "cost_rt": COST_RT, "cost_side": COST_SIDE,
        "panel": {"symbol_days": int(len(panel)),
                  "symbols": int(panel["symbol"].nunique()),
                  "first": str(panel["date"].min().date()),
                  "last": str(panel["date"].max().date())},
        "liq20": sorted(liq20),
        "notes": [
            "16:30 auction prints ~2/483d -> auc-mom effectively unscorable",
            "stock tiers survivorship-flagged (current SET100 constituents)",
            "flat 30bp RT; gross + breakeven reported",
        ]},
        "tiers": {}}

    for tname, mask in tiers.items():
        sub = panel[mask]
        tres = {}
        for key, pnl_col, base_col, label in VARIANTS:
            r = score_variant(panel, mask, pnl_col, base_col, label)
            # regime splits on net pnl
            tr = sub[sub[pnl_col].notna()].copy()
            if len(tr):
                tr["net"] = tr[pnl_col] + COST_RT
                # direction split for sign-based variants (gap sign known
                # from lunch_gap; orb from orb_dir; fh1 from first1h)
                if key in ("gap-fade", "gap-cont") and "lunch_gap" in tr:
                    for sgn, gname in ((1, "gap_up"), (-1, "gap_down")):
                        gg = tr[np.sign(tr["lunch_gap"]) == sgn]
                        if len(gg) >= 30:
                            r.setdefault("dir_split", {})[gname] = {
                                "n": int(len(gg)),
                                "gross_bp": float(gg[pnl_col].mean() * 1e4),
                                "net_bp": float(gg["net"].mean() * 1e4),
                                "hit_gross": float((gg[pnl_col] > 0).mean())}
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
                r["regimes"] = {"set_trend": reg, "year": yrs}
            tres[key] = r
            print(f"  {tname:4s} {key:12s} n={r.get('n_trades',0):6d} "
                  f"net={r.get('net_bp',0):+8.2f}bp "
                  f"t_gross={r.get('day_gross_t_days')}", flush=True)
        out["tiers"][tname] = tres

    # ---------------- 15m sensitivity (idx tier only) ----------------
    print("building 15m idx panel...", flush=True)
    sens = {}
    idx_files = [f for f in sorted(Path(args.data).glob("*_15m.csv"))
                 if symbol_from_file(f.name) in IDX_SYMBOLS]
    rows15 = []
    for f in idx_files:
        sym = symbol_from_file(f.name)
        df = load_bars(f)
        for d, g in df.groupby("date", sort=True):
            r = day_row_15m(g)
            if r:
                r["symbol"] = sym
                rows15.append(r)
    p15 = pd.DataFrame(rows15)
    if len(p15):
        p15["date"] = pd.to_datetime(p15["date"])
        for key, pnl_col, label in (("orb15", "orb15_pnl", "ORB first-30m (15m)"),
                                    ("gap15-fade", "gap15_pnl", "lunch-gap fade (15m)")):
            mask = p15["symbol"].isin(IDX_SYMBOLS)
            r = score_variant(p15, mask, pnl_col, None, label)
            r["provisional"] = "15m depth ~40d — sensitivity only"
            sens[key] = r
            print(f"  15m   {key:12s} n={r.get('n_trades',0):5d} "
                  f"net={r.get('net_bp',0):+8.2f}bp", flush=True)
    out["sensitivity_15m"] = {"idx": sens,
                              "depth_days": int(p15["date"].nunique()) if len(p15) else 0}

    out_path = Path(args.out) / "session-intraday-h0-eval1-2026-12-15.json"
    out_path.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print("wrote", out_path)


def day_row_15m(g):
    """15m symbol-day: orb15 (OR=first 30min) + gap15-fade."""
    g = g.sort_values("ts")
    hm = g["hm"].values
    # morning continuous bars: labels < 13:00 ; afternoon trading: >= 14:30
    morn = g[g["hm"] < 13 * 60]
    aft = g[g["hm"] >= 14 * 60 + 30]
    if len(morn) < 3 or len(aft) < 2:
        return None
    day_close = float(g["close"].iloc[-1])
    # OR = first two morning bars; require exact 10:00 + 10:15 labels
    orbars = morn[morn["hm"] <= 10 * 60 + 15]
    if len(orbars) < 2 or int(orbars["hm"].iloc[0]) != 600 \
            or int(orbars["hm"].iloc[1]) != 615:
        return None
    or_hi, or_lo = float(orbars["high"].max()), float(orbars["low"].min())
    # scan continuous-session bars after the OR window, time order
    scan = g[(g["hm"] >= 10 * 60 + 30) & ((g["hm"] < 13 * 60) | (g["hm"] >= 14 * 60 + 30))]
    orb_dir, orb_entry = 0.0, np.nan
    if or_hi > or_lo:
        for _, bb in scan.iterrows():
            c = float(bb["close"])
            if c > or_hi:
                orb_dir, orb_entry = 1.0, c
                break
            if c < or_lo:
                orb_dir, orb_entry = -1.0, c
                break
    orb_pnl = (orb_dir * (day_close / orb_entry - 1)
               if orb_dir != 0 and orb_entry else np.nan)
    # lunch gap: last morning bar close -> first afternoon bar open
    morn_close = float(morn["close"].iloc[-1])
    aft_open = float(aft["open"].iloc[0])
    gap = aft_open / morn_close - 1 if morn_close else np.nan
    gap_pnl = (-np.sign(gap) * (day_close / aft_open - 1)
               if np.isfinite(gap) and gap != 0 and aft_open else np.nan)
    return {"date": g["date"].iloc[0], "symbol": None,
            "orb15_pnl": orb_pnl, "gap15_pnl": gap_pnl,
            "day_close": day_close}


if __name__ == "__main__":
    main()
