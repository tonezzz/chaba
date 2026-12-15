#!/usr/bin/env python3
"""set_trail_backtest.py — per-name trailing-stop overlay on the SET
buy-zone screen (BEN-2588 follow-up).

set_screen_backtest showed zone entries beat SET50 only at 63d and
the -3/-6/-9% dip rungs lose everywhere. Open question: does exit
MANAGEMENT (trailing stop) beat fixed-horizon holding on the same
entries? Gold's trail3_cool was the only overlay to survive its
sweep — this tests the stock analog.

Position convention (same as jh_trade_eval): pos[t-1] earns ret[t].
A zone-entry trade enters at close s (pos[s]=1, first earns ret[s+1])
and exits at close j (pos[j]=0 — ret[j] already earned). Portfolio =
equal weight across all universe names; a flat name earns 0 (cash).
Cost: COST_RT subtracted once per trade entry at weight 1/N_NAMES.

Strategies:
  ZT<K>_<exit>  zone-entry anchored trail, K in {5,8,12}%:
                  stop  — exit on close <= peak*(1-K) only
                  stoz  — stop OR zone leaves BUY_ZONE
                  st21  — stop OR 21 trading days max hold
  H63           zone entry, hold 63 trading days (current-advisor
                horizon baseline)
  AT<K>         always-long per name, K trail, re-enter on
                stop-peak reclaim (gold trail3_hot analog — control:
                does trailing help stocks ungated?)
  BH            buy&hold (baseline)

Metrics: per-trade n/mean-net/win%/profit-factor/mean-excess-vs-SET50;
portfolio logret/maxDD vs SET50 bh and vs equal-weight-universe bh.

Caveats: same universe/survivorship limits as set_screen_backtest
(today's SET50+HELD, no PIT constituents); close-only fills.

Run:  .venv/bin/python live/set_trail_backtest.py [--out PATH]
"""
from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from fetch_set50_stocks import TICKERS, HELD  # noqa: E402
from set_screen_backtest import (UNIVERSE, index_frame,  # noqa: E402
                                 ticker_frame)

COST_RT = 0.003
KS = [0.05, 0.08, 0.12]
ZT_EXITS = ["stop", "stoz", "st21"]
HOLD_D = 63
MAX_HOLD_21 = 21
TRADING_DAYS = 245


def zone_entries(zone_vals):
    return [i for i in range(1, len(zone_vals))
            if zone_vals[i] == "BUY_ZONE" and zone_vals[i - 1] != "BUY_ZONE"]


def zt_pos_series(f, K, exit_kind):
    """Daily pos (0/1) for zone-entry trail strategy on one ticker.
    Also returns trade list for per-trade stats."""
    close = f["close"].values.astype(float)
    zone = f["zone"].values
    n = len(close)
    pos = np.zeros(n)
    trades = []
    ei_list = zone_entries(zone)
    ei = 0
    last_exit = -1
    while ei < len(ei_list):
        s = ei_list[ei]
        ei += 1
        if s < last_exit or not np.isfinite(close[s]):
            continue                      # one open trade per name
        entry_px = close[s]
        peak = entry_px
        j = s + 1
        exit_j = None
        reason = None
        while j < n:
            c = close[j]
            if np.isfinite(c):
                if c > peak:
                    peak = c
                if c <= peak * (1 - K):
                    exit_j, reason = j, "stop"
                    break
                if exit_kind == "stoz" and zone[j] != "BUY_ZONE":
                    exit_j, reason = j, "zone"
                    break
                if exit_kind == "st21" and j - s >= MAX_HOLD_21:
                    exit_j, reason = j, "time"
                    break
                if exit_kind == "h63" and j - s >= HOLD_D:
                    exit_j, reason = j, "time"
                    break
            j += 1
        if exit_j is None:
            exit_j, reason = n - 1, "eod"
        for i in range(s, exit_j):
            pos[i] = 1.0
        trades.append({
            "entry_i": s, "exit_i": exit_j,
            "entry_date": str(f.index[s].date()),
            "exit_date": str(f.index[exit_j].date()),
            "ret_gross": float(close[exit_j] / entry_px - 1)
            if np.isfinite(close[exit_j]) else None,
            "reason": reason,
        })
        last_exit = exit_j
    return pos, trades


def at_pos_series(close, K):
    """Always-long K-trail, re-enter on stop-peak reclaim."""
    n = len(close)
    pos = np.zeros(n)
    state = "flat"
    peak = stop_peak = np.nan
    for i in range(n):
        c = close[i]
        if not np.isfinite(c):
            continue
        if state == "flat":
            state, peak = "long", c
            pos[i] = 1.0
        elif state == "long":
            if c > peak:
                peak = c
            if c <= peak * (1 - K):
                state, stop_peak = "stopped", peak
            else:
                pos[i] = 1.0
        else:
            if c > stop_peak:
                state, peak = "long", c
                pos[i] = 1.0
    return pos


def portfolio_stats(pos_by_t, ret_by_t, names):
    """Equal-weight portfolio: daily ret = mean over names of
    pos[t-1]*ret[t] (flat name = cash 0). Returns dict of stats."""
    idx = ret_by_t.index
    strat = pd.Series(0.0, index=idx)
    cnt = pd.Series(0, index=idx)
    for t in names:
        p = pos_by_t[t].reindex(idx).fillna(0.0)
        r = ret_by_t[t].reindex(idx)
        valid = r.notna()
        strat = strat + (p.shift(1).fillna(0.0) * r.fillna(0.0))
        cnt = cnt + valid.astype(int)
    # mean over names with data that day
    strat = strat / cnt.replace(0, np.nan)
    strat = strat.fillna(0.0)
    eq = np.exp(strat.cumsum())
    dd = float((eq / eq.cummax() - 1).min())
    yrs = len(strat) / TRADING_DAYS
    return {"logret": float(strat.sum()), "maxdd": dd,
            "ann": float(strat.sum()) / yrs if yrs else 0.0,
            "eq": eq}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    frames = {}
    for t in UNIVERSE:
        f = ticker_frame(t)
        if f is not None:
            f.attrs["ticker"] = t
            frames[t] = f
    idx = index_frame()
    names = sorted(frames)
    N = len(names)
    print(f"universe {N}/{len(UNIVERSE)} tickers", file=sys.stderr)

    # aligned close/ret frames
    close_df = pd.DataFrame({t: f["close"] for t, f in frames.items()})
    ret_df = close_df.pct_change()
    dates = close_df.index

    L = ["# SET per-name trail overlay backtest", ""]
    L.append(f"{N} tickers, close-only, {COST_RT * 100:.1f}% roundtrip "
             "per trade. Portfolio = equal weight across names; flat "
             "name earns 0. pos[t-1] earns ret[t].", "")

    # ---------- per-trade stats ----------
    L += ["## Per-trade stats (zone-entry strategies)", "",
          "| strategy | n | mean net% | win% | profit-factor "
          "| mean excess vs SET50% | med days | exit mix |",
          "|---|---|---|---|---|---|---|---|"]

    idx_close = idx["close"]

    def idx_ret_pct(d0, d1):
        try:
            s = idx_close.loc[:d0].iloc[-1]
            e = idx_close.loc[d1:].iloc[0]
            return float(e / s - 1) * 100
        except Exception:
            return None

    strat_trades = {}
    pos_store = {}
    for K in KS:
        for ex in ZT_EXITS + ["h63"]:
            name = (f"ZT{int(K*100)}_{ex}" if ex != "h63"
                    else f"H63")
            all_trades = []
            pos_df = pd.DataFrame(0.0, index=dates,
                                  columns=names)
            for t in names:
                f = frames[t]
                kk = K if ex != "h63" else 2.0  # h63: stop never fires
                pos, trs = zt_pos_series(f, kk, ex)
                pos_df[t] = pd.Series(pos, index=f.index).reindex(
                    dates).fillna(0.0)
                for tr in trs:
                    tr["t"] = t
                    tr["ret_net"] = (tr["ret_gross"] - COST_RT
                                     if tr["ret_gross"] is not None
                                     else None)
                all_trades += trs
            strat_trades[name] = all_trades
            pos_store[name] = pos_df
    # dedupe: h63 computed 3x identically — keep last only
    pos_store = {k: v for k, v in pos_store.items()
                 if not k.startswith("ZT") or k.endswith(
                     ("stop", "stoz", "st21"))}
    strat_trades = {k: v for k, v in strat_trades.items()
                    if not (k.startswith("ZT") and k.endswith("h63"))}

    summary = {}
    for name, trades in strat_trades.items():
        rets = [t["ret_net"] for t in trades if t["ret_net"] is not None]
        exc = []
        durs = []
        reasons = defaultdict(int)
        for t in trades:
            reasons[t["reason"]] += 1
            if t["ret_net"] is None:
                continue
            ir = idx_ret_pct(t["entry_date"], t["exit_date"])
            if ir is not None:
                exc.append(t["ret_net"] * 100 - ir)
            try:
                durs.append((pd.Timestamp(t["exit_date"])
                             - pd.Timestamp(t["entry_date"])).days)
            except Exception:
                pass
        wins = [r for r in rets if r > 0]
        losses = [r for r in rets if r <= 0]
        pf = (sum(wins) / abs(sum(losses))) if losses else None
        rmix = "/".join(f"{k}:{v}" for k, v in
                        sorted(reasons.items(), key=lambda x: -x[1])[:3])
        summary[name] = {
            "n": len(trades),
            "mean_net": float(np.mean(rets)) if rets else None,
            "win": float(np.mean([r > 0 for r in rets])) if rets else None,
            "pf": pf, "mean_exc": float(np.mean(exc)) if exc else None,
            "med_days": float(np.median(durs)) if durs else None,
            "rmix": rmix,
        }
        s = summary[name]
        pf_s = f"{s['pf']:.2f}" if s["pf"] is not None else "—"
        L.append(f"| {name} | {s['n']} | {s['mean_net'] * 100:+.2f} "
                 f"| {s['win'] * 100:.0f}% | {pf_s} "
                 f"| {s['mean_exc']:+.2f} | {s['med_days']:.0f} "
                 f"| {s['rmix']} |")
    L.append("")

    # ---------- portfolio layer ----------
    L += ["## Portfolio layer — equal weight across names", "",
          "strat = mean over names of pos[t-1]*ret[t]; flat name = "
          "cash. Costs: 0.3% RT charged per trade at entry (approx "
          "1/N weight). vs SET50 bh and vs equal-weight-universe bh "
          "(always-long every name).", "",
          "| strategy | logret | maxDD | ann | vs SET50 bh | "
          "vs EW-universe bh |",
          "|---|---|---|---|---|---|"]

    port = {}
    # baselines
    bh_pos = pd.DataFrame(1.0, index=dates, columns=names)
    port["EW-universe bh"] = portfolio_stats(bh_pos, ret_df, names)
    # SET50 bh logret over span
    ic = idx_close.loc[dates[0]:dates[-1]]
    set50_log = float(np.log(ic.iloc[-1] / ic.iloc[0])) \
        if len(ic) > 1 else 0.0
    for name in ["H63"] + [f"ZT{int(k*100)}_{e}" for k in KS
                           for e in ZT_EXITS]:
        if name not in pos_store:
            continue
        pos_df = pos_store[name].copy()
        # charge cost: on each entry date subtract COST_RT/N from that
        # day's strat — approximate via trade entry_i
        strat = portfolio_stats(pos_df, ret_df, names)
        n_trades = len(strat_trades.get(name, []))
        cost_drag = COST_RT * n_trades / N  # total log approx
        strat["logret"] -= cost_drag
        port[name] = strat
    for name in ["EW-universe bh", "H63"] + \
            [f"ZT{int(k*100)}_{e}" for k in KS for e in ZT_EXITS]:
        if name not in port:
            continue
        s = port[name]
        L.append(f"| {name} | {s['logret']:+.3f} | {s['maxdd']:.3f} "
                 f"| {s['ann']:+.3f} | {s['logret'] - set50_log:+.3f} "
                 f"| {s['logret'] - port['EW-universe bh']['logret']:+.3f} |")
    L.append("")

    # ---------- AT control ----------
    L += ["## Always-long trail control (per-name pos -> EW portfolio)",
          "", "| K | portfolio logret | maxDD | mean name Δ vs own bh "
          "| names beat bh |", "|---|---|---|---|---|"]
    at_port = {}
    for K in KS:
        pos_df = pd.DataFrame(0.0, index=dates, columns=names)
        deltas = []
        for t in names:
            f = frames[t]
            c = f["close"]
            pos = at_pos_series(c.values.astype(float), K)
            pos_s = pd.Series(pos, index=f.index).reindex(dates) \
                .fillna(0.0)
            pos_df[t] = pos_s
            ret = c.pct_change()
            strat = float((pos_s.shift(1).fillna(0.0)
                           * ret.reindex(dates)).sum())
            bh = float(ret.reindex(dates).sum())
            deltas.append(strat - bh)
        st = portfolio_stats(pos_df, ret_df, names)
        n_entries = int(((pos_df.diff().fillna(0) > 0)).sum().sum())
        st["logret"] -= COST_RT * n_entries / N
        at_port[K] = st
        deltas = np.array(deltas)
        L.append(f"| {int(K*100)}% | {st['logret']:+.3f} "
                 f"| {st['maxdd']:.3f} "
                 f"| {np.mean(deltas):+.3f} | {(deltas > 0).sum()}/"
                 f"{len(deltas)} |")
    L.append("")
    L.append(f"SET50 buy&hold logret over span: {set50_log:+.3f}; "
             f"EW-universe bh: {port['EW-universe bh']['logret']:+.3f}")
    L += ["", "_generated by live/set_trail_backtest.py — zone-entry "
          "trail replay; survivorship/close-only caveats apply._", ""]
    md = "\n".join(L)
    if args.out:
        Path(args.out).write_text(md)
        print(f"wrote {args.out}", file=sys.stderr)
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
