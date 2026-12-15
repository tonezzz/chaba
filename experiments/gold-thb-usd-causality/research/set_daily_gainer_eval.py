#!/usr/bin/env python3
"""SET daily-gainer follow-through event study — card OPS-2601
(set-daily-gainer-follow-through-eval-do-bc89a5).

Origin (2026-12-15 top-gainer scan): today's gainers split into
(a) momentum continuation — GGC +3.5% (PETRO top-tercile sector, stock
mom6m +71%), BJCHI +2.2% (CONS rank-1, mom6m +264%); and (b) dead-cat /
speculative pops — PLE +25%, TRC +3.9%, RML +16.7% with mom6m
-30%..-55%. Question: do top-tercile-sector gainers with positive
stock mom6 continue while negative-mom6 gainers revert? Is there a
tradeable LS spread?

Panel: same loaders as research/set_sector_rotation.py —
set_pit_stocks/<T>.csv daily OHLCV (incl. delisted), set.csv SET index,
set_pit_sectors.csv CURRENT sector/industry snapshot (NOT PIT —
delisted names mostly UNKNOWN -> excluded, same caveat as the sector
rotation eval), set_constituents_pit.csv PIT SET50+SET100 membership.

Events (stock daily close-close return on the SET calendar):
  e3    : ret >= +3%
  e5    : ret >= +5%
  etop  : ret >= cross-sectional 90th pct of that day's eligible names
Conditioners (known at event day t, no lookahead):
  sector mom12 tercile : fine-sector (set_pit_sectors 'sector') EW
                          daily return over PIT members, trailing
                          252d compounded, terciled cross-sectionally
                          each day (needs >=6 sectors with data)
  stock mom6 sign      : P(t)/P(t-126)-1 > 0
  market regime        : SET index trailing-126d return > 0
Outcome: forward stock returns over 1/5/21 trading days
  F_h = P(t+h)/P(t)-1, valid only if the name is still 'live'
  (raw print within 45d) at t+h — delisting gate, same convention as
  the sector eval.
Baseline: same conditioner cell over ALL eligible stock-days
  (unconditional for that conditioner combo).
Cost: sf.COST = 0.15% per unit turnover. Single-leg net = gross - COST;
  LS spread (long continuation cell / short dead-cat cell) net =
  gross - 2*COST (full turn of each leg).

Usage (worktree with staged data/):
  .venv/bin/python research/set_daily_gainer_eval.py \
      --from 2007-01-01 --out docs/reports
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "live"))
sys.path.insert(0, str(ROOT / "research"))
import set_constituents as sc          # noqa: E402
import set_factor_paper as sf          # noqa: E402
import set_sector_rotation as ssr      # noqa: E402

COST = sf.COST
HORIZONS = (1, 5, 21)
MOM6_LB = 126        # ~6m trading days
MOM12_LB = 252       # ~12m trading days
MOM12_MIN_PERIODS = 180
TERC_MIN_SECTORS = 6
MIN_SECTOR_MEMBERS = 2
LIVE_DAYS = ssr.LIVE_DAYS


# ---------------------------------------------------------------- data --

def sector_daily_returns(P, L, uni, sectors, cal):
    """EW daily return per fine sector over PIT members.

    Sector membership uses the CURRENT snapshot (set_pit_sectors.csv)
    restricted to symbols that are PIT index members that day — same
    approximation as set_sector_rotation.py. Returns DataFrame
    (cal x sector) of daily EW returns; NaN when < MIN_SECTOR_MEMBERS.
    """
    ret = P.pct_change()
    ret_vals = ret.values
    colpos = {c: i for i, c in enumerate(P.columns)}
    days = []
    for i, d in enumerate(cal):
        mem = ssr.members_at(uni, d)
        by = {}
        for t in mem:
            s = sectors.get(t, {}).get("sector")
            if not s or s == "UNKNOWN" or t not in colpos:
                continue
            v = ret_vals[i, colpos[t]]
            if np.isfinite(v):
                by.setdefault(s, []).append(v)
        days.append({s: float(np.mean(v)) for s, v in by.items()
                     if len(v) >= MIN_SECTOR_MEMBERS})
    S = pd.DataFrame(days, index=cal).sort_index(axis=1)
    return S


def build_terciles(S, mom12_lb=MOM12_LB):
    """Per-day sector mom12 tercile label -> DataFrame (cal x sector)
    with values 'top'/'mid'/'bot'/NaN."""
    one_plus = (1 + S.fillna(0.0))
    mom12 = one_plus.rolling(mom12_lb,
                             min_periods=MOM12_MIN_PERIODS).apply(
        np.prod, raw=True) - 1
    # require the sector to actually have recent coverage
    cov = S.notna().rolling(mom12_lb,
                            min_periods=MOM12_MIN_PERIODS // 2).sum()
    mom12 = mom12.where(cov >= MOM12_MIN_PERIODS // 3)
    ter = pd.DataFrame(index=S.index, columns=S.columns,
                       dtype=object)
    for d in S.index:
        v = mom12.loc[d].dropna()
        if len(v) < TERC_MIN_SECTORS:
            continue
        order = v.sort_values(ascending=False)
        n = len(order)
        k = max(1, int(round(n / 3)))
        ter.loc[d, order.index[:k]] = "top"
        ter.loc[d, order.index[k:n - k]] = "mid"
        ter.loc[d, order.index[n - k:]] = "bot"
    return ter, mom12


# ------------------------------------------------------------- stats --

def cell_stats(vals, cost_per_leg=COST):
    """EW mean/median/hit for forward returns; net = mean - cost."""
    v = np.asarray(vals, dtype=float)
    v = v[np.isfinite(v)]
    if len(v) == 0:
        return {"n": 0}
    mean = float(v.mean())
    return {
        "n": int(len(v)),
        "mean_pct": round(mean * 100, 3),
        "median_pct": round(float(np.median(v)) * 100, 3),
        "hit_rate": round(float((v > 0).mean()), 3),
        "mean_net_pct": round((mean - cost_per_leg) * 100, 3),
    }


def summarize(mask3d_events, F, base_mask):
    """For one event-def: stats per (tercile, mom6sign, regime, h).

    mask3d_events: dict name -> boolean DataFrame (cal x stocks) event
    base_mask: boolean DataFrame eligible stock-days (no event req).
    Returns nested dict.
    """
    out = {}
    for ev_name, ev in mask3d_events.items():
        evd = {}
        for h in HORIZONS:
            Fh = F[h]
            for terc in ("top", "mid", "bot"):
                for sgn_name, sgn in (("mom6pos", True), ("mom6neg", False)):
                    for reg_name, reg in (("regime_up", True),
                                          ("regime_dn", False)):
                        cell = (ev & base_mask["cellmask"]
                                & (base_mask["terc"] == terc)
                                & (base_mask["mom6pos"] == sgn)
                                & (base_mask["regime_up"] == reg))
                        key = f"{terc}|{sgn_name}|{reg_name}"
                        evd.setdefault(key, {})[f"fwd{h}"] = cell_stats(
                            Fh.values[cell.values])
                        # baseline: same conditioners, ALL stock-days
                        bcell = (base_mask["cellmask"]
                                 & (base_mask["terc"] == terc)
                                 & (base_mask["mom6pos"] == sgn)
                                 & (base_mask["regime_up"] == reg))
                        evd[key][f"base{h}"] = cell_stats(
                            Fh.values[bcell.values])
        out[ev_name] = evd
    return out


# ------------------------------------------------------------- sim --

def path_profile(E, R_vals, h, max_events=40000, seed=1):
    """EW mean stock daily return at each offset 1..h after events.

    Arithmetic daily-path profile — NOT survivor-gated at t+h (uses
    every finite daily print), so it avoids the live-at-horizon
    selection bias of the fixed-horizon forward-return stats.
    """
    pos = np.argwhere(E.values)
    if len(pos) == 0:
        return {"n_events": 0}
    rng = np.random.default_rng(seed)
    sel = rng.choice(len(pos), min(max_events, len(pos)),
                     replace=False)
    acc = np.zeros(h)
    n = np.zeros(h)
    ncal = R_vals.shape[0]
    for k in sel:
        t, i = pos[k]
        for j in range(1, h + 1):
            if t + j < ncal:
                v = R_vals[t + j, i]
                if np.isfinite(v):
                    acc[j - 1] += v
                    n[j - 1] += 1
    mean = acc / np.maximum(n, 1)
    return {
        "n_events": int(len(pos)),
        "sampled": int(len(sel)),
        "offset_bp": [round(float(x) * 1e4, 2) for x in mean],
        "cum_spread_note": "see paired long/short profiles",
    }


def daily_ls_sim(E_long, E_short, R_live, regime_up, h, cost=COST,
                 regime_gate=True):
    """Event-driven daily LS sim for horizon h.

    A signal on close of day t earns stock daily returns t+1..t+h, so a
    position is open on day d iff its signal day is in [d-h, d-1].
    Each leg is EW over unique open names. Cost = COST x one-sided
    turnover summed over both legs. Regime gate: flat when SET mom6<=0.
    Returns dict of daily-series stats.
    """
    def open_mask(E):
        # Es[d] = E[d-1]; rolling(h) at d covers E[d-h..d-1]
        return (E.shift(1, fill_value=False)
                 .rolling(h, min_periods=1).sum() > 0)

    OL = open_mask(E_long)
    OS = open_mask(E_short)
    if regime_gate:
        # day-d return is earned close(d-1)->close(d); the gate must use
        # the regime known at d-1 -> shift by 1 (no lookahead)
        reg_prev = regime_up.shift(1).fillna(False)
        OL = OL & reg_prev.values[:, None]
        OS = OS & reg_prev.values[:, None]

    def leg_stats(O):
        n_open = O.sum(axis=1)
        prev = O.shift(1, fill_value=False)
        entries = (O & ~prev).sum(axis=1)
        exits = (prev & ~O).sum(axis=1)
        with np.errstate(invalid="ignore"):
            daily = R_live.where(O).mean(axis=1)
        denom = np.maximum(
            np.maximum(n_open.shift(1).fillna(0), n_open), 1)
        to = (entries + exits) / denom
        return daily, to, n_open

    rl, tol, nl = leg_stats(OL)
    rs, tos, ns = leg_stats(OS)
    gross = (rl - rs)
    net = gross - COST * (tol + tos)
    out = {}
    for tag, s in (("gross", gross), ("net", net)):
        s = s.dropna()
        if len(s) < 60:
            out[tag] = {"n_days": int(len(s))}
            continue
        eq = (1 + s.fillna(0)).cumprod()
        dd = (eq / eq.cummax() - 1).min()
        out[tag] = {
            "n_days": int(len(s)),
            "mean_bp_day": round(float(s.mean()) * 1e4, 2),
            "ann_pct": round(float(s.mean() * 252) * 100, 2),
            "sharpe": round(float(s.mean() / s.std() * np.sqrt(252)), 2)
            if s.std() else None,
            "hit_rate": round(float((s > 0).mean()), 3),
            "maxdd_pct": round(float(dd) * 100, 2),
        }
    out["avg_open_long"] = round(float(nl.mean()), 1)
    out["avg_open_short"] = round(float(ns.mean()), 1)
    return out


# ---------------------------------------------------------------- main --

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--stocks", default="set_pit_stocks")
    ap.add_argument("--sectors", default="set_pit_sectors.csv")
    ap.add_argument("--from", dest="start", default="2007-01-01")
    ap.add_argument("--out", default="/tmp/set-daily-gainer")
    ap.add_argument("--dump-masks", action="store_true")
    a = ap.parse_args()
    data = Path(a.data)

    sectors = {}
    sdf = pd.read_csv(data / a.sectors)
    for _, r in sdf.iterrows():
        sectors[r["symbol"]] = {"sector": r["sector"],
                                "industry": r["industry"],
                                "name": r.get("name", "")}

    uni = ssr.load_symbols(data, a.stocks)
    want = set(uni) | set(sectors)
    P, L, bench, cal = ssr.load_prices(data, a.stocks, want)
    cal = cal[cal >= pd.Timestamp(a.start)]
    P = P.reindex(cal)
    L = L.reindex(cal)

    # --- conditioners -------------------------------------------------
    S = sector_daily_returns(P, L, uni, sectors, cal)
    Ter, mom12 = build_terciles(S)

    # map each stock column to its sector's tercile per day
    col_sector = {c: sectors.get(c, {}).get("sector") for c in P.columns}
    Ter_stock = pd.DataFrame(index=cal, columns=P.columns,
                             dtype=object)
    for sec in Ter.columns:
        cols = [c for c, s in col_sector.items() if s == sec]
        if cols:
            blk = np.repeat(Ter[sec].values[:, None].astype(object),
                            len(cols), axis=1)
            Ter_stock[cols] = pd.DataFrame(
                blk, index=cal, columns=cols)

    mom6 = P / P.shift(MOM6_LB) - 1
    bench_c = bench.reindex(cal).ffill()
    mkt_mom6 = bench_c / bench_c.shift(MOM6_LB) - 1
    regime_up = (mkt_mom6 > 0)

    # --- eligibility ---------------------------------------------------
    live_both = L & L.shift(1)
    elig = live_both & mom6.notna() & Ter_stock.notna()
    # conditioners as aligned matrices
    terc_m = Ter_stock
    mom6pos_m = (mom6 > 0)
    reg_bool = pd.DataFrame(
        np.broadcast_to(regime_up.values[:, None], P.shape),
        index=cal, columns=P.columns)

    base_mask = {
        "cellmask": elig,
        "terc": terc_m,
        "mom6pos": mom6pos_m,
        "regime_up": reg_bool,
    }

    # --- events ---------------------------------------------------------
    R = P.pct_change()
    # top-decile threshold per day among eligible names
    q90 = R.where(elig).quantile(0.9, axis=1)
    events = {
        "ret_ge_3pct": R >= 0.03,
        "ret_ge_5pct": R >= 0.05,
        "top_decile_day": R.ge(q90, axis=0) & (R > 0),
    }
    events = {k: v & elig for k, v in events.items()}

    # --- forward returns -----------------------------------------------
    F = {}
    for h in HORIZONS:
        fwd = P.shift(-h) / P - 1
        # delisting gate: name must be live at t+h
        live_h = L.shift(-h).fillna(False)
        F[h] = fwd.where(live_h & fwd.notna())

    res = summarize(events, F, base_mask)

    # --- key-spread analysis -------------------------------------------
    # continuation = top-tercile sector AND mom6>0
    # deadcat     = (bot OR mid?) — spec: negative-mom6 gainers revert;
    # use neg-mom6 across all terciles and also within top-tercile.
    spreads = {}
    for ev_name in events:
        ev = events[ev_name]
        for h in HORIZONS:
            Fh = F[h]
            cont = (ev & elig & (terc_m == "top") & mom6pos_m
                    & reg_bool)
            dead_all = (ev & elig & ~mom6pos_m & reg_bool)
            dead_top = (ev & elig & (terc_m == "top") & ~mom6pos_m
                        & reg_bool)
            # regime-split continuation too
            for reg_name, regv in (("up", True), ("dn", False)):
                c = (ev & elig & (terc_m == "top") & mom6pos_m
                     & (reg_bool == regv))
                d = (ev & elig & ~mom6pos_m & (reg_bool == regv))
                lv = Fh.values[c.values]
                sv = Fh.values[d.values]
                lv = lv[np.isfinite(lv)]
                sv = sv[np.isfinite(sv)]
                have = len(lv) and len(sv)
                gross = (float(lv.mean()) - float(sv.mean())) \
                    if have else np.nan
                spreads.setdefault(ev_name, {}).setdefault(
                    f"fwd{h}", {})[f"cont_minus_deadcat_{reg_name}"] = {
                    "long_cell": "top-terc|mom6pos",
                    "short_cell": "any-terc|mom6neg",
                    "gross_pct": round(gross * 100, 3)
                    if have else None,
                    "n_long": int(len(lv)),
                    "n_short": int(len(sv)),
                    "net_pct_2xCOST": round(
                        (gross - 2 * COST) * 100, 3) if have else None,
                }
            spreads[ev_name][f"fwd{h}"]["cont_fwd_ret"] = cell_stats(
                Fh.values[cont.values])
            spreads[ev_name][f"fwd{h}"]["deadcat_fwd_ret"] = cell_stats(
                Fh.values[dead_all.values])
            spreads[ev_name][f"fwd{h}"]["deadcat_topterc_fwd_ret"] = \
                cell_stats(Fh.values[dead_top.values])

    # --- tradeable daily LS sim ----------------------------------------
    R_live = R.where(live_both)
    sims = {}
    for ev_name, ev in events.items():
        E_long = ev & elig & (terc_m == "top") & mom6pos_m
        E_short = ev & elig & ~mom6pos_m & mom6.notna()
        sims[ev_name] = {}
        for h in HORIZONS:
            sims[ev_name][f"h{h}"] = {
                "regime_gated": daily_ls_sim(
                    E_long, E_short, R_live, regime_up, h,
                    regime_gate=True),
                "ungated": daily_ls_sim(
                    E_long, E_short, R_live, regime_up, h,
                    regime_gate=False),
            }
        # daily-path profiles (up-regime conditioned, no survivor gate)
        regm = pd.DataFrame(
            np.broadcast_to(regime_up.values[:, None], P.shape),
            index=cal, columns=P.columns)
        sims[ev_name]["path_profile_upregime_h21"] = {
            "long": path_profile(E_long & regm, R_live.values, 21),
            "short": path_profile(E_short & regm, R_live.values, 21),
        }

    # --- event counts ---------------------------------------------------
    counts = {k: int((v).values.sum()) for k, v in events.items()}

    out = {
        "meta": {
            "generated": str(pd.Timestamp.now()),
            "window": [str(cal[0].date()), str(cal[-1].date())],
            "n_trading_days": int(len(cal)),
            "n_symbols": int(len(P.columns)),
            "n_sectors": int(Ter.shape[1]),
            "cost": COST,
            "cost_convention": "single-leg net = gross - 0.15%; "
                               "LS spread net = gross - 0.30% (2 legs)",
            "event_counts": counts,
            "caveats": [
                "sector map is CURRENT snapshot, not PIT "
                "(set_pit_sectors.csv); delisted/UNKNOWN excluded",
                "overlapping events: a multi-day runner generates "
                "correlated forward windows",
                "forward returns gated by 45d live mask at t+h",
            ],
        },
        "cells": res,
        "key_spreads": spreads,
        "daily_ls_sim": sims,
    }

    outdir = Path(a.out)
    outdir.mkdir(parents=True, exist_ok=True)
    if a.dump_masks:
        np.savez_compressed(
            outdir / "gainer_masks.npz",
            cal=cal.values.astype("datetime64[D]"),
            cols=np.array(P.columns),
            R_live=R_live.values,
            regime_up=regime_up.values,
            **{f"ev_{k}": v.values for k, v in events.items()},
            elig=elig.values, terc=terc_m.values.astype(object),
            mom6pos=mom6pos_m.values)
        print(f"dumped masks -> {outdir/'gainer_masks.npz'}")
    jpath = outdir / "set-daily-gainer-2026-12-15.json"
    jpath.write_text(json.dumps(out, indent=2, default=str))
    print(f"wrote {jpath}")
    # console digest
    for ev in counts:
        print(f"\n== {ev} (n={counts[ev]}) ==")
        for h in HORIZONS:
            sp = spreads[ev][f"fwd{h}"]
            print(f"  fwd{h}: cont={sp['cont_fwd_ret']} "
                  f"deadcat={sp['deadcat_fwd_ret']} "
                  f"deadcat_top={sp['deadcat_topterc_fwd_ret']}")
            for k in sp:
                if k.startswith("cont_minus"):
                    print(f"      {k}: {sp[k]}")


if __name__ == "__main__":
    main()
