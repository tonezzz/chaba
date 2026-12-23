#!/usr/bin/env python3
"""SET foreign-flow signal study — monthly granularity (card
lab-set-foreign-flow-signal).

DATA AUDIT (verified 2026-12-18, timeboxed):
  * gold-lab data/set-foreign-trade.csv = MONTHLY foreign buy/sell on SET,
    Million Baht, 1995-01..2026-11 (383 obs, gap-free). Columns:
    set_buy_mbath, set_sell_mbath (+ mai_* only recent).
  * SET public API daily investor-type flow EXISTS but only for the
    trailing ~5 trading days:
      GET https://www.set.or.th/api/set/market/SET/investor-type-chart
        (no period -> last ~5d DAILY net buy/sell per type in THB;
         ?period=1Y -> 13 MONTHLY net points; ?period=5D -> same daily;
         all other periods 400). set.or.th 403s non-browser agents —
        fetch requires playwright+chrome (tony-dell pattern).
    No date-range params work; NVDR endpoints are latest-day only;
    wayback holds ~6 scattered 5D snapshots (2022-2023) — no historical
    daily reconstruction possible. VERDICT: monthly is the deepest free
    granularity; daily accrues only forward (collector documented in
    report).

DESIGN (pre-registered — see idea-register.yml id=set-foreign-flow):
  Flow features per calendar month t (flow through month t):
    net_mbath  = set_buy - set_sell
    net_int    = net / (buy + sell)          # scale-free intensity
    fz12/fz24  = z-score of net_int vs trailing 12/24 months
                 (min_periods = half window; trailing INCLUDES t)
    mom3       = sum of net_int over t-2..t  # flow momentum
  Signal months -> forward basket excess returns. Enter at close of
  last trading day of signal month t => window months (t+1 .. t+h],
  h in {1,3} months. excess = basket_mret - SET_mret (log-return diff,
  summed). Publication-lag robustness: lag1 variant enters at close of
  t+1 => window (t+2 .. t+1+h] — monthly setmktstat publishes weeks
  after month-end so lag1 is the conservative primary read.

  Episodes: contiguous runs of signal months are ONE observation —
  per episode only the FIRST signal month's forward window is scored
  (non-overlapping; kills the serial-correlation inflation flagged in
  KNOWN_PITFALLS). All-months variant reported for reference only.

  Placebo (card-mandated, NOT iid days):
    P1 shifted-flow — circularly shift the net_int series by k months,
       k ~ U{12..36}, recompute z/signal/episodes identically, B=500.
       Preserves flow autocorrelation + marginal distribution.
    P2 random-month — same era, random first-of-episode months.
  p_beat = P(placebo episode-mean >= real episode-mean), one-sided.

  Costs: tradeable leg = LONG/FLAT monthly strategy, position changes
  charged buy 30bps / sell 40bps (~0.70% RT per round trip, same stack
  as backtest.py). Benchmark = SET50 buy-and-hold. Hypothetical
  short/flat leg reported informationally (TH shorting constrained).

Hypotheses (falsifiable):
  H1a  fz24 > +1.5  -> forward excess > 0 (smart money leads)
  H1b  fz24 < -1.5  -> forward excess < 0 (informed exit precedes drift)
  H1c  flow as REGIME filter: momentum-gated strategy Sharpe > ungated
       (interaction, not standalone timing)

Run: .venv/bin/python research/flow_study.py [--boot 500] [--seed 7]
Outputs (data/, gitignored):
  flow_features.csv      per-month flow features + z-scores
  flow_signals.csv       per basket x rule x horizon cells
  flow_placebo.csv       placebo draws
  flow_study.json        verdict + metrics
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
sys.path.insert(0, EXP)
import event_study as es          # noqa: E402

OUT = os.path.join(EXP, "data")
FLOW_CSV = os.path.join(OUT, "set-foreign-trade.csv")
BUY_BPS, SELL_BPS = 30.0, 40.0    # ~0.70% RT, backtest.py stack
TRADING_DAYS = 252

INDEX_TICKERS = ["SET", "SET50", "SET100", "SETHD"]
Z_WINDOWS = (12, 24)
Z_THR = 1.5
HORIZONS = (1, 3)                 # months
LAGS = (0, 1)                     # 0 = enter end of signal month,
                                  # 1 = publication-lag robust


def month_key(idx):
    return idx.strftime("%Y-%m")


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


SPLIT_RET_CAP = 0.4   # |daily log ret| above this = unadjusted split/
                      # consolidation artifact in siamchart closes
                      # (verified 2026-12-18: 40 member-days in ~30y,
                      # e.g. DELTA -2.33 on 2023-04-28 split, RAM -3.03
                      # 2019 consolidation). Masked to NaN per member.


def _member_logrets(t, cal):
    s = es.load_px_th(t, cal)
    if s is None or len(s.dropna()) <= 100:
        return None
    r = np.log(s / s.shift(1))
    r = r.where(r.abs() <= SPLIT_RET_CAP)
    r.name = t
    return r


def build_monthly_panels():
    """Daily basket log-return panels -> monthly sums.

    Member-level returns with |r| > SPLIT_RET_CAP are masked (split
    artifacts); basket day = EW mean when >= ceil(n_members/2) members
    finite (event_study convention); month = sum of daily basket log
    rets requiring >=10 valid days. Index series included via `extra`.

    Returns dict name -> pd.Series indexed by month-start Timestamp.
    """
    bench = es.load_bench_th()         # SET index calendar
    cal = bench["date"]
    baskets = dict(es.SMAP["th"])
    # same synthetic baskets as backtest.py EXTRA_BASKETS (kept local to
    # avoid the scipy-dependent event_calendar import chain)
    baskets.update({
        "SET": ["SET"], "SET50": ["SET50"], "SET100": ["SET100"],
        "SETHD": ["SETHD"],
        "petrochem_utilities": ["IRPC", "IVL", "PTT", "PTTEP", "PTTGC",
                                "TOP", "BCP"],
    })
    panels = {}
    for name, tickers in baskets.items():
        rets = {}
        for t in tickers:
            r = _member_logrets(t, cal)
            if r is not None:
                rets[t] = r
        if not rets:
            continue
        P = pd.DataFrame(rets)
        min_mem = max(1, int(math.ceil(len(rets) / 2)))
        n_ok = P.notna().sum(axis=1)
        panels[name] = P.mean(axis=1, skipna=True).where(
            n_ok >= min_mem)

    months = pd.PeriodIndex(bench["date"], freq="M")
    out = {}
    for name, ser in panels.items():
        df = pd.DataFrame({"m": months, "r": ser.values})
        g = df.groupby("m")["r"]
        cnt = g.count()
        s = g.sum(min_count=10)          # >=10 valid trading days
        s[cnt < 10] = np.nan
        # month-start Timestamps to join with flow index
        s.index = s.index.to_timestamp()
        s.name = name
        out[name] = s
    return out


def episodes(mask):
    """Contiguous True-runs -> first index of each run."""
    idx = np.flatnonzero(mask)
    if len(idx) == 0:
        return []
    starts = [idx[0]]
    for a, b in zip(idx[:-1], idx[1:]):
        if b != a + 1:
            starts.append(b)
    return starts


class ExcessBook:
    """Vectorized forward-window excess returns on the flow-month grid.

    E[basket, month_pos] = basket_mret - SET_mret (monthly log diff),
    aligned to flow_f.index positions. Window for signal at pos i:
    lag=0 -> months i+1..i+h ; lag=1 -> i+2..i+1+h. A window scores
    only when every month in it is finite.
    """

    def __init__(self, baskets_m, set_m, months_idx):
        self.months = months_idx
        self.n = len(months_idx)
        self.names = sorted(baskets_m)
        self.cs = {}    # basket -> (cumsum, cumcount) arrays len n+1
        for b in self.names:
            exc = (baskets_m[b] - set_m).reindex(months_idx)
            x = exc.values.astype(float)
            valid = np.isfinite(x)
            xs = np.where(valid, x, 0.0)
            self.cs[b] = (np.concatenate([[0.0], np.cumsum(xs)]),
                          np.concatenate([[0], np.cumsum(valid.astype(int))]))

    def window_sum(self, b, positions, h, lag):
        """positions = signal-month indices -> array of window sums
        (NaN where window incomplete/out of range)."""
        cs, cc = self.cs[b]
        a = positions + 1 + lag
        bb = positions + h + lag
        ok = (a >= 0) & (bb < self.n)
        out = np.full(len(positions), np.nan)
        if not ok.any():
            return out
        a, bb = a[ok], bb[ok]
        width = bb - a + 1
        cnt = cc[bb + 1] - cc[a]
        good = cnt == width
        vals = cs[bb[good] + 1] - cs[a[good]]
        tmp = np.full(int(ok.sum()), np.nan)
        tmp[np.flatnonzero(good)] = vals
        out[np.flatnonzero(ok)] = tmp
        return out

    def episode_means(self, b, starts, h, lag):
        v = self.window_sum(b, np.asarray(starts, dtype=int), h, lag)
        v = v[np.isfinite(v)]
        return float(np.mean(v)) if len(v) else np.nan, len(v)


def score_signal(flow_f, zcol, thr, direction, book, h, lag,
                 months_idx):
    """Signal months -> episode-first forward excess returns per basket."""
    z = flow_f[zcol]
    if direction == "pos":
        mask = (z > thr).fillna(False).values
    else:
        mask = (z < -thr).fillna(False).values
    assert len(mask) == len(months_idx)
    sig_idx = np.flatnonzero(mask)
    starts = episodes(mask)
    res = {}
    for b in book.names:
        ep_vals = book.window_sum(b, np.asarray(starts, dtype=int), h, lag)
        all_vals = book.window_sum(b, sig_idx, h, lag)
        ep_vals = ep_vals[np.isfinite(ep_vals)]
        all_vals = all_vals[np.isfinite(all_vals)]
        res[b] = {"episodes": ep_vals.tolist(), "all_months":
                  all_vals.tolist(), "n_signal": int(mask.sum()),
                  "n_episodes": int(len(ep_vals))}
    return res, starts


def shifted_flow(flow_f, shift, seed):
    """Circular-shift net_int (and derived features) by `shift` months."""
    rng = np.random.default_rng(seed)
    k = int(rng.integers(12, 37))
    f = flow_f.copy()
    ni = f["net_int"].values
    f["net_int"] = np.roll(ni, k)
    # recompute derived features on shifted series
    f["mom3"] = f["net_int"].rolling(3, min_periods=3).sum()
    for w in Z_WINDOWS:
        mu = f["net_int"].rolling(w, min_periods=max(6, w // 2)).mean()
        sd = f["net_int"].rolling(w, min_periods=max(6, w // 2)).std(ddof=1)
        f[f"fz{w}"] = (f["net_int"] - mu) / sd
    return f


def random_month_placebo(book, n_ep, h, lag, months_idx, rng):
    """Random signal months within the flow era -> mean excess per
    basket (reference placebo; the shifted-flow placebo is primary)."""
    pool = np.arange(len(months_idx))
    picks = rng.choice(pool, size=min(n_ep, len(pool)), replace=False)
    out = {}
    for b in book.names:
        v = book.window_sum(b, picks, h, lag)
        v = v[np.isfinite(v)]
        out[b] = float(np.mean(v)) if len(v) else np.nan
    return out


def strategy_stats(flow_f, basket_m, set50_m, zthr=1.0):
    """LONG/FLAT monthly strategy on fz24 > zthr (enter month-end t,
    earn t+1..). position_t applies to month t+1's return.

    Returns dict with total/ann/sharpe/maxdd + turnover + net-of-cost
    variant. Monthly simple returns; cost charged on 0<->1 flips.
    """
    z = flow_f["fz24"]
    pos = (z > zthr).astype(float)
    # keep the full contiguous flow-month index: shift(-1) must mean
    # next CALENDAR month, so do not drop NaN basket months here
    common = pos.index.intersection(basket_m.index)
    pos = pos.reindex(common)
    bm = basket_m.reindex(common)
    if len(common) < 24:
        return {"n_months": int(len(common))}
    # pos at end of month t -> earn basket return of month t+1
    # (basket_m is log returns -> simple approx via expm1 for equity)
    r_log = bm.shift(-1) * pos          # month t+1 log-ret when pos=1
    r_log = r_log.iloc[:-1]             # drop last (no forward month)
    pos_al = pos.iloc[:-1]
    # costs on position flips, charged to the month the new position
    # first earns (same alignment as r_log)
    p = pos_al.values
    prev = np.concatenate([[0.0], p[:-1]])
    cost = np.where(p > prev, BUY_BPS / 1e4,
                    np.where(p < prev, SELL_BPS / 1e4, 0.0))
    net_log = r_log.values - cost
    gross_simple = np.expm1(r_log.values)
    net_simple = np.expm1(net_log)
    months = r_log.index

    def stats(s):
        s = np.asarray(s, dtype=float)
        s = s[np.isfinite(s)]
        if len(s) < 12:
            return {"n": int(len(s))}
        eq = np.cumprod(1 + s)
        total = float(eq[-1] - 1)
        ann = float((1 + total) ** (12 / len(s)) - 1) if total > -1 else np.nan
        peak = np.maximum.accumulate(eq)
        maxdd = float(np.max(1 - eq / peak))
        sd = float(np.std(s, ddof=1))
        sharpe = float(np.mean(s) / sd * math.sqrt(12)) if sd > 0 else np.nan
        return {"n": int(len(s)), "total_ret": total, "ann_ret": ann,
                "sharpe": sharpe, "maxdd": maxdd,
                "hit": float(np.mean(s > 0))}

    b50 = set50_m.reindex(months)
    bstats = stats(np.expm1(b50.values))
    flips = int(np.sum((p[1:] != p[:-1]))) if len(p) > 1 else 0
    return {"gross": stats(gross_simple), "net": stats(net_simple),
            "bench_set50_bh": bstats,
            "turnover_flips": flips,
            "flat_share": float(1 - pos_al.mean()),
            "n_months": int(len(months))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--boot", type=int, default=500)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)

    flow_f = build_flow()
    baskets_m = build_monthly_panels()
    set_m = baskets_m["SET"]
    set50_m = baskets_m["SET50"]
    months_idx = flow_f.index

    # restrict baskets: >=60 VALID (non-NaN) monthly obs in flow era;
    # SET itself is excluded from scoring — excess vs SET is identically
    # 0 (kept for strategy legs only)
    usable = {}
    for b, s in baskets_m.items():
        if b == "SET":
            continue
        valid_months = s.dropna().index.intersection(months_idx)
        if len(valid_months) >= 60:
            usable[b] = s
    book = ExcessBook(usable, set_m, months_idx)
    print(f"flow months: {len(months_idx)} "
          f"({months_idx[0].date()}..{months_idx[-1].date()})")
    print(f"baskets scored: {book.names}")

    feature_rows = flow_f.copy()
    feature_rows["month"] = feature_rows.index.strftime("%Y-%m")
    feature_rows.to_csv(os.path.join(OUT, "flow_features.csv"))

    rows, placebo_rows = [], []

    # ---- hypothesis cells -------------------------------------------
    cells = []
    for zcol in ("fz24", "fz12"):
        for direction, dname in (("pos", "buy"), ("neg", "sell")):
            for h in HORIZONS:
                for lag in LAGS:
                    cells.append((zcol, direction, dname, h, lag))

    real_cells = {}
    for zcol, direction, dname, h, lag in cells:
        res, starts = score_signal(flow_f, zcol, Z_THR, direction,
                                   book, h, lag, months_idx)
        key = (zcol, dname, h, lag)
        real_cells[key] = res
        for b, r in res.items():
            ep = np.array(r["episodes"])
            rows.append({
                "basket": b, "z": zcol, "direction": dname, "h": h,
                "lag": lag, "n_signal_months": r["n_signal"],
                "n_episodes": r["n_episodes"],
                "ep_mean_excess": float(np.nanmean(ep)) if len(ep) else np.nan,
                "ep_median": float(np.nanmedian(ep)) if len(ep) else np.nan,
                "ep_n": int(len(ep)),
                "all_mean_excess": float(np.nanmean(r["all_months"]))
                if r["all_months"] else np.nan,
            })

    # ---- placebo P1: shifted flow ------------------------------------
    plac_means = {k: {b: [] for b in book.names} for k in real_cells}
    for rep in range(args.boot):
        sf = shifted_flow(flow_f, rep, args.seed + rep)
        for zcol, direction, dname, h, lag in cells:
            res, _ = score_signal(sf, zcol, Z_THR, direction,
                                  book, h, lag, months_idx)
            key = (zcol, dname, h, lag)
            for b, r in res.items():
                ep = np.array(r["episodes"])
                if len(ep):
                    m = float(np.nanmean(ep))
                    plac_means[key][b].append(m)
                    placebo_rows.append({"rep": rep, "basket": b,
                                         "z": zcol, "direction": dname,
                                         "h": h, "lag": lag,
                                         "ep_mean": m, "n_ep": len(ep)})
        if (rep + 1) % 50 == 0:
            print(f"  placebo rep {rep+1}/{args.boot}", flush=True)

    # p_beat per cell
    sig_rows = pd.DataFrame(rows)
    plac_df = pd.DataFrame(placebo_rows)
    pvals = []
    for _, row in sig_rows.iterrows():
        key = (row["z"], row["direction"], int(row["h"]), int(row["lag"]))
        dist = plac_means.get(key, {}).get(row["basket"], [])
        real = row["ep_mean_excess"]
        if row["direction"] == "buy":
            pv = float(np.mean([d >= real for d in dist])) if dist else np.nan
        else:
            pv = float(np.mean([d <= real for d in dist])) if dist else np.nan
        pvals.append(pv)
    sig_rows["p_beat_placebo"] = pvals

    # ---- placebo P2: random months (reference) -----------------------
    rand_rows = []
    for key, res in real_cells.items():
        zcol, dname, h, lag = key
        n_ep = max(r["n_episodes"] for r in res.values())
        for rep in range(200):
            rm = random_month_placebo(book, n_ep, h, lag, months_idx, rng)
            for b, v in rm.items():
                rand_rows.append({"rep": rep, "basket": b, "z": zcol,
                                  "direction": dname, "h": h, "lag": lag,
                                  "mean_excess": v})
    rand_df = pd.DataFrame(rand_rows)

    sig_rows.to_csv(os.path.join(OUT, "flow_signals.csv"), index=False)
    plac_df.to_csv(os.path.join(OUT, "flow_placebo.csv"), index=False)
    rand_df.to_csv(os.path.join(OUT, "flow_placebo_random.csv"),
                   index=False)

    # ---- strategy legs ----------------------------------------------
    strat_baskets = dict(usable)
    strat_baskets["SET"] = set_m
    strat = {}
    for b in ("SET", "SET50", "banks", "electronics", "power",
              "petrochem_utilities"):
        if b in strat_baskets:
            strat[b] = strategy_stats(flow_f, strat_baskets[b], set50_m)

    # shifted-placebo distribution of strategy Sharpe (P1)
    strat_plac = {b: [] for b in strat}
    for rep in range(200):
        sf = shifted_flow(flow_f, rep, args.seed + 1000 + rep)
        for b in strat:
            st = strategy_stats(sf, strat_baskets[b], set50_m)
            sh = st["net"].get("sharpe", np.nan)
            if sh == sh:
                strat_plac[b].append(sh)

    # ---- H1c regime interaction --------------------------------------
    # SET trailing-6m momentum regime; within each regime compare
    # forward 3m excess for fz24>+1 vs <-1 episodes (lag=1).
    set_mom6 = (set_m.rolling(6, min_periods=6).sum() > 0)
    regime_rows = []
    for regime_name, want in (("mom_pos", True), ("mom_neg", False)):
        reg = {tm: bool(v) for tm, v in set_mom6.items()}
        for direction, dname in (("pos", "buy"), ("neg", "sell")):
            if direction == "pos":
                mask = (flow_f["fz24"] > 1.0).fillna(False).values
            else:
                mask = (flow_f["fz24"] < -1.0).fillna(False).values
            for s in episodes(mask):
                tm = months_idx[s]
                if reg.get(tm) is not want:
                    continue
                si = int(s)
                for b in book.names:
                    v = book.window_sum(b, np.array([si]), 3, 1)[0]
                    if not np.isfinite(v):
                        continue
                    regime_rows.append({
                        "regime": regime_name, "direction": dname,
                        "basket": b, "month": str(tm.date()),
                        "excess": float(v)})
    regime_df = pd.DataFrame(regime_rows)
    regime_df.to_csv(os.path.join(OUT, "flow_regime.csv"), index=False)
    regime_summary = (regime_df.groupby(["regime", "direction", "basket"])
                      .agg(n=("excess", "size"),
                           mean_excess=("excess", "mean"))
                      .reset_index() if len(regime_df) else
                      pd.DataFrame())

    # ---- verdict ------------------------------------------------------
    fam = sig_rows.dropna(subset=["p_beat_placebo"])
    survivors = fam[(fam["p_beat_placebo"] < 0.05)
                    & ((fam["direction"] == "buy")
                       == (fam["ep_mean_excess"] > 0))]
    bonf = 0.05 / max(1, len(fam))
    survivors_b = survivors[survivors["p_beat_placebo"] < bonf]

    out = {
        "generated": str(pd.Timestamp.now()),
        "flow_months": [str(months_idx[0].date()),
                        str(months_idx[-1].date())],
        "n_flow_months": int(len(months_idx)),
        "baskets": book.names,
        "family_cells": int(len(fam)),
        "bonferroni_alpha": bonf,
        "n_survivors_p05": int(len(survivors)),
        "n_survivors_bonf": int(len(survivors_b)),
        "survivors": survivors_b[["basket", "z", "direction", "h",
                                  "lag", "ep_mean_excess", "ep_n",
                                  "p_beat_placebo"]].to_dict("records"),
        "strategy": {b: {"net": s["net"], "gross": s["gross"],
                         "bench": s["bench_set50_bh"],
                         "turnover_flips": s["turnover_flips"],
                         "flat_share": s["flat_share"]}
                     for b, s in strat.items()},
        "strategy_placebo_sharpe": {b: {
            "n": len(v), "mean": float(np.nanmean(v)) if v else None,
            "p90": float(np.nanpercentile(v, 90)) if v else None,
            "real_net_sharpe": strat[b]["net"].get("sharpe")}
            for b, v in strat_plac.items()},
        "regime_interaction": (regime_summary.to_dict("records")
                               if len(regime_summary) else []),
    }
    with open(os.path.join(OUT, "flow_study.json"), "w") as fh:
        json.dump(out, fh, indent=2, default=str)

    # console digest
    pd.set_option("display.width", 200)
    print("\n=== episode-level cells (lag=1 primary) ===")
    show = sig_rows[(sig_rows["lag"] == 1) & (sig_rows["ep_n"] >= 5)]
    print(show[["basket", "z", "direction", "h", "ep_n",
                "ep_mean_excess", "p_beat_placebo"]]
          .sort_values(["z", "direction", "h", "basket"])
          .to_string(index=False))
    print("\n=== strategies (net of costs) ===")
    for b, s in strat.items():
        print(f"{b:22s} net_sharpe={s['net'].get('sharpe')} "
              f"gross={s['gross'].get('sharpe')} "
              f"bench={s['bench_set50_bh'].get('sharpe')} "
              f"flips={s['turnover_flips']} "
              f"plac_p90={out['strategy_placebo_sharpe'][b]['p90']}")
    print(f"\nfamily={len(fam)} bonf_alpha={bonf:.5f} "
          f"survivors_p05={len(survivors)} bonf={len(survivors_b)}")


if __name__ == "__main__":
    main()
