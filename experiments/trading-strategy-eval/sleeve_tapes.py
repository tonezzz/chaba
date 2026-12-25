#!/usr/bin/env python3
"""sleeve_tapes.py — OPS-2712 / card trading-meta-policy-chess-layer
PHASE 0: unify the board.

Emit a common daily mark-only NAV + position tape for every candidate
sleeve so phases 1-3 (frozen regime map, pre-registered switching
rules, portfolio sim + oracle bound) can combine them on one basis.

Common basis (spec):
  * universe  : set_pit_stocks point-in-time panel — membership via
                set_constituents_pit.csv, index files excluded
  * prices    : set_pit_stocks_tr ``tr_close`` (total-return adjusted)
                for equity sleeves; non-equity sleeves document their
                own instrument (MAI index has no TR series; gold uses
                XAU-spot x USDTHB)
  * costs     : cost_model_v2 per-name per-date bps/side panel
                (``--cost-panel``, default data/cost-model-v2/
                cost_panel.pkl built by cost_model_v2.py) wherever the
                sleeve trades PIT stocks; source-ledger conventions are
                kept where cost-v2 does not model the cost (LS borrow
                fee + roll spread, MAI flat 0.15%/side already inside
                the committed ledger, gold buy-and-hold = none)

Per sleeve two artifacts under ``--out/<sleeve>/``:
  nav.csv        date,nav,invested,n_long,n_short,turnover_bps,
                 cost_bps + sleeve meta columns (regime_up, holdings, ...)
  positions.csv  date,symbol,weight — signed fraction of NAV, only
                 nonzero rows (weight = position value / NAV that day)

``nav`` starts at 1.0 on the first tape date; positions take effect at
the close of their decision date and first earn the next trading day —
the same convention as score_sector_basket.py / score_wave1.py.

Sleeves (the spec's named candidate books):
  sector-mom12          stock-level basket, BoP top-tercile fine-sector
                        mom12 + SET regime6m gate. Selection mirrors
                        score_sector_basket.py exactly (same helpers,
                        same lag=1 BoP group panel, same liveness
                        gates); only the mark/cost basis changes to
                        TR + cost-v2.
  sector-mom12-ls       v2 dollar-neutral LS. Monthly stock-level
                        holdings come from set_sector_ls_v2.simulate
                        (emit_holdings, v2_realborrow config = the
                        registered candidate rules); marked daily on
                        TR. Cost-v2 per-name replaces the flat leg
                        costs; borrow 3.5%/yr accrues daily on short
                        notional; roll 10bp x |dw_short| kept;
                        cover-on-SET100-demotion enforced daily.
  vi-quality-value      PIT book selections frozen in the committed
                        vi-th-pit-book-tr-2026-12-15.json artifact
                        (pit:v1abs = the live selector semantics);
                        re-marked daily on set_pit_stocks_tr with
                        cost-v2 at each quarterly entry. NOTE: the
                        original sim marked on its own TR frame
                        (Yahoo adjclose + 4%/yr proxy); this tape is
                        the common-basis re-mark, so NAV levels differ
                        from that artifact by construction.
  mai-dual-mom          committed daily ledger re-emitted (MAI index
                        FLAT/LONG; 0.15%/side already netted in eq).
  mai-dual-mom-sma200   same for the sma200-entry variant ledger.
  gold-thb-bh           XAU/USDTHB buy-and-hold mark — the gold asset
                        leg dual-momentum switching needs. Spliced
                        spot (xau_usd_spliced.csv, 1991->) extended by
                        the GC=F tail (xau_usd.csv) via overlap-median
                        ratio, x USDTHB close. No scored gold NAV book
                        exists yet: gold-champion-ladder is advisory
                        state, gold-dip-conditioned-accumulate is an
                        unscored hypothesis — documented in manifest.

NOT taped (manifest ``not_covered``): session-intraday (intraday
horizon), trend-donchian/-index/-regression/-pivot candidates,
donchian overlays, mai-ord100-flat, set-daily-gainer-ls (reject),
mean-reversion (dead), gold-dip-conditioned-accumulate (hypothesis),
set-usd-pressure-regime-filter, set-jump-hazard, CAND-1 breadth tilt
(expansion phase). Phase 0 covers the spec's named books.

Usage:
  python3 experiments/trading-strategy-eval/sleeve_tapes.py \
      --data experiments/gold-thb-usd-causality/data \
      --cost-panel data/cost-model-v2/cost_panel.pkl \
      --out docs/reports/trading-strategy-eval/sleeve-tapes
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
GOLD = REPO / "experiments" / "gold-thb-usd-causality"
TSE = HERE
DEFAULT_COST_PANEL = REPO / "data" / "cost-model-v2" / "cost_panel.pkl"
DEFAULT_VI_JSON = (REPO / "docs" / "reports" / "edge-exhaust" /
                   "vi-th-pit-book-tr-2026-12-15.json")
DEFAULT_OUT = (REPO / "docs" / "reports" / "trading-strategy-eval" /
               "sleeve-tapes")

REPORTS_TSE = REPO / "docs" / "reports" / "trading-strategy-eval"
LEDGER_DIRS = [
    REPORTS_TSE,
    REPORTS_TSE / "mai-dual-momentum-sma200-entry",
]

FALLBACK_COST_BPS = 15.0     # per-side, liquid-cohort calibration target
COST_FFILL_DAYS = 10         # match cost_model_v2 panel ffill limit
START = "2007-01-01"         # common book window start (sector sleeves)
MIN_MEMBERS = 2
SCORE_LOOKBACK = 12          # sector mom12
REGIME_LOOKBACK = 6          # SET trailing-6m regime gate


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def r2(x, nd=4):
    try:
        if x is None or pd.isna(x) or np.isinf(x):
            return None
    except TypeError:
        pass
    return round(float(x), nd)


# ---------------------------------------------------------------- cost --

class CostPanel:
    """cost_model_v2 cost_panel.pkl -> per-side cost FRACTION lookup.

    rate(sym, date) returns bps/1e4. Missing name/date falls back to the
    panel's per-date cross-sectional median, then FALLBACK_COST_BPS —
    the same chain vi-th-pit-book.py uses for its cost-v2 re-sims.
    """

    def __init__(self, path: Path, cal: pd.DatetimeIndex):
        cp = pd.read_pickle(path)
        self.panel = cp.reindex(cal).ffill(limit=COST_FFILL_DAYS)
        self.med = self.panel.median(axis=1)
        self.n_syms = int(self.panel.shape[1])

    def rate(self, sym: str, d: pd.Timestamp) -> float:
        v = np.nan
        if sym in self.panel.columns:
            try:
                v = self.panel.at[d, sym]
            except KeyError:
                v = np.nan
        if not np.isfinite(v):
            try:
                v = self.med.at[d]
            except KeyError:
                v = np.nan
        if not np.isfinite(v):
            v = FALLBACK_COST_BPS
        return float(v) / 1e4


# ------------------------------------------------------------- engine ---

def run_book(cal: pd.DatetimeIndex, R: pd.DataFrame,
             decisions: dict, rate_fn,
             borrow_ann: float = 0.0,
             cover_map: dict | None = None,
             extra_rebal_cost=None,
             meta: dict | None = None):
    """Daily mark-only book sim shared by all equity sleeves.

    cal     : trading-day DatetimeIndex (tape calendar)
    R       : DataFrame[cal x sym] daily simple returns (TR); NaN->0
    decisions : {Timestamp: {sym: signed target weight}} applied at the
              CLOSE of that date (weights are fractions of NAV; shorts
              negative). A date absent from `decisions` means hold.
              An empty dict means go flat.
    rate_fn : (sym, Timestamp) -> per-side cost fraction of |dn|.
    borrow_ann : annual borrow fee on outstanding short notional,
              accrued per calendar day (LS sleeves only).
    cover_map  : {entry_decision_date: {sym: cover_date}} — force-cover
              shorts at close of cover_date (SET100 demotion rule).
    extra_rebal_cost : (d, to_long, to_short) -> extra cost FRACTION of
              NAV_pre charged at rebalance (e.g. LS roll spread).
    meta     : {Timestamp: {col: val}} extra nav.csv columns.

    Returns (nav_df, pos_df). Position values are tracked in NAV units
    (initial NAV = 1.0); weight columns are value/NAV that day.
    """
    R = R.reindex(cal).fillna(0.0).replace(
        [np.inf, -np.inf], 0.0)
    pos: dict[str, float] = {}
    cash = 1.0
    cur_entry = None
    nav_rows, pos_rows = [], []
    prev_d = None
    for d in cal:
        if prev_d is not None:
            r = R.loc[d]
            for s in list(pos):
                pos[s] = pos[s] * (1.0 + float(r.get(s, 0.0)))
            if borrow_ann:
                days = max((d - prev_d).days, 0)
                short_not = sum(-v for v in pos.values() if v < 0)
                if short_not > 0:
                    cash -= borrow_ann * days / 365.0 * short_not
        # ---- close-of-day actions: covers, then rebalance ----
        cost = 0.0
        turnover = 0.0
        if cover_map and cur_entry is not None:
            for s, cd in (cover_map.get(cur_entry) or {}).items():
                if d == cd and pos.get(s, 0.0) < 0:
                    cash += pos[s]          # settle short liability
                    pos[s] = 0.0
        if d in decisions:
            tgt_w = decisions[d]
            nav_pre = cash + sum(pos.values())
            to_l = to_s = 0.0
            for s in set(pos) | set(tgt_w):
                pw = (pos.get(s, 0.0) / nav_pre) if nav_pre else 0.0
                nw = tgt_w.get(s, 0.0)
                to_l += abs(max(nw, 0.0) - max(pw, 0.0))
                to_s += abs(min(nw, 0.0) - min(pw, 0.0))
            newpos, diffs = {}, {}
            for s in set(pos) | set(tgt_w):
                cur = pos.get(s, 0.0)
                tgt = tgt_w.get(s, 0.0) * nav_pre
                diffs[s] = tgt - cur
                if tgt != 0.0:
                    newpos[s] = tgt
            for s, diff in diffs.items():
                if diff == 0.0:
                    continue
                cost += abs(diff) * rate_fn(s, d)
                cash -= diff
            if extra_rebal_cost is not None:
                cost += float(extra_rebal_cost(d, to_l, to_s)) * nav_pre
            cash -= cost
            pos = newpos
            turnover = to_l + to_s
            cur_entry = d
            nav = cash + sum(pos.values())
        # ---- emit ----
        nav_now = cash + sum(pos.values())
        n_long = sum(1 for v in pos.values() if v > 1e-12)
        n_short = sum(1 for v in pos.values() if v < -1e-12)
        gross_long = sum(v for v in pos.values() if v > 0) / nav_now \
            if nav_now else 0.0
        gross_short = -sum(v for v in pos.values() if v < 0) / nav_now \
            if nav_now else 0.0
        row = {
            "date": str(d.date()),
            "nav": round(nav_now, 8),
            "invested": round(gross_long, 6),
            "gross_short": round(gross_short, 6),
            "n_long": n_long,
            "n_short": n_short,
            "turnover_bps": round(turnover * 1e4, 1),
            "cost_bps": round(cost / nav_pre * 1e4, 2)
            if d in decisions and nav_pre else 0.0,
        }
        if meta and d in meta:
            row.update(meta[d])
        nav_rows.append(row)
        for s, v in pos.items():
            w = v / nav_now if nav_now else 0.0
            if abs(w) > 1e-7:
                pos_rows.append({"date": str(d.date()), "symbol": s,
                                 "weight": round(w, 8)})
        prev_d = d
    return pd.DataFrame(nav_rows), pd.DataFrame(pos_rows)


def tape_stats(nav: pd.DataFrame) -> dict:
    eq = nav["nav"].astype(float)
    dr = eq.pct_change().dropna()
    yrs = (pd.Timestamp(nav["date"].iloc[-1])
           - pd.Timestamp(nav["date"].iloc[0])).days / 365.25
    return {
        "window": [nav["date"].iloc[0], nav["date"].iloc[-1]],
        "n_days": int(len(nav)),
        "total_ret_pct": r2((eq.iloc[-1] - 1) * 100, 2),
        "cagr_pct": r2((eq.iloc[-1] ** (1 / yrs) - 1) * 100, 2)
        if yrs else None,
        "sharpe_daily": r2(float(dr.mean() / dr.std() * np.sqrt(252)), 3)
        if len(dr) > 2 and dr.std() else None,
        "maxdd_pct": r2(float((eq / eq.cummax() - 1).min()) * 100, 2),
        "invested_days_pct": r2(
            float(nav["invested"].astype(float).gt(0).mean()) * 100, 1),
        "total_cost_bps": r2(float(nav["cost_bps"].sum()), 1),
    }


def write_tape(out: Path, sleeve: str, nav: pd.DataFrame,
               pos: pd.DataFrame):
    d = out / sleeve
    d.mkdir(parents=True, exist_ok=True)
    nav.to_csv(d / "nav.csv", index=False)
    pos.to_csv(d / "positions.csv", index=False)


# ------------------------------------------------------- shared panels --

def load_tr_panel(ctx):
    """TR price panel P (tr_close) + returns R on the bench calendar."""
    sw = ctx["sw"]
    P, _L, bench, raw_close, _sub = sw.load_stock_panel(
        ctx["data"], ctx["stocks"], ctx["bench_csv"],
        price_mode="total-return")
    R = P.pct_change()
    return P, R, bench


def load_sectors(data: Path):
    sectors = {}
    for _, r in pd.read_csv(data / "set_pit_sectors.csv").iterrows():
        sectors[r["symbol"]] = {"sector": r["sector"],
                                "industry": r["industry"]}
    return sectors


# ---------------------------------------------------------- sleeves -----

def sleeve_sector_mom12(ctx):
    """Stock-level basket expression of sector-mom12 — selection logic
    mirrors score_sector_basket.py verbatim; marks/costs on the common
    TR + cost-v2 basis."""
    sr, audit, ssp = ctx["sr"], ctx["audit"], ctx["ssp"]
    data, P_tr = ctx["data"], ctx["P_tr"]
    sectors = ctx["sectors"]
    uni = sr.load_symbols(data, ctx["stocks"])
    want = set(uni) | set(sectors)
    Pm, Lm, bench, cal_m = sr.load_prices(data, ctx["stocks"], want)
    me = sr.month_ends(cal_m)
    me = me[me >= pd.Timestamp("2005-01-01")]
    Rm = audit.stock_monthly_returns(Pm, Lm, me)
    G_bop, _cnt, groups_bop = audit.group_panel(
        Rm, uni, sectors, "sector", me, MIN_MEMBERS, lag=1)
    mkt_me = pd.Series(
        [float(bench.loc[d] / bench.loc[me[i - 1]] - 1)
         if i > 0 else np.nan for i, d in enumerate(me)], index=me)
    mkt_mom6 = (1 + mkt_me.fillna(0)).rolling(REGIME_LOOKBACK).apply(
        np.prod, raw=True) - 1

    start_ts = pd.Timestamp(START)
    end_ts = P_tr.index[-1]
    decisions, meta = {}, {}
    for k in range(len(me) - 1):
        d, dn = me[k], me[k + 1]
        if d < start_ts or d > end_ts:
            continue
        sig = sr.momentum(G_bop, d, SCORE_LOOKBACK)
        top = ssp.tercile_top(sig) if sig is not None else []
        regime_up = bool(mkt_mom6.get(d, np.nan) > 0)
        invest = bool(top) and regime_up
        elig = {}
        if invest:
            for t, g in groups_bop[k + 1].items():
                if g not in top or t not in P_tr.columns:
                    continue
                if not bool(Lm.loc[d].get(t, False)):
                    continue
                if not np.isfinite(P_tr.loc[d].get(t, np.nan)):
                    continue
                elig[t] = g
        names = sorted(elig)
        groups_present = sorted(set(elig.values()))
        w = {}
        for g in groups_present:
            members = [t for t, gg in elig.items() if gg == g]
            for t in members:
                w[t] = (1.0 / len(groups_present)) / len(members)
        decisions[d] = w
        meta[d] = {
            "regime_up": int(regime_up),
            "invested_flag": int(invest),
            "n_groups_top": len(top),
            "n_groups_invested": len(groups_present),
            "n_pick": len(names),
            "holdings": ",".join(names)[:200],
        }

    cal = P_tr.index[P_tr.index >= start_ts]
    nav, pos = run_book(cal, ctx["R"], decisions,
                        lambda s, d: ctx["cost"].rate(s, d),
                        meta=meta)
    return "sector-mom12", nav, pos, {
        "source": "score_sector_basket.py pick logic (BoP mom12 top "
                  "tercile + regime6m), re-marked on set_pit_stocks_tr "
                  "tr_close with cost_model_v2 per-name costs",
        "selection_price_basis": "raw closes (canonical frozen rule)",
        "mark_price_basis": "total-return tr_close",
        "cost_basis": "cost_model_v2 per-name per-date bps/side",
        "window_decisions": [str(cal[0].date()), str(cal[-1].date())],
        "n_decisions": len(decisions),
        "invested_decisions": int(sum(
            1 for m in meta.values() if m["invested_flag"])),
    }


def _parse_holdings(s):
    out = {}
    if not s:
        return out
    for tok in str(s).split("|"):
        if ":" in tok:
            sym, wt = tok.rsplit(":", 1)
            try:
                out[sym] = float(wt)
            except ValueError:
                continue
    return out


def _ls_cover_date(lsv2, prep, sym, d, dn):
    """First trading day in (d, dn] where sym is genuinely outside
    SET100 — the v2 cover-on-demotion trigger, evaluated daily."""
    ivs = prep["uni_100"].get(sym, [])
    iv_ts = prep["iv_ts"].get(sym, {}).get("set100", [])
    iv = lsv2.covering_interval(iv_ts, d)
    if iv is None or iv[1] >= dn:
        return None
    cal = prep["cal"]
    ni = int(cal.searchsorted(dn))
    ci = int(cal.searchsorted(iv[1], side="right"))
    while ci <= ni:
        cd = cal[ci]
        if not lsv2.symbol_member_on(ivs, cd):
            return cd
        ci += 1
    return None


def sleeve_sector_mom12_ls(ctx):
    """v2 dollar-neutral sector LS — monthly holdings from the
    registered engine, marked daily on TR + cost-v2 + borrow/roll."""
    lsv2 = ctx["lsv2"]
    data, P_tr = ctx["data"], ctx["P_tr"]
    prep = lsv2.prepare(str(data), ctx["stocks"], "set_pit_sectors.csv",
                        "set_constituents_pit.csv")
    prep["me"] = prep["me"][prep["me"] <= P_tr.index[-1]]
    cfg = dict(lookback=SCORE_LOOKBACK, regime_gate=True,
               cost_long=0.0015, borrow_ann=0.035, roll_bps=10.0,
               demote_cover=True, ca_exclude=True,
               uptick_bps=0.0, uptick_drop=lsv2.UPTICK_DROP,
               emit_holdings=True)
    df, stats, _covers = lsv2.simulate(prep, START,
                                     str(P_tr.index[-1].date()), cfg)
    decisions, meta, cover_map = {}, {}, {}
    for _, row in df.iterrows():
        d = pd.Timestamp(row["date"])
        dn = pd.Timestamp(row["earn_month"])
        wl = _parse_holdings(row.get("long_holdings"))
        ws = _parse_holdings(row.get("short_holdings"))
        # ws values are already signed negative (baskets() sign=-1)
        w = dict(wl)
        for t, v in ws.items():
            w[t] = w.get(t, 0.0) + v
        decisions[d] = w
        shorts = {t: v for t, v in ws.items()}
        cm = {}
        for t in shorts:
            cd = _ls_cover_date(lsv2, prep, t, d, dn)
            if cd is not None:
                cm[t] = cd
        cover_map[d] = cm
        meta[d] = {
            "regime_up": int(row["regime_up"]),
            "invested_flag": int(row["invested"]),
            "n_long": int(row["n_long"]),
            "n_short": int(row["n_short"]),
            "short_notional": float(row["short_notional"]),
        }

    cal = P_tr.index[P_tr.index >= pd.Timestamp(START)]

    def extra_cost(d, to_l, to_s):
        # roll spread on short-side turnover (bps -> fraction of NAV)
        return (10.0 / 1e4) * to_s

    nav, pos = run_book(cal, ctx["R"], decisions,
                        lambda s, d: ctx["cost"].rate(s, d),
                        borrow_ann=0.035, cover_map=cover_map,
                        extra_rebal_cost=extra_cost, meta=meta)
    return "sector-mom12-ls", nav, pos, {
        "source": "set_sector_ls_v2.simulate v2_realborrow config "
                  "(registered rules: regime6m gate, cover-on-demotion, "
                  "CA exclusion) emit_holdings -> daily TR mark",
        "selection_price_basis": "raw closes (canonical engine)",
        "mark_price_basis": "total-return tr_close",
        "cost_basis": "cost_model_v2 per-name per-side on ALL traded "
                      "notional + borrow 3.5%/yr daily accrual on short "
                      "notional + roll 10bp x |dw_short| (cost-v2 does "
                      "not model borrow/roll)",
        "engine_monthly_stats": {k: stats.get(k) for k in
                                 ("total_ret_pct", "cagr_pct",
                                  "sharpe_mo", "maxdd_pct")},
        "n_months": int(len(df)),
        "window_decisions": [str(cal[0].date()), str(cal[-1].date())],
    }


def sleeve_vi_quality_value(ctx):
    """VI quality-value PIT book — selections frozen in the committed
    vi-th-pit-book-tr artifact (pit:v1abs), re-marked on the common
    TR + cost-v2 basis."""
    P_tr = ctx["P_tr"]
    js = json.loads(DEFAULT_VI_JSON.read_text())
    sel = js["sims"]["pit:v1abs"]["selections"]
    cal = P_tr.index
    decisions, meta = {}, {}
    dropped = {}
    for sd in sorted(sel):
        d0 = pd.Timestamp(sd)
        i = int(cal.searchsorted(d0))
        if i >= len(cal):
            continue
        entry = cal[i]
        names = [s for s in sel[sd]["names"] if s in P_tr.columns]
        dropped[str(entry.date())] = len(sel[sd]["names"]) - len(names)
        n = len(names)
        decisions[entry] = ({s: 1.0 / n for s in names} if n else {})
        meta[entry] = {"n_pick": n, "rule": sel[sd]["rule"],
                       "holdings": ",".join(sorted(names))[:200]}
    first = min(decisions)
    tape_cal = cal[cal >= first]
    nav, pos = run_book(tape_cal, ctx["R"], decisions,
                        lambda s, d: ctx["cost"].rate(s, d), meta=meta)
    return "vi-quality-value", nav, pos, {
        "source": "vi-th-pit-book-tr-2026-12-15.json pit:v1abs "
                  "selections (live selector semantics, PIT universe) "
                  "re-marked on set_pit_stocks_tr",
        "selection_price_basis": "PIT raw + scorer gates (frozen)",
        "mark_price_basis": "total-return tr_close",
        "cost_basis": "cost_model_v2 per-name per-side at quarterly "
                      "entries (replaces flat COST_RT=0.4% RT)",
        "n_rebalances": len(decisions),
        "names_dropped_no_tr_panel": {k: v for k, v in dropped.items()
                                      if v},
        "window_decisions": [str(tape_cal[0].date()),
                             str(tape_cal[-1].date())],
    }


def sleeve_ledger_passthrough(ctx, sleeve, path, sym):
    """Re-emit a committed daily index ledger (MAI dual-mom family)
    into the common tape schema. Costs are already inside ``eq``;
    turnover/cost columns are derived from FLAT<->LONG flips."""
    led = pd.read_csv(path, parse_dates=["date"]).sort_values("date")
    nav_rows, pos_rows = [], []
    prev_pos = None
    for _, r in led.iterrows():
        invested = 1.0 if str(r.get("pos", "FLAT")).upper() not in (
            "FLAT", "", "NAN") else 0.0
        flip = prev_pos is not None and invested != prev_pos
        nav_rows.append({
            "date": str(r["date"].date()),
            "nav": round(float(r["eq"]), 8),
            "invested": invested,
            "gross_short": 0.0,
            "n_long": int(invested),
            "n_short": 0,
            "turnover_bps": 10000.0 if flip else 0.0,
            "cost_bps": 30.0 if flip else 0.0,
            "pos": str(r.get("pos", "")),
        })
        pos_rows.append({"date": str(r["date"].date()), "symbol": sym,
                         "weight": invested})
        prev_pos = invested
    nav = pd.DataFrame(nav_rows)
    pos = pd.DataFrame(pos_rows)
    pos = pos[pos["weight"] > 0]
    return sleeve, nav, pos, {
        "source": f"committed ledger {path.relative_to(REPO)} "
                  "re-emitted verbatim (nav=eq)",
        "instrument": sym,
        "price_basis": "MAI index raw close (no TR series exists)",
        "cost_basis": "registry 0.15%/side flat, already netted in eq; "
                      "turnover_bps/cost_bps derived from FLAT<->LONG "
                      "flips (100% one-side, 30bp RT)",
        "execution_caveat": "MAI index not directly tradable — "
                            "signal-quality sleeve (see registry "
                            "executable_proxy verdict)",
    }


def sleeve_gold_thb_bh(ctx):
    """Gold-THB buy-and-hold mark: spliced XAU spot extended by the
    GC=F tail, x USDTHB close. The gold asset leg for meta-policy
    switching; no trading costs (B&H)."""
    data = ctx["data"]
    sp = pd.read_csv(data / "xau_usd_spliced.csv",
                     parse_dates=["date"]).set_index("date")["close"]
    fut = pd.read_csv(data / "xau_usd.csv",
                      parse_dates=["date"]).set_index("date")["close"]
    # extend spliced history with the futures tail, rescaled by the
    # overlap-median ratio so the splice is seamless
    ov = pd.concat([sp, fut], axis=1, keys=["sp", "fu"]).dropna()
    ov = ov[ov.index > ov.index.max() - pd.Timedelta(days=120)]
    ratio = (float((ov["fu"] / ov["sp"]).median())
             if len(ov) else 1.0)
    tail = fut[fut.index > sp.index.max()] * ratio
    xau = pd.concat([sp, tail]).sort_index()
    xau = xau[~xau.index.duplicated(keep="last")]
    thb_ext = pd.read_csv(data / "usd_thb_extended.csv",
                          parse_dates=["date"]).set_index("date")["close"]
    thb_cur = pd.read_csv(data / "usd_thb.csv",
                          parse_dates=["date"]).set_index("date")["close"]
    thb = pd.concat(
        [thb_ext, thb_cur[thb_cur.index > thb_ext.index.max()]])
    thb = thb[~thb.index.duplicated(keep="last")].sort_index()
    gold_thb = (xau * thb.reindex(xau.index).ffill()
                ).dropna().sort_index()
    nav = pd.DataFrame({
        "date": [str(d.date()) for d in gold_thb.index],
        "nav": (gold_thb / gold_thb.iloc[0]).round(8).values,
        "invested": 1.0, "gross_short": 0.0, "n_long": 1, "n_short": 0,
        "turnover_bps": 0.0, "cost_bps": 0.0, "pos": "LONG",
    })
    pos = pd.DataFrame({
        "date": [str(d.date()) for d in gold_thb.index],
        "symbol": ["XAU_THB"] * len(gold_thb), "weight": 1.0,
    })
    return "gold-thb-bh", nav, pos, {
        "source": "xau_usd_spliced.csv (1991->2026-12-11) extended by "
                  "xau_usd.csv GC=F tail (ratio-spliced) x USDTHB "
                  "(usd_thb_extended.csv 1991-> + usd_thb.csv tail) "
                  "— buy-and-hold mark",
        "instrument": "XAU/USDTHB (gold in THB per oz)",
        "price_basis": "spot splice + FX; no TR concept for the pair",
        "cost_basis": "none (buy-and-hold asset leg)",
        "tail_splice_ratio": r2(ratio, 6),
        "caveat": "no scored gold NAV book exists: champion-ladder is "
                  "advisory ACCUMULATE/HOLD state, dip-conditioned-"
                  "accumulate is an unscored hypothesis — this sleeve "
                  "is the asset leg, not a strategy claim",
    }


# ---------------------------------------------------------------- main --

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", required=True,
                    help="gold-lab data dir (set_pit_stocks/, "
                         "set_pit_stocks_tr/, set.csv, set_pit_sectors."
                         "csv, set_constituents_pit.csv, xau/usd_thb)")
    ap.add_argument("--stocks", default="set_pit_stocks")
    ap.add_argument("--bench-csv", default="set.csv")
    ap.add_argument("--cost-panel", default=str(DEFAULT_COST_PANEL))
    ap.add_argument("--vi-json", default=str(DEFAULT_VI_JSON))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--sleeves", default=",".join([
        "sector-mom12", "sector-mom12-ls", "vi-quality-value",
        "mai-dual-mom", "mai-dual-mom-sma200", "gold-thb-bh"]))
    a = ap.parse_args()

    for p in (str(TSE), str(GOLD / "live"), str(GOLD / "research")):
        if p not in sys.path:
            sys.path.insert(0, p)
    sw = _load("score_wave1", TSE / "score_wave1.py")
    sr = _load("set_sector_rotation",
               GOLD / "research" / "set_sector_rotation.py")
    audit = _load("set_sector_pit_audit",
                  GOLD / "research" / "set_sector_pit_audit.py")
    ssp = _load("set_sector_paper", GOLD / "live" / "set_sector_paper.py")
    lsv2 = _load("set_sector_ls_v2",
                 GOLD / "research" / "set_sector_ls_v2.py")

    data = Path(a.data)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    ctx = {"data": data, "stocks": a.stocks, "bench_csv": a.bench_csv,
           "sw": sw, "sr": sr, "audit": audit, "ssp": ssp,
           "lsv2": lsv2,
           "sectors": load_sectors(data)}
    print("loading TR panel ...", flush=True)
    P_tr, R, _bench = load_tr_panel(ctx)
    ctx["P_tr"], ctx["R"] = P_tr, R
    print(f"TR panel: {P_tr.shape[1]} syms x {len(P_tr)} days "
          f"{P_tr.index[0].date()}..{P_tr.index[-1].date()}", flush=True)

    cal_union = P_tr.index
    ctx["cost"] = CostPanel(Path(a.cost_panel), cal_union)
    print(f"cost panel: {ctx['cost'].n_syms} syms on {len(cal_union)} "
          "days", flush=True)

    builders = {
        "sector-mom12": lambda: sleeve_sector_mom12(ctx),
        "sector-mom12-ls": lambda: sleeve_sector_mom12_ls(ctx),
        "vi-quality-value": lambda: sleeve_vi_quality_value(ctx),
        "mai-dual-mom": lambda: sleeve_ledger_passthrough(
            ctx, "mai-dual-mom",
            REPORTS_TSE / "ledger_mai-dual-momentum.csv", "MAI"),
        "mai-dual-mom-sma200": lambda: sleeve_ledger_passthrough(
            ctx, "mai-dual-mom-sma200",
            REPORTS_TSE / "mai-dual-momentum-sma200-entry" /
            "ledger_mai-dual-momentum-sma200-entry.csv", "MAI"),
        "gold-thb-bh": lambda: sleeve_gold_thb_bh(ctx),
    }

    manifest = {"schema_version": "sleeve-tapes/v1",
                "generated_at": pd.Timestamp.now(tz="UTC").isoformat(
                    timespec="seconds"),
                "card": "trading-meta-policy-chess-layer",
                "phase": 0,
                "common_basis": {
                    "universe": "set_pit_stocks PIT panel "
                               "(set_constituents_pit.csv)",
                    "equity_prices": "set_pit_stocks_tr tr_close "
                                     "(total-return)",
                    "equity_costs": "cost_model_v2 per-name per-date "
                                    "bps/side (data/cost-model-v2/"
                                    "cost_panel.pkl)",
                    "selection_basis": "each sleeve keeps its frozen "
                                       "selection logic on its "
                                       "canonical price basis; only "
                                       "mark-to-market + costs are "
                                       "re-based",
                },
                "conventions": {
                    "nav_start": "1.0 at first tape date",
                    "decision_timing": "weights set at decision-date "
                                       "close, first earn next "
                                       "trading day",
                    "positions_csv": "date,symbol,weight — signed "
                                     "fraction of same-day NAV",
                    "delist": "bounded 60-row ffill carry on the TR "
                              "panel; dead names flat-line (0%/day) "
                              "until dropped at next rebalance",
                },
                "sleeves": {}, "not_covered": [
                    "session-intraday (intraday horizon — not a daily "
                    "mark-only NAV book)",
                    "trend-donchian / trend-donchian-index / "
                    "trend-pivot-trendline / trend-regression-channel "
                    "(30+ parameterized daily ledgers exist under "
                    "docs/reports/trading-strategy-eval/trendline-"
                    "phase2/; canonical-cell selection needed before "
                    "taping — index legs are signal-quality, "
                    "basket-ew leg needs position reconstruction)",
                    "donchian-overlay / donchian-overlay-ext "
                    "(incubate-paper exposure overlays — ledgers are "
                    "gated_eq/base_eq pairs, not standalone NAV books; "
                    "need a base-book convention first)",
                    "mai-ord100-flat (edge-exhaust eval only; the "
                    "forward paper ledger accrues on tony-dell "
                    "set-ord100-paper — no committed daily book yet)",
                    "set-daily-gainer-ls (status reject)",
                    "mean-reversion (status dead)",
                    "gold-dip-conditioned-accumulate (unscored "
                    "hypothesis, ~3 signals/yr, no live scorer)",
                    "gold-champion-ladder (advisory state machine, no "
                    "NAV book)",
                    "set-usd-pressure-regime-filter (feature candidate "
                    "— no registered trading rule)",
                    "set-jump-hazard (carded OPS-3331, not started)",
                    "limit-order-execution-overlay (execution overlay, "
                    "not a NAV book)",
                    "CAND-1 breadth tilt + LS borrow-aware expansion "
                    "sleeves (spec expansion phase)",
                ]}

    wanted = [s.strip() for s in a.sleeves.split(",") if s.strip()]
    for sid in wanted:
        print(f"=== {sid} ===", flush=True)
        sleeve, nav, pos, meta = builders[sid]()
        write_tape(out, sleeve, nav, pos)
        stats = tape_stats(nav)
        manifest["sleeves"][sleeve] = {
            **meta, "stats": stats,
            "files": {"nav": f"{sleeve}/nav.csv",
                      "positions": f"{sleeve}/positions.csv"}}
        print(json.dumps({"sleeve": sleeve, "stats": stats},
                         indent=2), flush=True)

    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n")
    print(f"manifest -> {out / 'manifest.json'}", flush=True)


if __name__ == "__main__":
    main()
