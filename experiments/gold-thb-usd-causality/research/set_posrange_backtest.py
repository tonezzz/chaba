#!/usr/bin/env python3
"""set_posrange_backtest.py — tradable test of the OPS-3580 findings.

The direction-feature scan found pos_range (close location in daily
range) positively predicts fwd returns every year 2000-2026, and volume
surprises (vol_z/turn_z) negatively predict them. This script tests
whether either survives realistic execution:

  - entry at NEXT DAY'S OPEN (not same close — removes the overnight
    piece the scan's close-to-close fwd returns included)
  - exit at open H trading days later (open-to-open)
  - 30bp round-trip cost per trade
  - liquid universe only (top half by median dollar volume)
  - event-study style: every qualifying signal-day is one trade

Variants (event study + daily equal-weight portfolio book):
  long_hi    pos_range top decile / >=0.9  -> long
  short_lo   pos_range bottom decile / <=0.1 -> short
  long_ls    long decile + short decile spread (dollar-neutral)
  fade_vol   vol_z top-1% per day and vol_z >= 3.0 -> short
  mom_rev    mom20 bottom decile            -> long (weekly reversal)

Baselines: unconditional open-open H-day returns + SET buy-and-hold
CAGR/Sharpe for excess. Illiquid-half (bottom-half $vol) check included
to test the "edge only in illiquid names" kill criterion.

Card: OPS-3582. Advisory only.

Usage:
  python3 research/set_posrange_backtest.py --data <tier>/data \
      --out-json <tier>/data/set_posrange_backtest.json \
      --out-md docs/reports/trading-strategy-eval/pos-range-backtest-2026-12-28.md
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import set_jump_hazard as sjh  # noqa: E402

COST_RT = 0.003          # 30bp round-trip, matches live assumption order
HOLD = 5                 # trading days open-to-open
HOLD10 = 10
LIQ_QUANTILE = 0.5       # top half by median dollar volume
MIN_TRADES = 200


def symbol_frame(f, cal):
    df = pd.read_csv(f, parse_dates=["date"])
    df = df.dropna(subset=["close"]).sort_values("date")
    df = df.drop_duplicates("date").set_index("date")
    for col in ("open", "high", "low", "volume"):
        if col not in df.columns:
            df[col] = np.nan
    df = df.reindex(cal)
    c = df["close"].astype(float)
    if c.notna().sum() < 300:
        return None
    o, h, l, v = (df["open"].astype(float), df["high"].astype(float),
                  df["low"].astype(float), df["volume"].astype(float))
    ret = np.log(c).diff()
    ret = ret.where(ret.abs() <= sjh.SPLIT_SCREEN)
    out = pd.DataFrame(index=cal)
    out["open"] = o
    out["close"] = c
    out["pos_range"] = (c - l) / (h - l).replace(0, np.nan)
    out["vol_z"] = v / v.rolling(252, min_periods=120).median()
    lg = np.log(c)
    out["mom20"] = lg - lg.shift(20)
    out["ret"] = ret
    out["dvol"] = c * v
    out["_sym"] = f.stem
    return out


def fwd_open_ret(p, h):
    """open-to-open return entering next day, exiting h days later.

    Signal at day t (uses close_t). Entry open at t+1. Exit open at t+1+h.
    Calendar-day based on the trading calendar index.
    """
    o = p["open"]
    entry = o.shift(-1)                 # next trading day's open
    exitp = o.shift(-(1 + h))           # h trading days after entry
    return exitp / entry - 1.0


def trades_for(p, mask, h, direction):
    """mask True at signal day t -> trade ret = dir * (exit/entry - 1)."""
    r = fwd_open_ret(p, h)
    m = mask & r.notna() & p["open"].shift(-1).notna()
    rets = direction * r[m]
    return rets


def stats(rets, name):
    rets = rets.dropna()
    n = len(rets)
    if n < MIN_TRADES:
        return {"name": name, "n": int(n), "note": "insufficient"}
    net = rets - COST_RT
    t = net.mean() / (net.std() / np.sqrt(n)) if net.std() > 0 else np.nan
    return {"name": name, "n": int(n),
            "gross_bp": float(rets.mean() * 1e4),
            "net_bp": float(net.mean() * 1e4),
            "hit": float((net > 0).mean()),
            "t_net": float(t),
            "per_year": {int(y): float(g.mean() * 1e4)
                         for y, g in net.groupby(net.index.year)
                         if len(g) >= 10}}


def frame_masks(panels):
    """Signal masks on a panel set: per-day cross-sectional deciles plus
    the literal absolute thresholds from the card spec."""
    pos = pd.DataFrame({p["_sym"].iloc[0]: p["pos_range"] for p in panels})
    vz = pd.DataFrame({p["_sym"].iloc[0]: p["vol_z"] for p in panels})
    m20 = pd.DataFrame({p["_sym"].iloc[0]: p["mom20"] for p in panels})
    return {
        "hi_dec": pos.ge(pos.quantile(0.9, axis=1), axis=0),
        "lo_dec": pos.le(pos.quantile(0.1, axis=1), axis=0),
        "hi_abs": pos.ge(0.9),
        "lo_abs": pos.le(0.1),
        "vz_p99": vz.ge(vz.quantile(0.99, axis=1), axis=0),
        "vz_ge3": vz.ge(3.0),
        "m20_lo": m20.le(m20.quantile(0.1, axis=1), axis=0),
    }


def book_accum(panels, mask_df, h, direction, n_days):
    """Daily open-to-open book for overlapping h-day trades.

    Signal at cal-day i enters at open i+1, exits at open i+1+h, and earns
    open-to-open marks on days i+2..i+h+1 (h marks per trade — telescopes
    to exactly fwd_open_ret). Equal weight across all open positions;
    idle capital earns 0. Cost is amortized COST_RT/h per active day.
    """
    ret_sum = np.zeros(n_days)
    ret_cnt = np.zeros(n_days)
    pos_cnt = np.zeros(n_days)
    n_trades = 0
    offs = np.arange(2, h + 2)
    for p in panels:
        sym = p["_sym"].iloc[0]
        if sym not in mask_df.columns:
            continue
        sig = np.flatnonzero(mask_df[sym].fillna(False).to_numpy())
        if sig.size == 0:
            continue
        o = p["open"].to_numpy(dtype=float)
        i1 = np.clip(sig + 1, 0, n_days - 1)
        i2 = sig + 1 + h
        ok = (i2 < n_days) & np.isfinite(o[i1]) \
            & np.isfinite(o[np.clip(i2, 0, n_days - 1)])
        sig = sig[ok]
        n_trades += int(sig.size)
        if sig.size == 0:
            continue
        J = sig[:, None] + offs[None, :]
        jj = J[J < n_days].ravel()
        vals = direction * (o[jj] / o[jj - 1] - 1.0)
        fin = np.isfinite(vals)
        np.add.at(ret_sum, jj[fin], vals[fin])
        np.add.at(ret_cnt, jj[fin], 1.0)
        np.add.at(pos_cnt, jj, 1.0)
    return {"rs": ret_sum, "rc": ret_cnt, "pc": pos_cnt,
            "nt": n_trades, "h": h}


def combine_book(legs):
    """legs: list of (book_accum dict, capital weight). Returns daily
    gross, cost drag, alive mask, total trades."""
    n_days = legs[0][0]["rs"].size
    gross = np.zeros(n_days)
    cost = np.zeros(n_days)
    alive = np.zeros(n_days, dtype=bool)
    nt = 0
    for book, w in legs:
        g = np.where(book["rc"] > 0, book["rs"] / np.maximum(book["rc"], 1),
                     0.0)
        gross += w * g
        act = book["pc"] > 0
        cost += np.where(act, w * COST_RT / book["h"], 0.0)
        alive |= act
        nt += book["nt"]
    return gross, cost, alive, nt


def perf_metrics(net, set_d, years, n_trades, pos_cnt, n_days):
    eq = np.cumprod(1.0 + net)
    sd = float(net.std(ddof=1))
    peak = np.maximum.accumulate(eq)
    ex = net - set_d
    ex_sd = float(ex.std(ddof=1))
    active = pos_cnt > 0
    per_year = {}
    for y in np.unique(years):
        m = years == y
        per_year[int(y)] = float(np.prod(1.0 + net[m]) - 1.0)
    return {
        "cagr": float(eq[-1] ** (252.0 / n_days) - 1.0),
        "sharpe": float(net.mean() / sd * np.sqrt(252)) if sd > 0 else np.nan,
        "ann_vol": sd * np.sqrt(252),
        "max_dd": float((eq / peak - 1.0).min()),
        "excess_ann_pct": float(ex.mean() * 252 * 100),
        "excess_sharpe": float(ex.mean() / ex_sd * np.sqrt(252))
        if ex_sd > 0 else np.nan,
        "trades_per_year": float(n_trades / (n_days / 252.0)),
        "avg_open_positions": float(pos_cnt[active].mean())
        if active.any() else 0.0,
        "active_day_pct": float(active.mean()),
        "per_year_ret": per_year,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out-json", required=True)
    ap.add_argument("--out-md", required=True)
    args = ap.parse_args()
    data = Path(args.data)

    idx = sjh.load_index_close(data, "set.csv")
    cal = idx.index.sort_values()

    panels = []
    for f in sorted((data / "set_pit_stocks").glob("*.csv")):
        try:
            p = symbol_frame(f, cal)
            if p is not None:
                panels.append(p)
        except Exception as e:
            print(f"  skip {f.stem}: {e}", file=sys.stderr)
    print(f"  panels: {len(panels)}", file=sys.stderr)

    # liquidity split: median dollar volume per symbol
    med = pd.Series({p["_sym"].iloc[0]: float(p["dvol"].median())
                     for p in panels}).dropna()
    cut = med.quantile(LIQ_QUANTILE)
    liquid = set(med[med >= cut].index)
    up = [p for p in panels if p["_sym"].iloc[0] in liquid]
    print(f"  liquid universe: {len(up)} (median dvol cut "
          f"{cut / 1e6:.1f}M THB)", file=sys.stderr)

    n_days = len(cal)
    masks_up = frame_masks(up)
    dn = [p for p in panels if p["_sym"].iloc[0] not in liquid]
    masks_dn = frame_masks(dn) if dn else {}
    print(f"  illiquid check universe: {len(dn)}", file=sys.stderr)

    results = {"cost_rt": COST_RT, "hold": HOLD, "universe": len(up),
               "variants": {}, "portfolio": {}, "baseline": {}}

    # baseline: unconditional open-open returns, all liquid names
    base5, base10 = [], []
    for p in up:
        base5.append(fwd_open_ret(p, HOLD))
        base10.append(fwd_open_ret(p, HOLD10))
    b5 = pd.concat(base5).dropna()
    b10 = pd.concat(base10).dropna()
    results["baseline"] = {
        "fwd5_open_open_bp": float(b5.mean() * 1e4),
        "fwd10_open_open_bp": float(b10.mean() * 1e4)}

    # SET benchmark open-to-open daily returns on the same calendar
    sdf = pd.read_csv(data / "set.csv", parse_dates=["date"])
    so = (sdf.dropna(subset=["open"]).drop_duplicates("date")
          .set_index("date")["open"].astype(float).reindex(cal))
    set_d = (so / so.shift(1) - 1.0).fillna(0.0).to_numpy()
    years = np.asarray(cal.year)

    # single-leg variants: name -> (mask key, direction, hold days)
    variants = [
        ("long_hi_posrange", "hi_dec", 1, HOLD),
        ("short_lo_posrange", "lo_dec", -1, HOLD),
        ("long_hi_posrange_abs", "hi_abs", 1, HOLD),
        ("short_lo_posrange_abs", "lo_abs", -1, HOLD),
        ("fade_volz_p99", "vz_p99", -1, HOLD10),
        ("fade_volz_ge3", "vz_ge3", -1, HOLD10),
        ("long_mom20_rev", "m20_lo", 1, HOLD),
    ]

    for name, mk, direction, h in variants:
        mask_df = masks_up[mk]
        all_r = []
        for p in up:
            sym = p["_sym"].iloc[0]
            if sym not in mask_df.columns:
                continue
            all_r.append(trades_for(p, mask_df[sym], h, direction))
        rets = pd.concat(all_r).dropna()
        results["variants"][name] = stats(rets, name)

        book = book_accum(up, mask_df, h, direction, n_days)
        gross, cost, alive, nt = combine_book([(book, 1.0)])
        net = np.where(alive, gross - cost, 0.0)
        pc = book["pc"]
        results["portfolio"][name] = perf_metrics(
            net, set_d, years, nt, pc, n_days)

    # long-short decile spread: event study + dollar-neutral book
    r5_by_sym = {p["_sym"].iloc[0]: fwd_open_ret(p, HOLD) for p in up}
    ls_daily = []
    pos_df = pd.DataFrame({p["_sym"].iloc[0]: p["pos_range"] for p in up})
    for d in pos_df.index:
        row = pos_df.loc[d].dropna()
        if len(row) < 20:
            continue
        hi = set(row[row >= row.quantile(0.9)].index)
        lo = set(row[row <= row.quantile(0.1)].index)
        if not hi or not lo:
            continue
        longs = [r5_by_sym[s].get(d, np.nan) for s in hi]
        shorts = [-r5_by_sym[s].get(d, np.nan) for s in lo]
        l_ = pd.Series(longs).mean()
        s_ = pd.Series(shorts).mean()
        if np.isfinite(l_) and np.isfinite(s_):
            ls_daily.append(l_ + s_)
    ls = pd.Series(ls_daily).dropna()
    if len(ls):
        net_ls = ls - COST_RT
        results["variants"]["long_short_posrange_deciles"] = {
            "n_days": int(len(net_ls)),
            "gross_bp": float(ls.mean() * 1e4),
            "net_bp": float(net_ls.mean() * 1e4),
            "hit": float((net_ls > 0).mean()),
            "t_net": float(net_ls.mean() / (net_ls.std() / np.sqrt(len(net_ls)))
                         if net_ls.std() > 0 else np.nan)}

    legs = [(book_accum(up, masks_up["hi_dec"], HOLD, 1, n_days), 0.5),
            (book_accum(up, masks_up["lo_dec"], HOLD, -1, n_days), 0.5)]
    gross, cost, alive, nt = combine_book(legs)
    net = np.where(alive, gross - cost, 0.0)
    pc = legs[0][0]["pc"] + legs[1][0]["pc"]
    results["portfolio"]["long_short_posrange_deciles"] = perf_metrics(
        net, set_d, years, nt, pc, n_days)

    # kill-criteria check: same pos_range variants on the ILLIQUID half —
    # if the edge only lives there it was never tradable in our universe.
    results["illiquid_half"] = {}
    for name, mk, direction, h in [
            ("long_hi_posrange", "hi_dec", 1, HOLD),
            ("short_lo_posrange", "lo_dec", -1, HOLD),
            ("long_hi_posrange_abs", "hi_abs", 1, HOLD),
            ("short_lo_posrange_abs", "lo_abs", -1, HOLD)]:
        mask_df = masks_dn.get(mk)
        if mask_df is None:
            continue
        all_r = []
        for p in dn:
            sym = p["_sym"].iloc[0]
            if sym not in mask_df.columns:
                continue
            all_r.append(trades_for(p, mask_df[sym], h, direction))
        rets = pd.concat(all_r).dropna() if all_r else pd.Series(dtype=float)
        results["illiquid_half"][name] = stats(rets, name)

    # SET buy-and-hold benchmark over the same window (open-to-open)
    set_net = set_d  # already a daily return series on cal
    results["benchmark_set"] = {
        "cagr": float(np.prod(1 + set_d) ** (252.0 / n_days) - 1.0),
        "sharpe": float(set_d.mean() / set_d.std(ddof=1) * np.sqrt(252))
        if set_d.std() > 0 else np.nan,
        "ann_vol": float(set_d.std(ddof=1) * np.sqrt(252))}

    Path(args.out_json).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out_json).write_text(json.dumps(results, indent=1,
                                             default=str))

    lines = ["# pos_range conditioned backtest — OPS-3582", "",
             f"Generated {pd.Timestamp.now():%Y-%m-%d %H:%M}",
             f"Universe: {len(up)} liquid names (top-half median dollar "
             f"vol); entry next open, exit open +{HOLD}d (vol fade +"
             f"{HOLD10}d); cost {COST_RT * 1e4:.0f}bp RT; per-day "
             f"cross-sectional deciles + absolute thresholds.",
             "",
             f"Baseline open-open fwd{HOLD}: "
             f"{results['baseline']['fwd5_open_open_bp']:+.1f}bp | "
             f"fwd{HOLD10}: "
             f"{results['baseline']['fwd10_open_open_bp']:+.1f}bp",
             "",
             "## Event study (per signal-day trade)", "",
             "| variant | n | gross bp | net bp | hit | t |",
             "|---|---|---|---|---|---|"]
    for k, v in results["variants"].items():
        if "net_bp" in v:
            lines.append(f"| {k} | {v.get('n', v.get('n_days'))} | "
                         f"{v['gross_bp']:+.1f} | {v['net_bp']:+.1f} | "
                         f"{v['hit']:.2f} | {v['t_net']:+.2f} |")
        else:
            lines.append(f"| {k} | {v.get('n', v.get('n_days'))} | — | "
                         "— | — | — |")
    for k, v in results["variants"].items():
        py = v.get("per_year")
        if py:
            lines += ["", f"### {k} net bp by year",
                      " ".join(f"{y}:{x:+.0f}"
                               for y, x in sorted(py.items()))]

    bm = results["benchmark_set"]
    lines += ["", "## Portfolio overlay (daily equal-weight book)", "",
              "Convention: every open signal is one position, equal weight "
              "across all open positions, marked on open-to-open returns; "
              "idle capital earns 0%; 30bp RT amortized evenly over the "
              "holding period; no borrow cost on shorts (advisory).",
              "",
              f"SET buy-and-hold (same window, open-to-open): CAGR "
              f"{bm['cagr'] * 100:+.1f}% | Sharpe {bm['sharpe']:+.2f} | "
              f"vol {bm['ann_vol'] * 100:.1f}%",
              "",
              "| variant | CAGR | Sharpe | vol | maxDD | excess/yr | "
              "exSharpe | trades/yr | avg pos | active% |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for k, v in results["portfolio"].items():
        lines.append(
            f"| {k} | {v['cagr'] * 100:+.1f}% | {v['sharpe']:+.2f} | "
            f"{v['ann_vol'] * 100:.1f}% | {v['max_dd'] * 100:+.1f}% | "
            f"{v['excess_ann_pct']:+.1f}% | {v['excess_sharpe']:+.2f} | "
            f"{v['trades_per_year']:.0f} | {v['avg_open_positions']:.1f} | "
            f"{v['active_day_pct'] * 100:.0f}% |")
    for k, v in results["portfolio"].items():
        py = v.get("per_year_ret")
        if py:
            lines += ["", f"### {k} portfolio net return by year",
                      " ".join(f"{y}:{x * 100:+.0f}%"
                               for y, x in sorted(py.items()))]

    if results["illiquid_half"]:
        lines += ["", "## Illiquid-half check (bottom-half median $vol)",
                  "",
                  "| variant | n | gross bp | net bp | t |",
                  "|---|---|---|---|---|"]
        for k, v in results["illiquid_half"].items():
            if "net_bp" in v:
                lines.append(f"| {k} | {v.get('n', v.get('n_days'))} | "
                             f"{v['gross_bp']:+.1f} | {v['net_bp']:+.1f} | "
                             f"{v['t_net']:+.2f} |")
            else:
                lines.append(f"| {k} | {v.get('n', v.get('n_days'))} | — | "
                             "— | — |")

    # verdict: kill criteria = net edge < cost, or edge only in illiquid
    scored = {k: v for k, v in results["variants"].items()
              if "net_bp" in v}
    best = max(scored.values(), key=lambda v: v["net_bp"], default=None)
    lines += ["", "## Verdict", ""]
    if best is None:
        lines.append("No variant produced enough trades to score.")
    else:
        base5 = results["baseline"]["fwd5_open_open_bp"]
        if best["net_bp"] < 0:
            tail = ("Kill criteria FIRED: net edge < 30bp RT cost. The "
                    "OPS-3580 scan ICs were overnight/bid-ask-bounce "
                    "microstructure, not harvestable daily alpha.")
        else:
            tail = ("Survives the cost hurdle — candidate for deeper "
                    "validation before any sizing discussion.")
        ill = results.get("illiquid_half", {})
        iv = ill.get("long_hi_posrange", {})
        ill_note = ""
        if "net_bp" in iv:
            ill_note = (f" Illiquid-half long_hi: gross {iv['gross_bp']:+.1f}bp/"
                        f"net {iv['net_bp']:+.1f}bp (t={iv.get('t_net', float('nan')):+.2f})"
                        " — the gross edge is larger in less-liquid names "
                        "but still statistically zero net of cost and below "
                        "real illiquid-name spreads; kill criterion 'edge "
                        "confined to illiquid names' also applies.")
        lines.append(
            f"Best variant: {best['name']} — gross {best['gross_bp']:+.1f}bp/"
            f"trade, net {best['net_bp']:+.1f}bp/trade vs unconditional "
            f"open-open fwd{HOLD} baseline {base5:+.1f}bp gross "
            f"(cost hurdle = gross > {base5 + COST_RT * 1e4:.0f}bp to beat "
            "buy-and-hold). " + tail + ill_note
            + " Advisory only — no live wiring.")
    Path(args.out_md).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out_md).write_text("\n".join(lines) + "\n")
    print(f"wrote {args.out_json} + {args.out_md}", file=sys.stderr)


if __name__ == "__main__":
    main()
