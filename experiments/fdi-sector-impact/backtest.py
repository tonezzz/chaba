#!/usr/bin/env python3
"""Generic event-window backtester — pre-positioning rules around
scheduled events (card lab-backtest-harness-preposition).

A RULE is a spec, not code:

    - id: bot_mpc_x_autos_pre
      class: bot_mpc            # event_classes.yml class id (th market)
      basket: autos             # sector_map.yml basket | SET | SET50 |
                                # petrochem_utilities | single ticker
      entry_offset_days: -5     # trading-day offset vs t0, close exec
      exit_offset_days: 5
      direction: long           # long | short | avoid (card
                                # lab-event-window-fade-study)

Direction semantics (fade-study extension, same window geometry):
  long   buy close e, sell close x; earns (e, x] basket returns.
  short  HYPOTHETICAL fade — sell-short close e, buy-to-cover close x.
         Open leg = commission+spread; cover leg = commission+spread+STT
         (spec: STT on buy-back); plus borrow APR prorated over held
         days (--borrow-apr, default 1%/yr — no TH borrow data exists,
         stated assumption). Net = (1-co) - (1+w)(1+cc) - borrow.
  avoid  OVERLAY — always-long basket except flat during (e, x].
         Per-window edge vs buy-and-hold = (1-cs) - (1+w)(1+cb)
         (sell at e close pays sell_frac incl. STT, rebuy at x close
         pays buy_frac). Equity curve zeroes window days and charges
         one sell+buy per MERGED flat stretch; overlapping windows
         merge (e2 <= x1) so no phantom wash trades are charged.
         Benchmark adds basket-buy-and-hold Sharpe/total for the
         risk-adjusted question.

t0 = first SET-index trading day >= event date (same convention as the
CAR engine). Buy at CLOSE of day t0+entry_off, sell at CLOSE of
t0+exit_off; the position earns basket close-to-close returns for days
(entry, exit]. Flat (0% — cash) otherwise.

Baskets: sector_map.yml#th names pass through event_study.build_panels;
EXTRA_BASKETS adds index/synthetic baskets (SET, SET50,
petrochem_utilities = IRPC IVL PTT PTTEP PTTGC TOP BCP — the moc_trade
study's petrochem panel); BASKET_ALIAS maps spec shorthand (food ->
operations, petrochem -> petrochem_utilities). Basket daily return =
equal-weight mean of member LOG returns (event_study convention), a day
counts only when >= ceil(n_members/2) members have a finite return.

Costs (per trade, on notional): buy side = commission+spread, sell side
= commission+spread+STT. Defaults 15+15bps/side + 10bps STT sell
(~0.70% round trip) — conservative for SET large-caps; all
parameterizable. Per-event net = (1+gross)*(1-cb)*(1-cs)-1.

Portfolio metrics per rule on the daily strategy return series
(cash-flat days = 0): total/ann return, maxDD, Sharpe (daily x sqrt
252), per-trade hit rate, n_trades, vs SET50 buy-and-hold benchmark
total/Sharpe/delta. Benchmark = SET50 index (proxy for the liquid
broad-market vehicle; disclosed).

Placebo: per rule, N random anchor trading days get the SAME window
geometry and cost model. Anchors are restricted to windows the basket
can actually score (finite returns) and to the real events' era
(+-60td around first/last event t0); anchors within +-PLACEBO_EXCL
trading days of any same-class event t0 are excluded (non-event pool);
if the pool is too small the exclusion relaxes in two tiers and the
tier is recorded (dense-class fallback per the event_calendar
precedent). Survival: one-sided p_beat = P(placebo boot-mean >= real
mean) < 0.10 AND real mean net > 0 — the spec's "real must beat
placebo" screen; two-sided placebo_p is also recorded (a rule that
significantly UNDERPERFORMS placebo has small placebo_p but does not
survive). The report adds a Bonferroni note over the rule family.

Overlapping windows inside one rule are merged for the equity curve
(no flat gap => no exit+re-entry cost); the per-event P&L table still
scores every event independently (shared days double-counted across
rows — disclosed; our class spacing makes overlaps rare).

Run: .venv/bin/python backtest.py --rules research/backtest_rules_*.yml
     [--placebo 200] [--boot 2000] [--seed 7]
     [--commission-bps 15 --spread-bps 15 --stt-bps 10]
Outputs (data/, gitignored): <prefix>_trades.csv, <prefix>_daily.csv,
<prefix>_placebo.csv, <prefix>_rules.csv, <prefix>_summary.json
"""
import argparse
import json
import math
import os
import sys

import numpy as np
import pandas as pd
import yaml

ROOT = os.path.dirname(os.path.abspath(__file__))
EXP = ROOT
sys.path.insert(0, EXP)
sys.path.insert(0, os.path.join(EXP, "research"))
import event_study as es          # noqa: E402
import event_calendar as ec       # noqa: E402

OUT = os.path.join(EXP, "data")
CLASSES_YML = os.path.join(EXP, "research", "event_classes.yml")

# synthetic/alias baskets not in sector_map.yml#th
EXTRA_BASKETS = {
    "SET": ["SET"],
    "SET50": ["SET50"],
    "petrochem_utilities": ["IRPC", "IVL", "PTT", "PTTEP", "PTTGC",
                            "TOP", "BCP"],
}
BASKET_ALIAS = {"food": "operations", "petrochem": "petrochem_utilities"}
BENCH_TICKER = "SET50"           # benchmark = SET50 buy-and-hold proxy
PLACEBO_EXCL = 20                # trading days around same-class t0s
TRADING_DAYS = 252


def basket_tickers(name, smap_th):
    name = BASKET_ALIAS.get(name, name)
    if name in EXTRA_BASKETS:
        return EXTRA_BASKETS[name]
    if name in smap_th:
        return list(smap_th[name])
    return [name]                 # single-ticker fallback


def build_panels_th():
    """sector_map baskets (es) + EXTRA_BASKETS + benchmark panel.

    Returns (bench_df, panels) where panels[name] = pd.Series of daily
    LOG returns aligned to the SET-index calendar (bench dates)."""
    bench, panels = es.build_panels("th")
    bench = bench.reset_index(drop=True)
    cal = bench["date"]
    needed = {"SET", "SET50", "petrochem_utilities"}
    smap_th = es.SMAP["th"]
    for name in needed:
        tickers = EXTRA_BASKETS[name]
        rets = {}
        for t in tickers:
            s = es.load_px_th(t, cal)
            if s is None or len(s.dropna()) <= 100:
                continue
            r = np.log(s / s.shift(1))
            r.name = t
            rets[t] = r
        if not rets:
            continue
        P = pd.DataFrame(rets)
        min_mem = max(1, int(math.ceil(len(rets) / 2)))
        n_ok = P.notna().sum(axis=1)
        panels[name] = P.mean(axis=1, skipna=True).where(
            n_ok >= min_mem)
    # benchmark panel = SET50 index log returns (same calendar);
    # .values — bench has a RangeIndex, s50 a DatetimeIndex
    s50 = es.load_px_th(BENCH_TICKER, cal)
    bench["bench_ret"] = (np.log(s50 / s50.shift(1)).values
                          if s50 is not None else np.nan)
    return bench, panels


def class_events_th(cls, mkt="th"):
    """Event dicts {date,kind,note} for a class via event_calendar's
    loader (dates + dates_csv + catalog + news merge). `mkt` selects the
    catalog/news files merged in — pass the MARKET the prices are from,
    not cls['market'] (a us class's curated dates can be traded on th
    data, e.g. fomc -> SET transmission)."""
    return [{"date": e["date"], "kind": e.get("kind", "scheduled"),
             "note": e.get("note")} for e in ec.class_events(cls, mkt)]


def window_logret(panel, e_idx, x_idx):
    """Sum of daily log returns over (e_idx, x_idx]; None if any NaN."""
    seg = panel.iloc[e_idx + 1:x_idx + 1]
    if len(seg) != x_idx - e_idx or seg.isna().any():
        return None
    return float(seg.sum())


def trade_pnl(panel, bench_n, e_idx, x_idx, cb, cs, bench_ret=None,
              direction="long", borrow_apr=0.0):
    """One trade: gross window return, costs, net, benchmark window
    return (no cost — SET50 over the same days). Returns dict|None.

    direction=short: hypothetical sell-short/buy-to-cover. Open leg
    costs cb (commission+spread — STT does not apply to the short
    sale per the card spec), cover leg costs cs (commission+spread+STT
    on buy-back), plus borrow_apr prorated over held trading days.
    direction=avoid: edge vs always-long basket for skipping (e, x].
    """
    if e_idx < 0 or x_idx >= bench_n or e_idx >= x_idx:
        return None
    g = window_logret(panel, e_idx, x_idx)
    if g is None:
        return None
    w = float(np.expm1(g))
    borrow = float(borrow_apr * (x_idx - e_idx) / TRADING_DAYS)
    if direction == "long":
        gross = w
        net = float((1.0 + gross) * (1.0 - cb) * (1.0 - cs) - 1.0)
        cost = float(cb + cs - cb * cs)
    elif direction == "short":
        gross = -w
        net = float((1.0 - cb) - (1.0 + w) * (1.0 + cs) - borrow)
        cost = float(cb + cs - cb * cs + borrow)
    elif direction == "avoid":
        gross = w
        net = float((1.0 - cs) - (1.0 + w) * (1.0 + cb))
        cost = float(cs + cb - cs * cb)
    else:
        return None
    out = {"gross": gross, "net": net, "cost_frac": cost,
           "borrow_frac": borrow if direction == "short" else 0.0}
    if bench_ret is not None:
        seg = bench_ret.iloc[e_idx + 1:x_idx + 1]
        if len(seg) == x_idx - e_idx and not seg.isna().any():
            out["bench_gross"] = float(np.expm1(float(seg.sum())))
        else:
            out["bench_gross"] = np.nan
    return out


def _mean_excess(trades):
    xs = [t["net_ret"] - t["bench_gross"] for t in trades
          if isinstance(t.get("bench_gross"), float)
          and not np.isnan(t["bench_gross"])]
    return float(np.mean(xs)) if xs else np.nan


def equity_curve(trades, panel_logret, bench_n):
    """Daily strategy returns: basket simple ret on held days (per active
    trade), buy cost at each entry close, sell cost at each exit close.
    panel_logret holds daily LOG returns (expm1 -> simple)."""
    r = np.zeros(bench_n)
    for t in trades:
        e, x = t["e_idx"], t["x_idx"]
        for d in range(e + 1, x + 1):
            v = panel_logret.iloc[d]
            if not (isinstance(v, float) and np.isnan(v)):
                r[d] += float(np.expm1(v))
        r[e] -= t["cb"]
        r[x] -= t["cs"]
    return r


def equity_curve_signed(trades, panel_logret, bench_n, sign,
                        borrow_apr=0.0):
    """Like equity_curve but position sign-flipped (short: sign=-1) and
    borrow accrued daily on held days. Costs come from each trade's
    stored cb/cs (direction-mapped at trade_pnl time)."""
    r = np.zeros(bench_n)
    for t in trades:
        e, x = t["e_idx"], t["x_idx"]
        for d in range(e + 1, x + 1):
            v = panel_logret.iloc[d]
            if not (isinstance(v, float) and np.isnan(v)):
                r[d] += sign * float(np.expm1(v))
            if borrow_apr:
                r[d] -= borrow_apr / TRADING_DAYS
        r[e] -= t["cb"]
        r[x] -= t["cs"]
    return r


def merge_flat_intervals(intervals):
    """Merge (e, x] flat-day intervals. w2 flat days = (e2, x2]; they
    connect to w1's (e1, x1] iff e2 <= x1 (contiguous or overlapping) —
    e2 == x1+1 leaves day x1+1 invested and must NOT merge."""
    out = []
    for e, x in sorted(intervals):
        if out and e <= out[-1][1]:
            out[-1][1] = max(out[-1][1], x)
        else:
            out.append([e, x])
    return out


def avoid_equity_curve(intervals, panel_logret, bench_n, cs, cb):
    """Always-long basket minus flat (e, x] stretches. Flat days earn
    0; each merged stretch pays one sell (cs) at its first e close and
    one buy (cb) at its last x close. NaN basket days contribute 0
    (same convention as equity_curve)."""
    r = np.zeros(bench_n)
    flat = np.zeros(bench_n, dtype=bool)
    for e, x in merge_flat_intervals(intervals):
        flat[e + 1:x + 1] = True
        r[e] -= cs
        r[x] -= cb
    for d in range(bench_n):
        if flat[d]:
            continue
        v = panel_logret.iloc[d]
        if isinstance(v, float) and not np.isnan(v):
            r[d] += float(np.expm1(v))
    return r, flat


def basket_bh_stats(panel_logret, bench_r, bench_n):
    """Always-long basket buy-and-hold stats (no costs — it is the
    reference vehicle for the avoid overlay)."""
    r = np.zeros(bench_n)
    for d in range(bench_n):
        v = panel_logret.iloc[d]
        if isinstance(v, float) and not np.isnan(v):
            r[d] = float(np.expm1(v))
    return perf_stats(r, bench_r, None)


def perf_stats(r, bench_r, dates):
    r = np.asarray(r, dtype=float)
    eq = np.cumprod(1.0 + r)
    n = len(r)
    total = float(eq[-1] - 1.0) if n else np.nan
    ann = float((1.0 + total) ** (TRADING_DAYS / n) - 1.0) \
        if n and total > -1 else np.nan
    peak = np.maximum.accumulate(eq)
    maxdd = float(np.max(1.0 - eq / peak)) if n else np.nan
    sd = float(np.std(r, ddof=1)) if n > 2 else np.nan
    sharpe = float(np.mean(r) / sd * math.sqrt(TRADING_DAYS)) \
        if sd and not np.isnan(sd) and sd > 0 else np.nan
    beq = np.cumprod(1.0 + np.nan_to_num(bench_r))
    btot = float(beq[-1] - 1.0)
    bann = float((1.0 + btot) ** (TRADING_DAYS / n) - 1.0) \
        if btot > -1 else np.nan
    br = np.nan_to_num(bench_r)
    bsd = float(np.std(br, ddof=1))
    bsharpe = float(np.mean(br) / bsd * math.sqrt(TRADING_DAYS)) \
        if bsd > 0 else np.nan
    bpeak = np.maximum.accumulate(beq)
    bmaxdd = float(np.max(1.0 - beq / bpeak))
    return {"total_ret": total, "ann_ret": ann, "maxdd": maxdd,
            "sharpe": sharpe, "bench_total_ret": btot,
            "bench_ann_ret": bann, "bench_sharpe": bsharpe,
            "bench_maxdd": bmaxdd,
            "delta_total": float(total - btot) if n else np.nan,
            "delta_sharpe": (float(sharpe - bsharpe)
                             if sharpe == sharpe and bsharpe == bsharpe
                             else np.nan)}


def run_rule(rule, cls, mkt, panel, bench, t0is, cb, cs,
             rng, args):
    """Score one rule: real trades + placebo pool + metrics."""
    bench_n = len(bench)
    bench_dates = bench["date"].values
    entry_off = int(rule["entry_offset_days"])
    exit_off = int(rule["exit_offset_days"])
    direction = rule.get("direction", "long")
    if direction not in ("long", "short", "avoid"):
        return {"rule_id": rule["id"], "error":
                f"direction={direction} unsupported "
                "(long|short|avoid)"}, [], []
    borrow_apr = float(getattr(args, "borrow_apr", 0.0))

    trades, skipped = [], []
    for ev in class_events_th(cls, mkt):
        if ev["kind"] != "scheduled":
            # unscheduled events can't be pre-positioned (lookahead) —
            # they still sit in the placebo exclusion set via t0is
            skipped.append({"event_date": ev["date"],
                            "why": "unscheduled-kind"})
            continue
        t0i = ec.t0_index(bench_dates, ev["date"])
        if t0i is None:
            skipped.append({"event_date": ev["date"],
                            "why": "beyond-data"})
            continue
        e_idx, x_idx = t0i + entry_off, t0i + exit_off
        pnl = trade_pnl(panel, bench_n, e_idx, x_idx, cb, cs,
                        bench["bench_ret"], direction=direction,
                        borrow_apr=borrow_apr)
        if pnl is None:
            skipped.append({"event_date": ev["date"],
                            "why": "window-edge-or-nan"})
            continue
        trades.append({
            "rule_id": rule["id"], "class": cls["id"],
            "basket": rule["basket"], "event_date": ev["date"],
            "kind": ev["kind"], "note": ev.get("note"),
            "t0_date": str(pd.Timestamp(bench_dates[t0i]).date()),
            "entry_date": str(pd.Timestamp(bench_dates[e_idx]).date()),
            "exit_date": str(pd.Timestamp(bench_dates[x_idx]).date()),
            "e_idx": e_idx, "x_idx": x_idx,
            "gross_ret": pnl["gross"], "cost_frac": pnl["cost_frac"],
            "borrow_frac": pnl.get("borrow_frac", 0.0),
            "net_ret": pnl["net"], "bench_gross": pnl.get("bench_gross"),
            "cb": cb, "cs": cs})

    # ---- placebo anchors --------------------------------------------
    lo_i = max(0, -entry_off)               # e'=i+entry_off >= 0
    hi_i = bench_n - 1 - exit_off           # x'=i+exit_off <= n-1
    # pre-filter anchors to windows the basket can actually score —
    # otherwise early-history NaN windows silently shrink the pool
    # (e.g. electronics members listed ~2017 -> ~30% of draws die)
    span = exit_off - entry_off
    fwd_ok = (~panel.isna()).astype(np.int8)
    # rolling count of finite days in (i+entry, i+exit] must == span
    c = np.concatenate([[0], np.cumsum(fwd_ok.values)])
    # era-match: anchors restricted to the real events' t0 span (+-60td
    # buffer) — "random non-event dates" means the same market era the
    # strategy actually trades, not 1975-85 SET microstructure
    era_lo = max(lo_i, (t0is[0] - 60) if t0is else lo_i)
    era_hi = min(hi_i, (t0is[-1] + 60) if t0is else hi_i)
    base_valid = []
    for i in range(era_lo, era_hi + 1):
        a, b = i + entry_off + 1, i + exit_off + 1
        if c[b] - c[a] == span:
            base_valid.append(i)
    plac_pnls, plac_rows = [], []
    excl_used = None
    for excl in (PLACEBO_EXCL, 10, 0):
        if excl:
            valid = [i for i in base_valid
                     if all(abs(i - t) > excl for t in t0is)]
        else:
            valid = list(base_valid)
        if len(valid) >= min(args.placebo, 50) or excl == 0:
            excl_used = excl
            break
    k = min(args.placebo, len(valid))
    if k > 0:
        pick = (rng.choice(valid, size=k, replace=False)
                if len(valid) >= k else
                rng.choice(valid, size=k, replace=True))
        for i in pick:
            i = int(i)
            e_idx, x_idx = i + entry_off, i + exit_off
            pnl = trade_pnl(panel, bench_n, e_idx, x_idx, cb, cs,
                            bench["bench_ret"], direction=direction,
                            borrow_apr=borrow_apr)
            if pnl is None:
                continue
            plac_pnls.append(pnl["net"])
            plac_rows.append({"rule_id": rule["id"],
                              "anchor_date": str(pd.Timestamp(
                                  bench_dates[i]).date()),
                              "pnl": pnl["net"],
                              "bench_gross": pnl.get("bench_gross")})

    # ---- metrics ------------------------------------------------------
    real_nets = [t["net_ret"] for t in trades]
    flat_share = np.nan
    if direction == "long":
        r = equity_curve(trades, panel, bench_n)
    elif direction == "short":
        r = equity_curve_signed(trades, panel, bench_n, -1,
                                borrow_apr=borrow_apr)
    else:  # avoid — merged flat stretches, basket-BH is the benchmark
        intervals = [(t["e_idx"], t["x_idx"]) for t in trades]
        r, flat = avoid_equity_curve(intervals, panel, bench_n,
                                     cs, cb)
        flat_share = float(flat.mean())
    stats = perf_stats(r, bench["bench_ret"].values, bench["date"])
    if direction == "avoid":
        bh = basket_bh_stats(panel, bench["bench_ret"].values, bench_n)
        stats.update({
            "basket_bh_total_ret": bh["total_ret"],
            "basket_bh_ann_ret": bh["ann_ret"],
            "basket_bh_sharpe": bh["sharpe"],
            "basket_bh_maxdd": bh["maxdd"],
            "delta_sharpe_vs_bh": (stats["sharpe"] - bh["sharpe"]
                                   if stats["sharpe"] == stats["sharpe"]
                                   and bh["sharpe"] == bh["sharpe"]
                                   else np.nan),
            "flat_day_share": flat_share,
            "n_merged_windows": len(merge_flat_intervals(
                [(t["e_idx"], t["x_idx"]) for t in trades]))})
    p_val, rm, pm = ec.bootstrap_p(real_nets, plac_pnls,
                                 args.boot, rng) \
        if len(real_nets) >= 2 and len(plac_pnls) >= 10 else (None,
            (float(np.mean(real_nets)) if real_nets else None),
            (float(np.mean(plac_pnls)) if plac_pnls else None))
    # one-sided "beat placebo": P(bootstrap plac-mean >= real mean) —
    # small means the real windows are unusually GOOD, not just
    # unusual (a significantly-UNDERPERFORMING rule must not survive)
    p_beat = None
    if len(real_nets) >= 2 and len(plac_pnls) >= 10 and rm is not None:
        pv = np.asarray(plac_pnls)
        idx = rng.integers(0, len(pv), size=(args.boot, len(real_nets)))
        p_beat = float((pv[idx].mean(axis=1) >= rm).mean())
    stats.update({
        "rule_id": rule["id"], "class": cls["id"],
        "basket": rule["basket"],
        "entry_offset_days": entry_off, "exit_offset_days": exit_off,
        "direction": direction,
        "n_class_events": len(trades) + len(skipped),
        "n_trades": len(trades), "n_skipped": len(skipped),
        "mean_net_per_trade": rm, "placebo_mean_per_trade": pm,
        "hit_rate": float(np.mean([t["net_ret"] > 0 for t in trades]))
        if trades else np.nan,
        # excess vs SET50 over the SAME windows (per-trade, net of our
        # costs but gross of benchmark's — benchmarks aren't traded)
        "mean_excess_vs_bench": _mean_excess(trades),
        "placebo_n": len(plac_pnls), "placebo_excl_td": excl_used,
        "placebo_p": p_val, "placebo_p_beat": p_beat,
        "beats_placebo_mean": bool(rm is not None and pm is not None
                                   and rm > pm),
        "survives": bool(p_beat is not None and p_beat < 0.10
                         and (rm or 0) > 0)})
    daily = pd.DataFrame({
        "rule_id": rule["id"],
        "date": bench["date"].values,
        "strat_ret": r,
        "basket_logret": panel.values,
        "bench_ret": bench["bench_ret"].values})
    return stats, trades, plac_rows, daily, skipped


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rules", required=True,
                    help="YAML rule batch (list of rule specs)")
    ap.add_argument("--placebo", type=int, default=200,
                    help="random non-event anchors per rule")
    ap.add_argument("--boot", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--commission-bps", type=float, default=15.0)
    ap.add_argument("--spread-bps", type=float, default=15.0)
    ap.add_argument("--stt-bps", type=float, default=10.0,
                    help="sell-side SET securities transaction tax")
    ap.add_argument("--borrow-apr", type=float, default=0.01,
                    help="assumed annual borrow cost for direction=short "
                         "(no TH borrow data — stated assumption), "
                         "prorated over held trading days")
    ap.add_argument("--classes", default=None,
                    help="comma-separated class-id filter")
    ap.add_argument("--out", default="backtest",
                    help="output file prefix under data/")
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)

    cb = (args.commission_bps + args.spread_bps) / 1e4
    cs = (args.commission_bps + args.spread_bps + args.stt_bps) / 1e4

    spec = yaml.safe_load(open(CLASSES_YML))
    classes = {c["id"]: c for c in spec["classes"]}
    rules = yaml.safe_load(open(args.rules))
    if args.classes:
        want = set(args.classes.split(","))
        rules = [r for r in rules if r["class"] in want]

    print("building TH panels ...", flush=True)
    bench, panels = build_panels_th()
    bench_n = len(bench)
    bench_dates = bench["date"].values
    print(f"bench rows={bench_n} "
          f"{bench['date'].iloc[0].date()}..{bench['date'].iloc[-1].date()} "
          f"panels={sorted(panels)}", flush=True)

    smap_th = es.SMAP["th"]
    os.makedirs(OUT, exist_ok=True)
    all_stats, all_trades, all_plac, all_daily = [], [], [], []
    all_skips = {}

    for rule in rules:
        cls = classes.get(rule["class"])
        mkt = rule.get("market") or (cls or {}).get("market")
        if cls is None or mkt != "th":
            all_stats.append({"rule_id": rule["id"],
                              "error": "unknown/non-th class "
                                       + str(rule["class"])})
            continue
        bname = BASKET_ALIAS.get(rule["basket"], rule["basket"])
        if bname in panels:
            panel = panels[bname]
        else:
            # custom/single-ticker basket not pre-built
            tickers = basket_tickers(rule["basket"], smap_th)
            rets = {}
            for t in tickers:
                s = es.load_px_th(t, bench["date"])
                if s is None or len(s.dropna()) <= 100:
                    continue
                rr = np.log(s / s.shift(1))
                rr.name = t
                rets[t] = rr
            panel = None
            if rets:
                P = pd.DataFrame(rets)
                min_mem = max(1, int(math.ceil(len(rets) / 2)))
                n_ok = P.notna().sum(axis=1)
                panel = P.mean(axis=1, skipna=True).where(
                    n_ok >= min_mem)
        if panel is None:
            all_stats.append({"rule_id": rule["id"],
                              "error": "no panel for basket "
                                       + str(rule["basket"])})
            continue
        panel = panel.reset_index(drop=True)
        # class event t0s (for placebo exclusion) — resolve once per class
        evs = class_events_th(cls, mkt)
        t0is = sorted({t for t in
                       (ec.t0_index(bench_dates, e["date"]) for e in evs)
                       if t is not None})
        stats, trades, plac, daily, skipped = run_rule(
            rule, cls, mkt, panel, bench, t0is, cb, cs, rng, args)
        all_stats.append(stats)
        all_trades += trades
        all_plac += plac
        all_daily.append(daily)
        all_skips[rule["id"]] = skipped
        print(f"[{rule['id']:>42s}] n={stats.get('n_trades', 0):3d} "
              f"net/trade={stats.get('mean_net_per_trade') or 0:+.3%} "
              f"plac={stats.get('placebo_mean_per_trade') or 0:+.3%} "
              f"p={stats.get('placebo_p')} "
              f"survives={stats.get('survives')}", flush=True)

    stats_df = pd.DataFrame(all_stats)
    trades_df = pd.DataFrame(all_trades)
    plac_df = pd.DataFrame(all_plac)
    daily_df = (pd.concat(all_daily, ignore_index=True)
                if all_daily else pd.DataFrame())
    stats_df.to_csv(os.path.join(OUT, f"{args.out}_rules.csv"),
                    index=False)
    trades_df.to_csv(os.path.join(OUT, f"{args.out}_trades.csv"),
                     index=False)
    plac_df.to_csv(os.path.join(OUT, f"{args.out}_placebo.csv"),
                   index=False)
    daily_df.to_csv(os.path.join(OUT, f"{args.out}_daily.csv"),
                    index=False)
    summ = {"generated": str(pd.Timestamp.now()), "rules_file":
            args.rules, "n_rules": len(rules), "placebo_n": args.placebo,
            "seed": args.seed, "cost_model": {
                "commission_bps": args.commission_bps,
                "spread_bps": args.spread_bps,
                "stt_bps": args.stt_bps,
                "buy_frac": cb, "sell_frac": cs,
                "borrow_apr": args.borrow_apr,
                "directions": "long|short(hypothetical, STT on "
                              "buy-back + borrow)|avoid(overlay, "
                              "flat in window)"},
            "bench": BENCH_TICKER,
            "n_survive": int(stats_df.survives.sum())
            if "survives" in stats_df else 0,
            "rules": all_stats}
    json.dump(summ, open(os.path.join(OUT, f"{args.out}_summary.json"),
                         "w"), indent=1, default=str)
    print(f"\nwrote {OUT}/{args.out}_*. "
          f"survivors={summ['n_survive']}/{len(rules)}")


if __name__ == "__main__":
    main()
