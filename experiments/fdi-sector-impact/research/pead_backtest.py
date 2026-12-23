#!/usr/bin/env python3
"""Tradeable PEAD backtest on SET (card lab-set-pead-study, Phase 1b).

Reads data/pead_events_scored.csv (written by pead_event_study.py —
real F45 events with t0, yahoo estimate-surprise tercile).

Strategy (pre-registered):
  LONG top-surprise-tercile (T3) stocks at CLOSE of t0, hold H trading
  days, exit at close of t0+H.  Single stocks cannot be shorted on SET
  (no retail borrow; BCAP inverse ETFs exist only at index level —
  OPS-0111), so the tradeable form is LONG-only vs benchmarks; the
  T3-T1 spread is reported as a HYPOTHETICAL (infeasible) variant.

Capital model (no lookahead): capital C=1.0; each entry invests
notional = min(FRACTION, cash) with FRACTION=0.04 (~25 concurrent
slots — earnings cluster ~15-25 names).  Unused cash earns 0%.
Entries at close of t0i, exits at close of t0i+H; a position earns
simple close-to-close returns for days t0i+1..t0i+H.  Position value
fixed at entry notional (self-financing; daily-rebalanced EW would
cost more turnover than the 0.70% RT model allows — disclosed).

Costs per position on entry notional: buy 0.35%; on exit proceeds:
sell 0.35% (backtest.py convention ~0.70% RT = 15bps comm + 15bps
spread/side + 10bps STT on sell).

Benchmarks: SET50 and SET index buy-and-hold over the same span;
"ALL" = every scored event long (isolates surprise-selection alpha
from the earnings-window beta).

Placebo (B sims each):
  shift   — event t0 shifted +/-126td onto non-event days (same
            exclusion rule as the CAR study), same tercile labels
  perm    — tercile labels shuffled within fiscal cohort, real t0s
  random  — era-matched random non-event days per ticker
Survival screen: one-sided p_beat = P(placebo total >= real) < 0.10.

Run: python3 research/pead_backtest.py [--holds 20,60] [--boot 200]
Outputs: data/pead_backtest.json + data/pead_bt_T3_H{20,60}.csv
"""
import argparse
import json
import math
import os

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(ROOT)
DATA = os.path.join(EXP, "data")
STOCKS = os.path.join(DATA, "set_stocks")
BUY_COST = 0.0035
SELL_COST = 0.0035
FRACTION = 0.04
EXCL_TD = 10
TRADING_DAYS = 252


def load_index(name, dates=None):
    df = pd.read_csv(os.path.join(STOCKS, name + ".csv"),
                     parse_dates=["date"]).sort_values("date") \
        .reset_index(drop=True)
    df["ret"] = df["close"].astype(float).pct_change()
    if dates is not None:
        df = df.set_index("date").reindex(dates).reset_index()
    return df


def load_px(t, dates):
    p = os.path.join(STOCKS, t + ".csv")
    if not os.path.exists(p):
        return None
    df = pd.read_csv(p, parse_dates=["date"]).sort_values("date")
    s = df.set_index("date")["close"].astype(float)
    s = s[~s.index.duplicated()]
    return s.reindex(dates).ffill().pct_change(fill_method=None)


def simulate(events, rets, dates, hold, only_tercile="T3",
             tercile_col="tercile", win=None):
    """Vectorized-ish daily sim.  Returns (daily_df, trades_df).
    win=(lo,hi) full-calendar index bounds; all variants share it so
    curves align for spreads/benchmarks."""
    n = len(dates)
    bmap = {d: i for i, d in enumerate(dates)}
    ev = events.copy()
    ev["t0"] = pd.to_datetime(ev["t0"])
    ev["t0i"] = ev["t0"].map(lambda x: bmap.get(x))
    ev = ev.dropna(subset=["t0i"]).copy()
    ev["t0i"] = ev["t0i"].astype(int)
    ev["exit_i"] = ev["t0i"] + hold
    if only_tercile is not None:
        ev = ev[ev[tercile_col] == only_tercile]
    ev = ev[ev.exit_i < n]
    ev = ev[ev.ticker.isin(rets.keys())]
    if ev.empty:
        return pd.DataFrame({"ret": np.zeros(n)}), pd.DataFrame()

    # slice to the active window [first entry -2, last exit] — flat
    # outside, identical equity; ~10x faster than full history
    if win is None:
        lo = max(0, int(ev.t0i.min()) - 2)
        hi = min(n, int(ev.exit_i.max()) + 1)
    else:
        lo, hi = win
    off = lo
    n = hi - lo
    dates_s = dates.iloc[lo:hi].reset_index(drop=True)
    ev["t0i"] = ev["t0i"] - off
    ev["exit_i"] = ev["exit_i"] - off
    ev = ev[(ev.t0i >= 0) & (ev.exit_i < n)]
    ret_arr = {t: s.values[lo:hi] for t, s in rets.items()}
    rets_s = {t: pd.Series(v, index=dates_s)
              for t, v in ret_arr.items()}

    # per-day entry lists and exit lists
    entries = {}
    for _, r in ev.iterrows():
        entries.setdefault(int(r.t0i), []).append(r)

    cash = 1.0
    open_pos = {}   # id -> dict
    seq = 0
    strat = np.zeros(n)
    n_open_day = np.zeros(n)
    trades = []

    for d in range(n):
        # 1) day-d return contributions from positions open during d
        num = 0.0
        wsum = 0.0
        for p in open_pos.values():
            if p["entry_i"] < d <= p["exit_i"]:
                rv = ret_arr[p["ticker"]][d]
                if np.isfinite(rv):
                    num += p["notional"] * rv
                    wsum += p["notional"]
        strat[d] = num
        n_open_day[d] = wsum
        # 2) settle exits at close of d (they earned day d already)
        done = [k for k, p in open_pos.items() if p["exit_i"] == d]
        for k in done:
            p = open_pos.pop(k)
            s = rets_s[p["ticker"]]
            seg = s.iloc[p["entry_i"] + 1:p["exit_i"] + 1].values
            seg = seg[np.isfinite(seg)]
            gross = float(np.prod(1 + seg) - 1) if len(seg) else np.nan
            if np.isfinite(gross):
                proceeds = p["notional"] * (1 + gross)
                cash += proceeds * (1 - SELL_COST)
                trades.append({"ticker": p["ticker"], "entry_i":
                               p["entry_i"], "exit_i": p["exit_i"],
                               "notional": p["notional"], "gross": gross,
                               "net": proceeds * (1 - SELL_COST) -
                               p["notional"] - p["buy_cost"]})
            else:
                cash += p["notional"]
        # 3) entries at close of d
        for r in entries.get(d, []):
            notional = min(FRACTION, cash)
            if notional <= 1e-6:
                continue
            buy = notional * BUY_COST
            cash -= notional + buy
            open_pos[seq] = {"ticker": r.ticker, "entry_i": d,
                             "exit_i": int(r.exit_i),
                             "notional": notional, "buy_cost": buy}
            seq += 1

    daily = pd.DataFrame({"date": dates_s.values, "ret": strat,
                          "open_notional": n_open_day})
    daily["eq"] = (1 + daily["ret"]).cumprod()
    return daily, pd.DataFrame(trades)


def metrics(daily, bench_set, bench_set50):
    r = daily["ret"].values
    eq = daily["eq"].values
    tot = float(eq[-1] - 1)
    yrs = len(r) / TRADING_DAYS
    ann = float(eq[-1] ** (1 / yrs) - 1) if yrs > 0 else math.nan
    sd = float(np.nanstd(r) * math.sqrt(TRADING_DAYS))
    sharpe = ann / sd if sd > 0 else math.nan
    peak = np.maximum.accumulate(eq)
    mdd = float(np.min(eq / peak - 1))
    # benchmarks over the SAME date window as the strategy curve
    dd = pd.DatetimeIndex(daily["date"])
    b = bench_set50.set_index("date").reindex(dd)["ret"] \
        .fillna(0).reset_index(drop=True)
    s = bench_set.set_index("date").reindex(dd)["ret"] \
        .fillna(0).reset_index(drop=True)
    b_eq = float(np.prod(1 + b.values) - 1)
    s_eq = float(np.prod(1 + s.values) - 1)
    return {"total": tot, "ann": ann, "sharpe": sharpe, "maxdd": mdd,
            "set50_total": b_eq,
            "set50_ann": float((1 + b_eq) ** (1 / yrs) - 1),
            "set_total": s_eq,
            "excess_vs_set50": tot - b_eq,
            "n_days": int(len(r))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--holds", default="20,60")
    ap.add_argument("--boot", type=int, default=200)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--placebo", type=int, default=1)
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)

    E = pd.read_csv(os.path.join(DATA, "pead_events_scored.csv"))
    E["announce"] = pd.to_datetime(E["announce"])
    E["endDate"] = pd.to_datetime(E["endDate"])
    E["cohort"] = (E.endDate.dt.year.astype(str) + "Q" +
                   ((E.endDate.dt.month - 1) // 3 + 1).astype(str))
    print(f"events {len(E)} terciles "
          f"{E.tercile.value_counts(dropna=False).to_dict()}")

    # calendar = SET index (covers all event dates; SET50 reindexed on)
    setdf = load_index("SET")
    dates = pd.to_datetime(setdf["date"])
    set50 = load_index("SET50", dates=dates)
    setfull = setdf  # aligned already (same order)
    n = len(dates)

    tickers = sorted(E.ticker.unique())
    rets = {}
    for t in tickers:
        s = load_px(t, dates)
        if s is not None and s.notna().sum() > 500:
            rets[t] = s
    print(f"price panels {len(rets)}/{len(tickers)}")

    # shared sim window per hold: [first t0 -2, last exit +1] over ALL
    # scored events — every variant + placebo uses it so curves align
    bmap = {d: i for i, d in enumerate(dates)}
    t0i_all = E.t0.map(lambda x: bmap.get(pd.Timestamp(x)))
    t0i_all = t0i_all.dropna().astype(int)

    out = {}
    for H in [int(x) for x in args.holds.split(",")]:
        lo_w = max(0, int(t0i_all.min()) - 2)
        hi_w = min(n, int(t0i_all.max()) + H + 1)
        win = (lo_w, hi_w)
        res = {}
        curves = {}
        for name, sub, ter in [
                ("T3", E, "T3"), ("T2", E, "T2"), ("T1", E, "T1"),
                ("ALL", E.assign(tercile="ALL"), None)]:
            d, tr = simulate(sub, rets, dates, H,
                             only_tercile=ter, win=win)
            res[name] = metrics(d, setfull, set50)
            res[name]["n_trades"] = int(len(tr))
            curves[name] = d
            if name == "T3":
                tr.to_csv(os.path.join(
                    DATA, f"pead_bt_trades_H{H}.csv"), index=False)
        # hypothetical T3-T1 daily spread (no costs on short leg)
        spr = (curves["T3"]["ret"] - curves["T1"]["ret"]).values
        sp_eq = float(np.prod(1 + spr) - 1)
        res["spread_T3minusT1_gross"] = sp_eq
        res["avg_open_notional_T3"] = float(
            curves["T3"]["open_notional"].mean())
        out[f"H{H}"] = res
        curves["T3"].to_csv(os.path.join(
            DATA, f"pead_bt_T3_H{H}.csv"), index=False)
        curves["ALL"].to_csv(os.path.join(
            DATA, f"pead_bt_ALL_H{H}.csv"), index=False)

        if args.placebo:
            plac = {"shift": [], "perm": [], "random": []}
            real_tot = res["T3"]["total"]
            bmap = {d: i for i, d in enumerate(dates)}
            ev_t0 = {}
            for _, r in E.iterrows():
                ti = bmap.get(pd.Timestamp(r.t0))
                if ti is not None:
                    ev_t0.setdefault(r.ticker, []).append(ti)
            # shifted-date placebo: quarterly earnings sit ~63td apart,
            # so a fixed ±126td shift lands on the adjacent report and
            # gets excluded (n=2).  Draw a per-event offset in
            # ±[15,50]td instead — close enough to preserve drift
            # autocorrelation, far enough to miss neighbouring reports.
            for b in range(args.boot):
                Ep = E.copy()
                nts = []
                for _, r in Ep.iterrows():
                    ti = bmap.get(pd.Timestamp(r.t0))
                    off = int(rng.integers(15, 51)) * \
                        (1 if rng.random() < 0.5 else -1)
                    cand = ti + off if ti is not None else None
                    ok = (cand is not None and 70 <= cand < n - H - 5)
                    if ok:
                        for e in ev_t0.get(r.ticker, []):
                            if abs(cand - e) <= EXCL_TD:
                                ok = False
                                break
                    nts.append(dates.iloc[cand] if ok else pd.NaT)
                Ep["t0"] = pd.to_datetime(nts)
                Ep = Ep.dropna(subset=["t0"])
                if len(Ep) < 50:
                    continue
                dp, _ = simulate(Ep, rets, dates, H, win=win)
                if "date" in dp:
                    plac["shift"].append(
                        metrics(dp, setfull, set50)["total"])
            for b in range(args.boot):
                Ep = E.copy()
                for coh, g in E.groupby("cohort"):
                    vals = g["tercile"].values.copy()
                    rng.shuffle(vals)
                    Ep.loc[g.index, "tercile"] = vals
                dp, _ = simulate(Ep, rets, dates, H, win=win)
                if "date" in dp:
                    plac["perm"].append(
                        metrics(dp, setfull, set50)["total"])
            for b in range(args.boot):
                rows = []
                for t in tickers:
                    if t not in rets:
                        continue
                    ys = E[E.ticker == t].announce.dt.year.unique()
                    if len(ys) == 0:
                        continue
                    # up to 3 era-matched random dates per ticker so the
                    # basket reaches ~150 events (>=50 gate)
                    for _ in range(3):
                        y = ys[rng.integers(len(ys))]
                        idxs = np.where(dates.dt.year.values == y)[0]
                        idxs = idxs[(idxs >= 70) & (idxs + H + 5 < n)]
                        if len(idxs) == 0:
                            continue
                        cand = int(idxs[rng.integers(len(idxs))])
                        if any(abs(cand - e) <= EXCL_TD
                               for e in ev_t0.get(t, [])):
                            continue
                        rows.append({"ticker": t,
                                     "t0": dates.iloc[cand],
                                     "tercile": "T3"})
                if len(rows) < 50:
                    continue
                Ep = pd.DataFrame(rows)
                dp, _ = simulate(Ep, rets, dates, H, win=win)
                if "date" in dp:
                    plac["random"].append(
                        metrics(dp, setfull, set50)["total"])
            summ = {}
            for k, v in plac.items():
                if not v:
                    continue
                v = np.array(v)
                summ[k] = {"n": int(len(v)), "mean": float(v.mean()),
                           "p5": float(np.percentile(v, 5)),
                           "p95": float(np.percentile(v, 95)),
                           "p_beat": float(np.mean(v >= real_tot))}
            out[f"H{H}"]["placebo"] = summ
            out[f"H{H}"]["real_total"] = real_tot

    with open(os.path.join(DATA, "pead_backtest.json"), "w") as f:
        json.dump(out, f, indent=2, default=str)
    print(json.dumps(out, indent=2, default=str)[:6000])


if __name__ == "__main__":
    main()
