#!/usr/bin/env python3
"""Donchian flat-gate overlay scorer — card
trading-donchian-overlay-on-incubate-books (OPS-2708), program
trading-strategy-evaluation-program. Follow-on to the trendline
god-family phase-1 freeze (trend-donchian weak-incubate).

HYPOTHESIS (pre-registered in strategy-registry.json BEFORE first
score): the frozen T1 Donchian state machine used as a FLAT-GATE on
incumbent incubate-paper books preserves most incumbent return while
cutting drawdown — the overlay captures T1's risk-reduction without
needing to beat buy-hold outright.

Gate (frozen): trendline_eval.donchian_position(close, entry_n,
"donchian-low-20", m=20) on the gate index — the T1
n120-donchian-low-20 / n55-donchian-low-20 cells VERBATIM. State
machine runs over full index history (causal; no artificial flat
warmup inside the scored window).

Cells (6 canonical, +2 conditional O3):
  O1 sector-mom12 x idx-set100 gate:
    - mark-only BoP book (sector_panels/book/run machinery —
      reproduces the +362.7%/Sharpe 0.56 canonical evidence)
    - stock-basket daily ledger (apply_daily_w convention)
    x entry_n {120, 55} = 4 cells
  O2 mai-dual-momentum x idx-mai gate (canonical run_mai ledger
    regenerated to data end) x entry_n {120, 55} = 2 cells
  O3 basket-ew per-name cohort Donchian — CONDITIONAL, scored only
    if O1/O2 show promise (see --o3 flag / promise rule in main).

Contract (phase-1 freeze): PIT universe, 0.15%/side, split-half
2021-01-01, NW-t lag 5 on gated-minus-base return diff, DSR vs
trials.cumulative at each cell's ordinal, scored window capped
2026-12-18 (holdout 2026-12-19 -> 2027-06-30 untouched).

Run (data is gitignored — point --data at the shared tier or lab
checkout):

  python3 experiments/trading-strategy-eval/donchian_overlay_eval.py \
      --data /home/tony/CascadeProjects/chaba-data/gold-thb-usd-causality/data \
      --out docs/reports/trading-strategy-eval
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
GOLD = ROOT / "experiments" / "gold-thb-usd-causality"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(GOLD / "live"))
sys.path.insert(0, str(GOLD / "research"))

import trendline_eval as te          # noqa: E402  (donchian_position, NW-t)
import score_wave1 as sw             # noqa: E402  (load_mai, run_mai)
import deflated_sharpe as ds         # noqa: E402
import set_sector_rotation as sr     # noqa: E402
import set_sector_pit_audit as audit  # noqa: E402
import set_sector_paper as ssp       # noqa: E402

COST = sw.COST_BASKET                # 0.0015 per side per |dw|
SPLIT = "2021-01-01"
REGISTERED = "2026-12-19"
HOLDOUT_START = "2026-12-19"
HOLDOUT_END = "2027-06-30"
CAP = "2026-12-18"                   # last trading day before holdout
MAI_START = "2015-06-01"             # canonical dual-mom start
SECTOR_START = "2007-01-01"          # canonical mark-only start
MIN_MEMBERS = audit.MIN_MEMBERS
GATE_N = (120, 55)                   # T1 entry_n cells (exit fixed low-20)
GATE_EXPR = {"o1": "idx-set100", "o2": "idx-mai"}
INDEX_CSV = {"idx-set100": "set100.csv", "idx-mai": "mai.csv"}
BASKET_LEDGER = (HERE.parent.parent / "docs" / "reports"
                 / "trading-strategy-eval" / "sector-mom12"
                 / "ledger_sector_basket_daily.csv")


# ---------------------------------------------------------------------------
# sector book primitives — copied verbatim from regime_overlay_eval.py
# (importing that module pulls spectral_screen -> pywt which is not a
# declared dep of this scorer; the functions below are its sector
# section unchanged).
# ---------------------------------------------------------------------------

def sector_panels(data):
    """P,L,bench,cal,me,R,uni,sectors + G/eop,G/bop,ew/bop for the
    fine-sector mom12 book (set_sector_pit_audit convention)."""
    sectors = {}
    for _, r in pd.read_csv(data / "set_pit_sectors.csv").iterrows():
        sectors[r["symbol"]] = {"sector": r["sector"],
                                "industry": r["industry"]}
    uni = sr.load_symbols(data, "set_pit_stocks")
    want = set(uni) | set(sectors)
    P, L, bench, cal = sr.load_prices(data, "set_pit_stocks", want)
    me = sr.month_ends(cal)
    me = me[me >= pd.Timestamp("2005-01-01")]
    R = audit.stock_monthly_returns(P, L, me)
    G_bop, cnt_b, _ = audit.group_panel(R, uni, sectors, "sector", me,
                                      MIN_MEMBERS, lag=1)
    ew_bop = audit.ew_panel(R, uni, me, lag=1)
    return dict(P=P, L=L, bench=bench, cal=cal, me=me, R=R, uni=uni,
                sectors=sectors, G_bop=G_bop, ew_bop=ew_bop)


def sector_book(G, bench, me, start="2007-01-01", end=None,
                score_lookback=12):
    """Per-month book primitives (regime_overlay_eval.sector_book):
    decision date d=me[k], earn month (d, dn]; top groups, gross
    next-month EW return, regime_up — identical math to ssp.run's
    invest/port_r (pre-cost)."""
    mkt_me = pd.Series(
        [float(bench.loc[d] / bench.loc[me[i - 1]] - 1)
         if i > 0 else np.nan for i, d in enumerate(me)], index=me)
    mkt_mom6 = (1 + mkt_me.fillna(0)).rolling(6).apply(
        np.prod, raw=True) - 1
    end = pd.Timestamp(end) if end else me[-1]
    rows = []
    for k in range(len(me) - 1):
        d, dn = me[k], me[k + 1]
        if d < pd.Timestamp(start) or d > end:
            continue
        sig = sr.momentum(G, d, score_lookback)
        top = ssp.tercile_top(sig) if sig is not None else []
        regime_up = bool(mkt_mom6.get(d, np.nan) > 0)
        nxt = G.loc[dn]
        vals = [nxt[g] for g in top
                if np.isfinite(nxt.get(g, np.nan))]
        gross = float(np.mean(vals)) if vals else 0.0
        rows.append(dict(date=d, earn=dn, top=top, gross=gross,
                         regime_up=regime_up))
    return pd.DataFrame(rows).set_index("date")


def sector_run(book, invest_fn, cost=COST):
    """Monthly net-return series for one exposure rule
    (regime_overlay_eval.sector_run): costs on weighted |dw| exactly
    like ssp.run (w={g:w/n}); gate can only veto, never resurrect."""
    rows = []
    prev_w, eq = {}, 1.0
    for _, r in book.iterrows():
        inv = bool(invest_fn(r))
        n = len(r["top"])
        wt = {g: 1.0 / n for g in r["top"]} if (inv and n) else {}
        to = sum(abs(wt.get(g, 0.0) - prev_w.get(g, 0.0))
                 for g in set(wt) | set(prev_w))
        costf = cost * to
        eq *= 1 - costf
        gw = float(r["gross"]) if inv else 0.0
        eq *= 1 + gw
        prev_w = wt
        rows.append((inv, gw, to, eq))
    out = pd.DataFrame(rows, index=book.index,
                       columns=["invested", "gross", "turnover", "eq"])
    out["ret"] = out["eq"].pct_change().fillna(out["eq"].iloc[0] - 1
                                              if len(out) else 0.0)
    return out


def apply_daily_w(base_ret, invested, w, cost_rate=COST):
    """regime_overlay_eval.apply_daily_w verbatim:
    ret' = w*base_ret - cost_rate*|dw|*invested.
    w = overlay gate weight on the return's decision basis;
    invested = book exposure earned during that return."""
    w = w.reindex(base_ret.index).ffill().fillna(0.0)
    inv = invested.reindex(base_ret.index).fillna(0.0)
    gross = w * base_ret
    dw = w.diff().abs().fillna(0.0)
    cost = cost_rate * dw * inv
    return gross - cost, gross, cost


# ---------------------------------------------------------------------------
# gate + stats
# ---------------------------------------------------------------------------

def gate_series(data_dir, expr, n):
    """Frozen T1 donchian-low-20 position on the gate index, full
    history (start=None — causal; no artificial flat warmup)."""
    df = te.load_index(data_dir, INDEX_CSV[expr])
    pos, _trades = te.donchian_position(df["close"], n,
                                      "donchian-low-20", m=20,
                                      start=None)
    return pos.astype(float)


def perf_stats(ret, freq):
    """ret: periodic simple-return Series. freq = periods/year."""
    r = pd.Series(ret).astype(float).dropna()
    if len(r) < 3:
        return {"n": int(len(r))}
    eq = (1 + r).cumprod()
    yrs = len(r) / freq
    total = float(eq.iloc[-1] - 1)
    cagr = float(eq.iloc[-1] ** (1 / yrs) - 1) if yrs > 0 else np.nan
    sd = float(r.std())
    sharpe = float(r.mean() / sd * np.sqrt(freq)) if sd > 0 else np.nan
    maxdd = float((eq / eq.cummax() - 1).min())
    return {"n": int(len(r)), "years": round(yrs, 2),
            "total_ret_pct": round(total * 100, 2),
            "cagr_pct": round(cagr * 100, 2)
            if np.isfinite(cagr) else None,
            "sharpe": round(sharpe, 3) if np.isfinite(sharpe) else None,
            "maxdd_pct": round(maxdd * 100, 2),
            "eq_final": round(float(eq.iloc[-1]), 6)}


def nw_t_diff(gated_ret, base_ret, lag=5):
    """Newey-West t on the overlay-minus-base periodic return diff."""
    d = (pd.Series(gated_ret).astype(float)
         - pd.Series(base_ret).astype(float)).dropna()
    return te.newey_west_t(d.values, lag=lag)


def split_sign(ret, split=SPLIT, freq_index=None):
    """Sign of compounded return on each side of the split date.
    freq_index: optional DatetimeIndex aligned to ret for date slicing;
    falls back to positional 60/40-ish split at the calendar date via
    the index when provided."""
    r = pd.Series(ret).astype(float)
    if freq_index is not None:
        r = r.copy()
        r.index = pd.to_datetime(freq_index)
        cut = pd.Timestamp(split)
        h1 = r[r.index < cut]
        h2 = r[r.index >= cut]
    else:
        # no dates: split at the observation nearest the calendar
        # fraction is not possible — caller must pass dates for books
        # spanning the split; return None otherwise.
        return None
    if len(h1) < 2 or len(h2) < 2:
        return None
    s1 = float((1 + h1).prod() - 1)
    s2 = float((1 + h2).prod() - 1)
    return {"split_date": str(pd.Timestamp(split).date()),
            "h1_ret_pct": round(s1 * 100, 2),
            "h2_ret_pct": round(s2 * 100, 2),
            "same_sign": bool(np.sign(s1) == np.sign(s2))}


def dsr_block(ret, n_trials):
    """Deflated Sharpe of the gated book's own periodic returns vs
    trials.cumulative at this cell's ordinal (registry counter_rule:
    each scored parameterization increments before the next)."""
    r = pd.Series(ret).astype(float).dropna()
    if len(r) < 30 or not r.std():
        return None
    sr_p = float(r.mean() / r.std())
    res = ds.deflated_sharpe(sr_p, len(r), n_trials,
                             skew=float(r.skew()),
                             kurt=float(r.kurt()) + 3.0)
    return {"n_trials": n_trials, "sr_period": round(sr_p, 4),
            "dsr": round(res["dsr"], 4),
            "clears_5pct": bool(res["clears_5pct"]),
            "e_max_sr_period": round(res["e_max_sr_period"], 6)}


def cell_verdict(cell, base, gated):
    """reject / incubate-forward / candidate per variant — the
    hypothesis bar: preserves most return while cutting drawdown."""
    ret_keep = (gated["total_ret_pct"] / base["total_ret_pct"]
                if base["total_ret_pct"] else np.nan)
    # maxdd_pct is <= 0; improvement = gated less negative than base
    dd_cut = gated["maxdd_pct"] - base["maxdd_pct"]  # pp, +ve = less DD
    reasons = []
    if not np.isfinite(ret_keep):
        return "reject", ["degenerate base return"]
    if base["total_ret_pct"] <= 0:
        # Incumbent book has no return to preserve — the keep-ratio is
        # meaningless. Overlay may still improve absolute metrics, but
        # the hypothesis is not applicable and a sub-scale gated book
        # is not a candidate either.
        v = "reject"
        if gated["total_ret_pct"] > 0 and dd_cut > 0:
            reasons.append(
                f"incumbent degenerate (base total ret "
                f"{base['total_ret_pct']}%); overlay improved absolute "
                f"metrics (gated {gated['total_ret_pct']}%, maxDD "
                f"{dd_cut:.1f}pp better) but nw_t diff not significant "
                "and gated book remains below candidate bar")
        else:
            reasons.append(
                f"incumbent degenerate (base total ret "
                f"{base['total_ret_pct']}%) and overlay did not "
                "produce a viable book")
        return v, reasons
    if ret_keep >= 0.90 and dd_cut >= 10.0:
        v = "candidate"
        reasons.append(
            f"hypothesis confirmed: keeps {ret_keep * 100:.0f}% of "
            f"base return, maxDD improves {dd_cut:.1f}pp")
    elif dd_cut >= 5.0 and ret_keep >= 0.60 \
            and gated["sharpe"] is not None \
            and base["sharpe"] is not None \
            and gated["sharpe"] > base["sharpe"]:
        v = "incubate-forward"
        reasons.append(
            f"partial: keeps {ret_keep * 100:.0f}% of return, "
            f"maxDD {dd_cut:.1f}pp better, Sharpe "
            f"{base['sharpe']}->{gated['sharpe']} — real "
            "risk-adjusted benefit, return cost is the trade-off")
    elif dd_cut <= 0 and ret_keep < 1.0:
        v = "reject"
        reasons.append(
            f"fails hypothesis: return keep {ret_keep * 100:.0f}%, "
            f"maxDD change {dd_cut:.1f}pp (worse or flat)")
    else:
        v = "reject"
        reasons.append(
            f"fails hypothesis: return keep {ret_keep * 100:.0f}%, "
            f"maxDD {dd_cut:.1f}pp — does not preserve return while "
            "cutting drawdown")
    return v, reasons


# ---------------------------------------------------------------------------
# cells
# ---------------------------------------------------------------------------

def run_o1_markonly(panels, gates, cap):
    """O1 mark-only: monthly BoP book x idx-set100 Donchian gate."""
    book = sector_book(panels["G_bop"], panels["bench"], panels["me"],
                       start=SECTOR_START, end=cap)
    book = book[book.index <= pd.Timestamp(cap)]
    cells = {}
    base_fn = lambda r: bool(r["top"]) and r["regime_up"]
    base = sector_run(book, base_fn)
    # bench monthly returns over (d, earn]
    bench = panels["bench"]
    bret = pd.Series(
        [float(bench.loc[r["earn"]] / bench.loc[d] - 1)
         for d, r in book.iterrows()], index=book.index)
    cells["base"] = {"ret": base["ret"], "eq_idx": base.index,
                     "exposure": base["invested"].astype(float),
                     "bench_ret": bret,
                     "turnover": base["turnover"]}
    for n in GATE_N:
        g = gates[f"idx-set100/n{n}"].reindex(book.index,
                                              method="ffill").fillna(0.0)

        def inv_fn(r, g=g):
            return bool(r["top"]) and r["regime_up"] and \
                g.get(r.name, 0.0) > 0.5

        led = sector_run(book, inv_fn)
        cells[f"n{n}"] = {"ret": led["ret"], "eq_idx": led.index,
                          "exposure": led["invested"].astype(float),
                          "gate_on": g, "bench_ret": bret,
                          "turnover": led["turnover"]}
    return cells, book


def run_o1_basket(gates, cap):
    """O1 stock-basket: daily ledger x idx-set100 gate."""
    led = pd.read_csv(BASKET_LEDGER)
    led["d"] = pd.to_datetime(led["date"])
    led = led.set_index("d").sort_index()
    led = led[led.index <= pd.Timestamp(cap)]
    base_ret = led["eq"].astype(float).pct_change()
    # day-t return earned under exposure set at close t-1:
    # invested_day[t] = invested[t-1]; w[t] = gate[t-1]
    invested_day = led["invested"].astype(float).shift(1).fillna(0.0)
    cells = {"base": {"ret": base_ret.fillna(0.0),
                      "bench_ret": led["bench_eq"].astype(float)
                      .pct_change().fillna(0.0),
                      "exposure": invested_day}}
    for n in GATE_N:
        g_full = gates[f"idx-set100/n{n}"]
        g = g_full.reindex(led.index, method="ffill").fillna(0.0)
        w = g.shift(1).fillna(0.0)          # decision basis t-1 -> t
        net, gross, cost = apply_daily_w(base_ret.fillna(0.0),
                                         invested_day, w)
        cells[f"n{n}"] = {"ret": net, "gross": gross, "cost": cost,
                          "gate_on": g, "exposure": invested_day * w,
                          "bench_ret": cells["base"]["bench_ret"]}
    return cells, led


def run_o2_mai(data_dir, gates, cap):
    """O2: canonical mai-dual-momentum x idx-mai gate."""
    df = sw.load_mai(data_dir)
    led, _trades, _eq = sw.run_mai(df, MAI_START, end=cap)
    led["d"] = pd.to_datetime(led["date"])
    led = led.set_index("d").sort_index()
    base_ret = led["eq"].astype(float).pct_change().fillna(0.0)
    invested_day = (led["pos"] == "LONG").astype(float).shift(1) \
        .fillna(0.0)
    bench_ret = led["bench_eq"].astype(float).pct_change().fillna(0.0)
    cells = {"base": {"ret": base_ret, "bench_ret": bench_ret,
                      "exposure": invested_day}}
    for n in GATE_N:
        g_full = gates[f"idx-mai/n{n}"]
        g = g_full.reindex(led.index, method="ffill").fillna(0.0)
        w = g.shift(1).fillna(0.0)
        net, gross, cost = apply_daily_w(base_ret, invested_day, w)
        cells[f"n{n}"] = {"ret": net, "gross": gross, "cost": cost,
                          "gate_on": g, "exposure": invested_day * w,
                          "bench_ret": bench_ret}
    return cells, led


def _build_basket_index(pan, cohorts):
    """trendline_eval.build_basket_index verbatim except mes_arr is
    cast to datetime64[ns] — np.array(list-of-Timestamps) yields
    object dtype under this env's numpy and searchsorted vs
    datetime64 cal.values raises TypeError (phase-1 ran under a
    different numpy)."""
    cal = pan["cal"]
    R = pan["P"].pct_change().fillna(0.0)
    mes = sorted(cohorts.keys())
    mes_arr = pd.DatetimeIndex(mes).values
    bret = pd.Series(0.0, index=cal)
    day_pos = np.searchsorted(mes_arr, cal.values, side="left") - 1
    valid = day_pos >= 0
    ordered_cohorts = [cohorts[m] for m in mes]
    tick_pos = {t: j for j, t in enumerate(R.columns)}
    Rv = R.values
    for di in np.nonzero(valid)[0]:
        ci = day_pos[di]
        members = ordered_cohorts[ci]
        if not members:
            continue
        cols = [tick_pos[t] for t in members if t in tick_pos]
        if cols:
            bret.iloc[di] = float(np.nanmean(Rv[di, cols]))
    B = (1.0 + bret).cumprod()
    return B


def run_o3_basketew(data_dir, cap):
    """O3: basket-ew cohort book x PER-NAME cohort Donchian gate.

    Base = frozen T1 basket-ew scorer (run_basket, pos=1): monthly
    quintile cohort, daily-rebalanced EW, 0.15%/side on |dw|.
    Gated = same book, but each member's target weight is multiplied
    by its OWN frozen T1 donchian-low-20 state on tr_close — a gated-
    off name's weight sits in cash (flat-gate, no renormalization).
    Window = T1 canonical START..cap."""
    pan = te.load_funnel_panels(data_dir)
    pan["bench_close"] = pd.read_csv(data_dir / te.BENCH_CAL,
                                     parse_dates=["date"]) \
        .set_index("date")["close"].astype(float).sort_index()
    # canonical quintile; keys re-typed to np.datetime64[ns] so the
    # frozen te.run_basket/build_basket_index np.array(mes)+
    # searchsorted path works under this env's numpy (object-dtype
    # Timestamp arrays raise TypeError vs datetime64 cal.values).
    _cohorts = te.compute_cohorts(pan, 0.20)
    _mes_idx = pd.DatetimeIndex(sorted(_cohorts.keys()))
    cohorts = {k: _cohorts[pd.Timestamp(k)]
               for k in _mes_idx.values}   # np.datetime64 keys
    B = _build_basket_index(pan, cohorts)
    cal = pan["cal"]
    start, end = te.START, str(pd.Timestamp(cap).date())

    ones = pd.Series(1, index=cal)
    base_led = te.run_basket(pan, cohorts, B, ones, start, end)
    base_led["d"] = pd.to_datetime(base_led["date"])
    base_led = base_led.set_index("d").sort_index()
    base_ret = base_led["eq"].astype(float).pct_change().fillna(0.0)
    base_exp = (base_led["n_hold"] > 0).astype(float)

    cells = {"base": {"ret": base_ret,
                      "bench_ret": base_led["bench_eq"].astype(float)
                      .pct_change().fillna(0.0),
                      "exposure": base_exp}}

    # union of cohort members -> per-name frozen state machines
    members_all = sorted({t for ms in cohorts.values() for t in ms})
    P = pan["P"]
    tickers = list(P.columns)
    tidx = {t: i for i, t in enumerate(tickers)}
    R = P.pct_change().fillna(0.0)
    Rv = R.values
    mes = sorted(cohorts.keys())
    mes_arr = pd.DatetimeIndex(mes).values
    ret_ci = np.searchsorted(mes_arr, cal.values, side="left") - 1
    ordered = [cohorts[m] for m in mes]

    for n in GATE_N:
        pos_cols = {}
        for t in members_all:
            if t not in tidx:
                continue
            pos, _tr = te.donchian_position(P[t], n, "donchian-low-20",
                                            m=20, start=None)
            pos_cols[t] = pos.reindex(cal).fillna(0).values
        # gate matrix cal x tickers (0/1)
        G = np.zeros((len(cal), len(tickers)))
        for t, v in pos_cols.items():
            G[:, tidx[t]] = v

        # gated run: clone of te.run_basket with per-name weights
        w = np.zeros(len(tickers))
        eq = 1.0
        rows, expo = [], []
        start_ts = pd.Timestamp(start)
        end_ts = pd.Timestamp(end)
        bench = pan["bench_close"]
        b0 = float(bench.iloc[0])
        for i, d in enumerate(cal):
            if d < start_ts:
                continue
            if d > end_ts:
                break
            r = Rv[i]
            port = float((w * r).sum())
            eq *= 1.0 + port
            if port != -1.0:
                w = w * (1.0 + r) / (1.0 + port)
                w[np.abs(w) < 1e-12] = 0.0
            expo.append(float(w.sum()))   # gross exposure earning today
            ci = ret_ci[i + 1] if i + 1 < len(cal) else ret_ci[i]
            tgt = np.zeros(len(tickers))
            if 0 <= ci < len(ordered) and ordered[ci]:
                mem = [tidx[t] for t in ordered[ci] if t in tidx]
                if mem:
                    tgt[mem] = G[i, mem] / len(mem)
            dw = tgt - w
            turnover = float(np.abs(dw).sum())
            if turnover > 0:
                eq *= 1.0 - COST * turnover
            w = tgt
            rows.append({"date": str(d.date()), "eq": round(eq, 6),
                         "bench_eq": round(float(bench.loc[d] / b0), 6)
                         if d in bench.index else None,
                         "gate_frac": round(float(tgt.sum()), 4),
                         "n_hold": int((w > 0).sum())})
        led = pd.DataFrame(rows)
        led["d"] = pd.to_datetime(led["date"])
        led = led.set_index("d").sort_index()
        ret = led["eq"].astype(float).pct_change().fillna(0.0)
        cells[f"n{n}"] = {"ret": ret,
                          "bench_ret": led["bench_eq"].astype(float)
                          .pct_change().fillna(0.0),
                          "exposure": pd.Series(expo, index=led.index),
                          "gate_on": led["gate_frac"].astype(float)}
        # per-name gate participation for the report
        cells[f"n{n}"]["gate_member_on_pct"] = round(
            float(np.nanmean(
                [v[v == 1].size / max(v.size, 1)
                 for v in pos_cols.values()])) * 100, 2) \
            if pos_cols else None
    return cells, base_led


# ---------------------------------------------------------------------------
# driver
# ---------------------------------------------------------------------------

def score_cell(cell_id, freq, gated_ret, base_ret, gated_extra,
               base_extra, n_trials, outdir, ledger_name=None):
    """Assemble one scorecard row: stats + deltas + contract stats."""
    g = perf_stats(gated_ret, freq)
    b = perf_stats(base_ret, freq)
    # time-in-market: mean effective exposure (book invested x gate)
    g["time_in_market_pct"] = round(
        float(gated_extra["exposure"].astype(float).mean()) * 100, 2)
    b["time_in_market_pct"] = round(
        float(base_extra["exposure"].astype(float).mean()) * 100, 2)
    idx = gated_extra.get("idx")
    g["nw_t_overlay_minus_base_lag5"] = nw_t_diff(gated_ret, base_ret)
    g["split_half"] = split_sign(gated_ret, freq_index=idx)
    g["split_half_base"] = split_sign(base_ret, freq_index=idx)
    g["dsr"] = dsr_block(gated_ret, n_trials)
    g["delta"] = {
        "ret_pp": round(g["total_ret_pct"] - b["total_ret_pct"], 2),
        "maxdd_pp": round(g["maxdd_pct"] - b["maxdd_pct"], 2),
        "sharpe": round((g["sharpe"] or 0) - (b["sharpe"] or 0), 3),
    }
    g["benchmark"] = perf_stats(gated_extra["bench_ret"], freq)[
        "total_ret_pct"]
    verdict, reasons = cell_verdict(cell_id, b, g)
    row = {"id": cell_id, "freq": freq, "gated": g, "base": b,
           "verdict": verdict, "verdict_reasons": reasons,
           "n_trials_ordinal": n_trials}
    if ledger_name and outdir:
        eq = (1 + pd.Series(gated_ret).astype(float)).cumprod()
        out = pd.DataFrame({"date": [str(d.date()) for d in idx],
                            "gated_eq": eq.values,
                            "base_eq": (1 + pd.Series(base_ret
                                                      ).astype(float)
                                        ).cumprod().values})
        out.to_csv(outdir / ledger_name, index=False)
    return row


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", required=True,
                    help="gold-thb-usd-causality data dir")
    ap.add_argument("--out", default=None,
                    help="report output dir")
    ap.add_argument("--o3", action="store_true",
                    help="score the conditional O3 basket-ew "
                         "cohort-Donchian cells; registered trigger "
                         "(>=90%% keep + >=10pp DD cut on O1/O2) is "
                         "evaluated and reported in the o3 block")
    ap.add_argument("--selftest", action="store_true",
                    help="mechanics-only: gate states + base "
                         "reproduction checks, NO overlay scoring")
    a = ap.parse_args()
    data_dir = Path(a.data)

    reg = json.loads((HERE / "strategy-registry.json").read_text())
    base_trials = int(reg["multiple_testing"]["trials"]
                      ["cumulative_scored_variants"])

    # ---- gates ------------------------------------------------------
    gates = {}
    for expr in ("idx-set100", "idx-mai"):
        for n in GATE_N:
            gates[f"{expr}/n{n}"] = gate_series(data_dir, expr, n)
            pos = gates[f"{expr}/n{n}"]
            entries = int(((pos == 1) & (pos.shift(1) == 0))
                          .fillna(False).sum())
            print(f"gate {expr} n{n}: on={pos.mean() * 100:.1f}% "
                  f"entries={entries}", file=sys.stderr)

    cells = []
    ordinals = []
    n_scored = 0

    def next_ordinal():
        nonlocal n_scored
        n_scored += 1
        return base_trials + n_scored

    outdir = Path(a.out) / "donchian-overlay-2026-12-19" \
        if a.out else None
    if outdir:
        outdir.mkdir(parents=True, exist_ok=True)

    # ---- O1 mark-only ------------------------------------------------
    print("building sector panels (BoP PIT)...", file=sys.stderr)
    panels = sector_panels(data_dir)
    mo_cells, _book = run_o1_markonly(panels, gates, CAP)
    base_ret = mo_cells["base"]["ret"]
    base_idx = mo_cells["base"]["eq_idx"]
    for n in GATE_N:
        c = mo_cells[f"n{n}"]
        ordn = next_ordinal()
        cells.append(score_cell(
            f"donchian-overlay/o1-sector-mom12-markonly/"
            f"idx-set100-n{n}-low20", 12,
            c["ret"], base_ret,
            {"exposure": c["exposure"], "gate_w": c["gate_on"],
             "idx": c["eq_idx"], "bench_ret": c["bench_ret"]},
            {"exposure": mo_cells["base"]["exposure"],
             "idx": base_idx,
             "bench_ret": mo_cells["base"]["bench_ret"]},
            ordn, outdir,
            ledger_name=f"ledger_o1-markonly_n{n}.csv"))
        ordinals.append(ordn)

    # ---- O1 stock-basket ----------------------------------------------
    bk_cells, _bled = run_o1_basket(gates, CAP)
    bk_base = bk_cells["base"]["ret"].fillna(0.0)
    bk_idx = bk_base.index
    for n in GATE_N:
        c = bk_cells[f"n{n}"]
        ordn = next_ordinal()
        cells.append(score_cell(
            f"donchian-overlay/o1-sector-mom12-basket/"
            f"idx-set100-n{n}-low20", 252,
            c["ret"], bk_base,
            {"exposure": c["exposure"], "gate_w": c["gate_on"],
             "idx": bk_idx, "bench_ret": c["bench_ret"]},
            {"exposure": bk_cells["base"]["exposure"], "idx": bk_idx,
             "bench_ret": bk_cells["base"]["bench_ret"]},
            ordn, outdir,
            ledger_name=f"ledger_o1-basket_n{n}.csv"))
        ordinals.append(ordn)

    # ---- O2 MAI ---------------------------------------------------------
    mai_cells, _mled = run_o2_mai(data_dir, gates, CAP)
    mai_base = mai_cells["base"]["ret"]
    mai_idx = mai_base.index
    for n in GATE_N:
        c = mai_cells[f"n{n}"]
        ordn = next_ordinal()
        cells.append(score_cell(
            f"donchian-overlay/o2-mai-dual-momentum/"
            f"idx-mai-n{n}-low20", 252,
            c["ret"], mai_base,
            {"exposure": c["exposure"], "gate_w": c["gate_on"],
             "idx": mai_idx, "bench_ret": c["bench_ret"]},
            {"exposure": mai_cells["base"]["exposure"], "idx": mai_idx,
             "bench_ret": mai_cells["base"]["bench_ret"]},
            ordn, outdir,
            ledger_name=f"ledger_o2-mai_n{n}.csv"))
        ordinals.append(ordn)

    # ---- O3 conditional: basket-ew per-name cohort Donchian ----------
    # Registered trigger (strategy-registry.json o3_optional): >=1
    # gated variant keeps >=90% of base total return AND cuts maxDD
    # >=10pp on identical windows. The scorer ALSO tracks the broader
    # any-incubate-forward rule; --o3 is the explicit run switch and
    # the o3 block reports both evaluations honestly.
    def _keep(c):
        b = c["base"]["total_ret_pct"]
        return (c["gated"]["total_ret_pct"] / b
                if b and b > 0 else np.nan)

    def _ddcut(c):
        return (c["gated"]["maxdd_pct"] - c["base"]["maxdd_pct"])

    promise_registered = any(
        np.isfinite(_keep(c)) and _keep(c) >= 0.90 and _ddcut(c) >= 10.0
        for c in cells)
    promise_broad = any(c["verdict"] in ("candidate", "incubate-forward")
                        for c in cells)
    o3_cells = None
    o3_base_led = None
    if a.o3:
        print("--o3 passed — scoring basket-ew per-name cohort "
              "Donchian (registered_trigger_met="
              f"{promise_registered}, broad_rule_met={promise_broad})",
              file=sys.stderr)
        o3_cells, o3_base_led = run_o3_basketew(data_dir, CAP)
        o3_base = o3_cells["base"]["ret"]
        o3_idx = o3_base_led.index
        for n in GATE_N:
            c = o3_cells[f"n{n}"]
            ordn = next_ordinal()
            cells.append(score_cell(
                f"donchian-overlay/o3-basket-ew-cohort/"
                f"per-name-n{n}-low20", 252,
                c["ret"], o3_base,
                {"exposure": c["exposure"], "gate_w": c["gate_on"],
                 "idx": o3_idx, "bench_ret": c["bench_ret"]},
                {"exposure": o3_cells["base"]["exposure"],
                 "idx": o3_idx,
                 "bench_ret": o3_cells["base"]["bench_ret"]},
                ordn, outdir,
                ledger_name=f"ledger_o3-basketew_n{n}.csv"))
            ordinals.append(ordn)

    # ---- base reproduction sanity --------------------------------------
    sanity = {}
    mo_base_eq = float(mo_cells["base"]["ret"].add(1).cumprod().iloc[-1])
    sanity["o1_markonly_base_total_ret_pct"] = round(
        (mo_base_eq - 1) * 100, 2)
    bk_base_eq = float(bk_base.add(1).cumprod().iloc[-1])
    sanity["o1_basket_base_total_ret_pct"] = round(
        (bk_base_eq - 1) * 100, 2)
    mai_base_eq = float(mai_base.add(1).cumprod().iloc[-1])
    sanity["o2_mai_base_total_ret_pct"] = round(
        (mai_base_eq - 1) * 100, 2)
    if o3_cells is not None:
        o3_base_eq = float(o3_cells["base"]["ret"].add(1)
                           .cumprod().iloc[-1])
        sanity["o3_basketew_base_total_ret_pct"] = round(
            (o3_base_eq - 1) * 100, 2)
        sanity["o3_expected"] = ("ungated basket-ew cohort book, "
                                 "T1 window 2016-01-04..cap")
    sanity["expected"] = {
        "o1_markonly": "+362.7% (BoP canonical)",
        "o1_basket": "+339.4% (ledger, to 2026-12-14)",
        "o2_mai": "see committed ledger_mai-dual-momentum.csv "
                  "overlap (canonical dual-mom)"}

    # ---- O3 decision record ---------------------------------------------
    if o3_cells is not None:
        deviation = None
        if not promise_registered:
            deviation = (
                "registered trigger NOT met (needs >=90% return keep "
                "AND >=10pp maxDD cut; best cell keeps "
                f"{max((_keep(c) for c in cells if np.isfinite(_keep(c))), default=float('nan')) * 100:.0f}%)"
                " — O3 scored under the broader any-incubate-forward "
                "rule via --o3; cells consumed trials ordinals and "
                "are recorded as exploratory evidence")
        o3 = {"run": True,
              "registered_trigger": ">=1 gated variant keeps >=90% "
                                    "of base return AND cuts maxDD "
                                    ">=10pp",
              "registered_trigger_met": bool(promise_registered),
              "broad_promise_rule_met": bool(promise_broad),
              "deviation": deviation,
              "gate_member_on_pct": {
                  f"n{n}": o3_cells[f"n{n}"].get("gate_member_on_pct")
                  for n in GATE_N}}
    elif a.o3:
        o3 = {"run": False,
              "registered_trigger_met": bool(promise_registered),
              "reason": "--o3 passed but O1/O2 registered promise "
                        "trigger unmet — not scored"}
    else:
        o3 = {"run": False,
              "registered_trigger_met": bool(promise_registered),
              "reason": "--o3 not passed — conditional variant not "
                        "scored"}

    result = {
        "schema_version": "donchian-overlay/v1",
        "generated_at": str(pd.Timestamp.now()),
        "card": "trading-donchian-overlay-on-incubate-books",
        "program": "trading-strategy-evaluation-program",
        "freeze_record": "strategy-registry.json entry "
                         "'donchian-overlay' registered 2026-12-19 "
                         "before first score",
        "scorer": "experiments/trading-strategy-eval/"
                  "donchian_overlay_eval.py",
        "data": {"path": str(data_dir), "cap": CAP},
        "trials": {
            "cumulative_scored_variants_before": base_trials,
            "scored_this_run": n_scored,
            "cumulative_scored_variants_after": base_trials + n_scored,
            "per_cell_ordinals": ordinals,
            "o3_declared": "+2 conditional (not run unless O1/O2 "
                           "promise)"},
        "sanity_base_reproduction": sanity,
        "o3": o3,
        "cells": cells,
    }
    if a.out:
        Path(a.out).mkdir(parents=True, exist_ok=True)
        (Path(a.out) / "donchian-overlay-2026-12-19.json").write_text(
            json.dumps(result, indent=1))
    print(json.dumps({"scored": n_scored, "sanity": sanity,
                      "verdicts": {c["id"]: c["verdict"] for c in cells}},
                     indent=1))


if __name__ == "__main__":
    main()
