#!/usr/bin/env python3
"""Donchian flat-gate overlay — book extensions scorer.

Card: trading-donchian-overlay-book-extensions (OPS-2724), program
trading-strategy-evaluation-program. Follow-on to
donchian-overlay (OPS-2708): the idx-set100 Donchian flat-gate was the
only winning overlay on the sector-mom12 books; Tony directive "all
candidates" extends the same gate to the remaining incubate books.

Pre-registered in strategy-registry.json entry `donchian-overlay-ext`
BEFORE first score (register-before-score rule). Frozen gate = T1
donchian_position(close, entry_n, "donchian-low-20", m=20), entry_n in
{120, 55}, full-history causal.

Cells (10 scored parameterizations, trials 1159 -> 1169):
  X1 sector-mom12-ls x idx-set100 gate {n120, n55} — extra veto ANDed
     with the incumbent regime6m gate inside set_sector_ls_v2.simulate
     (real engine: turnover, borrow, cover-on-demotion, CA priced).
  X2 vi-quality-value pit:v1abs x idx-set100 gate {n120, n55} —
     flat-skip at each quarterly rebalance entry date; selections
     reused verbatim from the scored artifact; daily re-mark through
     vi-th-pit-book.simulate()-identical accounting.
  X3 gold:
     - gate-long-only {n120, n55}: pure Donchian trend book on
       xau_thb_bg vs buy-and-hold.
     - gate-as-overlay {n120, n55} x {base, sm2-t15-mh730}: ext_flat
       flat-gate inside live/paper_trade.run().

Contract: PIT where applicable, per-book costs (LS engine real /
VI COST_RT=0.004 one-side / gold 0.0012 RT half-per-side), split-half
2021-01-01 where window spans it, NW-t lag 5 on gated-minus-base
diff, DSR vs trials.cumulative at each cell's ordinal, scored window
hard-capped 2026-12-18 (holdout 2026-12-19 -> 2027-06-30 untouched).

Run (data is gitignored — point --data at the shared tier):

  /tmp/eval-venv/bin/python experiments/trading-strategy-eval/\
donchian_overlay_ext_eval.py \
      --data /home/tony/CascadeProjects/chaba-data/gold-thb-usd-causality/data \
      --out docs/reports/trading-strategy-eval
"""
import argparse
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
GOLD = ROOT / "experiments" / "gold-thb-usd-causality"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(GOLD))
sys.path.insert(0, str(GOLD / "live"))
sys.path.insert(0, str(GOLD / "research"))

import trendline_eval as te           # noqa: E402  (donchian_position)
import deflated_sharpe as ds          # noqa: E402
import donchian_overlay_eval as doe   # noqa: E402  (stats helpers)
import set_sector_ls_v2 as slsv2      # noqa: E402  (X1 engine)
import set_sector_rotation as sr      # noqa: E402
import paper_trade as pt              # noqa: E402  (X3)
import mtf as mtf_mod                 # noqa: E402
import regime_map as rmap             # noqa: E402  (add_wealth)

CAP = "2026-12-18"
HOLDOUT = "2026-12-19 -> 2027-06-30"
SPLIT = "2021-01-01"
GATE_N = (120, 55)
LS_START = "2007-01-01"
GOLD_START = "2015-06-01"
VI_ARTIFACT = (ROOT / "docs" / "reports" / "edge-exhaust"
               / "vi-th-pit-book-tr-2026-12-15.json")
VI_TR_PROXY_YIELD = 0.04
GOLD_COST_SIDE = 0.0012 / 2.0         # 0.12% RT measured YLG, half/side


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------------------
# shared helpers (re-exported from the parent overlay scorer)
# ---------------------------------------------------------------------------

perf_stats = doe.perf_stats
nw_t_diff = doe.nw_t_diff
split_sign = doe.split_sign
dsr_block = doe.dsr_block
cell_verdict = doe.cell_verdict
apply_daily_w = doe.apply_daily_w


def gate_pos(data_dir, csv_name, n):
    """Frozen T1 donchian-low-20 position on a daily close series,
    full history (start=None — causal, no artificial warmup)."""
    df = te.load_index(data_dir, csv_name)
    pos, _trades = te.donchian_position(df["close"], n,
                                      "donchian-low-20", m=20,
                                      start=None)
    return pos.astype(float)


def gate_on_at(pos, dates):
    """Gate state at each decision date: last gate close <= date
    (ffill). dates: DatetimeIndex of decision dates."""
    return pos.reindex(pd.DatetimeIndex(dates), method="ffill") \
        .fillna(0.0)


# ---------------------------------------------------------------------------
# X1 — sector-mom12-ls (monthly, real engine re-sim)
# ---------------------------------------------------------------------------

def run_x1(data_dir, gates_by_n):
    """Returns {cell: {ret(Series monthly), eq(Series), stats...}} +
    base ledger df. prep is built once and shared across sims."""
    prep = slsv2.prepare(data_dir, "set_pit_stocks",
                         "set_pit_sectors.csv", "set_constituents_pit.csv",
                         min_members=2)
    me = prep["me"]
    cfg_base = dict(lookback=slsv2.LOOKBACK, regime_gate=True,
                    cost_long=slsv2.COST, borrow_ann=slsv2.BORROW_ANN,
                    roll_bps=slsv2.ROLL_BPS, demote_cover=True,
                    ca_exclude=True, uptick_bps=0.0,
                    uptick_drop=slsv2.UPTICK_DROP)
    end = pd.Timestamp(CAP)
    out = {"base": None}
    ledgers = {}
    gate_maps = {}
    for n in GATE_N:
        pos = gates_by_n[f"idx-set100/n{n}"]
        gvals = gate_on_at(pos, me)
        gate_maps[n] = {d: bool(v > 0.5) for d, v in gvals.items()}
        cfg = {**cfg_base, "extra_gate": gate_maps[n]}
        df, stats, _covers = slsv2.simulate(prep, LS_START, end, cfg)
        ledgers[n] = df
    df0, stats0, _c0 = slsv2.simulate(prep, LS_START, end, cfg_base)
    ledgers["base"] = df0
    return ledgers, stats0, prep


def x1_ret(df):
    """Monthly net-return Series indexed by decision date."""
    return df.set_index(pd.to_datetime(df["date"]))["port_net"] \
        .astype(float)


# ---------------------------------------------------------------------------
# X2 — vi-quality-value pit:v1abs (quarterly gate, daily re-mark)
# ---------------------------------------------------------------------------

def vi_module():
    return _load("vi_th_pit_book",
                 ROOT / "scripts" / "trading" / "vi" / "vi-th-pit-book.py")


def vi_panel_and_cal(vb, data_dir):
    """PIT panel + trading calendar + TR price frame for the 40
    historically-selected names (the only names the book can hold)."""
    vb.PIT_DIR = Path(data_dir) / "set_pit_stocks"
    panel = vb.load_pit_panel()
    cal = vb.master_calendar(panel)
    art = json.loads(VI_ARTIFACT.read_text())
    sel = art["sims"]["pit:v1abs"]["selections"]
    score_dates = sorted(sel.keys())
    names = sorted({s for v in sel.values() for s in v["names"]})
    # entry date per score date = first cal day >= score date
    cal_list = list(cal)
    entry = {}
    for sd in score_dates:
        i = cal.searchsorted(pd.Timestamp(sd))
        if i < len(cal):
            entry[sd] = cal[i]
    sel_by_entry = {entry[sd]: list(sel[sd]["names"])
                    for sd in score_dates if sd in entry}
    missing_panel = [s for s in names if s not in panel]
    P_raw = vb.price_frame(panel, cal, set(names))
    Ptr, cov = vb.tr_price_frame(panel, cal, set(names),
                                 VI_TR_PROXY_YIELD)
    return dict(panel=panel, cal=cal, sel=sel, sel_by_entry=sel_by_entry,
                names=names, missing_panel=missing_panel,
                P=Ptr, cov=cov, art=art)


def vi_book_sim(sel_by_entry, P, cal, flat_entries=None):
    """vi-th-pit-book.simulate() accounting, selections injected.

    Identical mechanics to scripts/trading/vi/vi-th-pit-book.py simulate():
    daily marks via P.pct_change().fillna(0) (delist freeze), EW
    drift between rebalances, at each rebalance entry date the book
    rebalances to equal cash targets; cost = COST_RT * max(sells,buys)
    (flat cost model — canonical sims ran cost_panel=None).
    flat_entries: entry Timestamps where the book targets cash instead
    of the selection (the Donchian flat-skip)."""
    flat_entries = set(flat_entries or set())
    cal_dates = list(cal)
    start = min(sel_by_entry)
    i0 = cal_dates.index(start)
    window = cal[i0:]
    R = P.pct_change().fillna(0.0)
    cost_rt = 0.004                        # vi-th-pit-book COST_RT
    cash = 1.0
    pos = {}
    records = []
    turnovers = []
    costs = []
    for d in window:
        if d != window[0]:
            r = R.loc[d]
            for s in list(pos):
                pos[s] *= 1.0 + float(r.get(s, 0.0) or 0.0)
        nav = cash + sum(pos.values())
        if d in sel_by_entry:
            sel = [] if d in flat_entries else list(sel_by_entry[d])
            nav_pre = nav
            n = len(sel)
            target = nav_pre / n if n else 0.0
            selset = set(sel)
            sells = buys = 0.0
            newpos = {}
            for s in set(pos) | selset:
                cur = pos.get(s, 0.0)
                tgt = target if s in selset else 0.0
                diff = tgt - cur
                if diff < 0:
                    sells += -diff
                elif diff > 0:
                    buys += diff
                if tgt > 0:
                    newpos[s] = tgt
            turnover = max(sells, buys)
            cost = cost_rt * turnover
            cash += sells - buys - cost
            pos = newpos
            costs.append(float(cost))
            turnovers.append((d, turnover / nav_pre if nav_pre else 0.0,
                              len(sel)))
        nav = cash + sum(pos.values())
        records.append({"date": str(d.date()), "nav": float(nav)})
    return records, costs, turnovers


def vi_nav_ret(records):
    nav = pd.Series([r["nav"] for r in records],
                    index=pd.to_datetime([r["date"] for r in records]))
    return nav.pct_change().fillna(0.0), nav


# ---------------------------------------------------------------------------
# X3 — gold (daily)
# ---------------------------------------------------------------------------

def gold_frames(data_dir):
    pt.LAB = Path(data_dir)
    pt.EV = Path(data_dir)          # no gc_f_daily_vol.csv -> vol5 NaN
    pt.OUT = Path("/tmp/donchian-ext-gold")
    df = pt.load()
    df = df[df.index <= pd.Timestamp(CAP)]
    return df


def gold_long_only(df, pos):
    """Pure Donchian long/flat book on xau_thb_bg.

    pos_t (state at close t) earns the t->t+1 return; a flip costs
    GOLD_COST_SIDE per unit |dw| — apply_daily_w convention with
    invested=1 (the book IS the position)."""
    px = df["xau_thb_bg"].astype(float)
    base_ret = px.pct_change()
    w = pos.reindex(df.index, method="ffill").fillna(0.0) \
        .astype(float)
    invested = pd.Series(1.0, index=df.index)
    net, gross, cost = apply_daily_w(base_ret, invested,
                                     w.shift(1).fillna(0.0),
                                     cost_rate=GOLD_COST_SIDE)
    return net, gross, cost, px


def gold_overlay(df, feats, pos, variant):
    """ext_flat flat-gate inside paper_trade.run()."""
    gate = pos.reindex(df.index, method="ffill").fillna(0.0) \
        .astype(float)
    ext_flat = (gate <= 0.5)
    d = df.join(feats) if variant != "base" else df
    kw = {}
    if variant == "sm2-t15-mh730":
        kw = dict(mtf_sell_max=2.0, trail_pct=15.0, max_hold_days=730)
    led, trades = pt.run(d, GOLD_START, fill="close",
                         cost_rt=0.0012, ext_flat=ext_flat, **kw)
    w = rmap.add_wealth(led)
    return led, trades, w


def gold_ret_from_wealth(w, df):
    """Daily return proxy: d_wealth / lagged xau_thb_bg price (THB pnl
    per THB of gold exposure). Documented approximation — gold books
    carry no equity curve (trade ledger); this is the honest daily
    series for NW-t/DSR."""
    px = df["xau_thb_bg"].astype(float).reindex(w.index)
    denom = px.shift(1).replace(0, np.nan)
    ret = (w["d_wealth"] / denom).fillna(0.0)
    return ret, w


# ---------------------------------------------------------------------------
# cell scoring (mirrors donchian_overlay_eval.score_cell)
# ---------------------------------------------------------------------------

def score_cell(cell_id, freq, gated_ret, base_ret, gated_extra,
               base_extra, n_trials, outdir, ledger_name=None):
    g = perf_stats(gated_ret, freq)
    b = perf_stats(base_ret, freq)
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
    if "bench_ret" in gated_extra:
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
                            "base_eq": (1 + pd.Series(base_ret)
                                        .astype(float)
                                        ).cumprod().values})
        out.to_csv(outdir / ledger_name, index=False)
    return row


# ---------------------------------------------------------------------------
# driver
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", required=True,
                    help="gold-thb-usd-causality data dir")
    ap.add_argument("--out", default=None,
                    help="report output dir")
    ap.add_argument("--skip-x1", action="store_true")
    ap.add_argument("--skip-x2", action="store_true")
    ap.add_argument("--skip-x3", action="store_true")
    a = ap.parse_args()
    data_dir = Path(a.data)

    reg = json.loads((HERE / "strategy-registry.json").read_text())
    base_trials = int(reg["multiple_testing"]["trials"]
                      ["cumulative_scored_variants"])

    outdir = Path(a.out) / "donchian-overlay-ext-2026-12-19" \
        if a.out else None
    if outdir:
        outdir.mkdir(parents=True, exist_ok=True)

    cells = []
    ordinals = []
    n_scored = 0
    sanity = {}
    extras = {}

    def next_ordinal():
        nonlocal n_scored
        n_scored += 1
        return base_trials + n_scored

    # ---- gates ------------------------------------------------------
    gates = {}
    for n in GATE_N:
        gates[f"idx-set100/n{n}"] = gate_pos(data_dir, "set100.csv", n)
        pos = gates[f"idx-set100/n{n}"]
        entries = int(((pos == 1) & (pos.shift(1) == 0))
                      .fillna(False).sum())
        print(f"gate idx-set100 n{n}: on={pos.mean() * 100:.1f}% "
              f"entries={entries}", file=sys.stderr)

    # ================= X1 — sector-mom12-ls ============================
    if not a.skip_x1:
        print("X1: building LS prep (PIT panels)...", file=sys.stderr)
        ledgers, stats0, prep = run_x1(data_dir, gates)
        base_df = ledgers["base"]
        base_ret = x1_ret(base_df)
        base_idx = base_ret.index
        sanity["x1_ls_base"] = {
            "total_ret_pct": stats0.get("total_ret_pct"),
            "sharpe_mo": stats0.get("sharpe_mo"),
            "maxdd_pct": stats0.get("maxdd_pct"),
            "n_months": stats0.get("n_months"),
            "expected": "+205.3%/0.53/-28.3% (v2_realborrow, "
                        "set-sector-ls-v2-2026-12-18)"}
        # bench monthly returns for context (SET buy-hold over the same
        # decision->earn months)
        bench = prep["bench"]
        brows = []
        for _, r in base_df.iterrows():
            d, e = pd.Timestamp(r["date"]), pd.Timestamp(r["earn_month"])
            if d in bench.index and e in bench.index:
                brows.append((d, float(bench.loc[e] / bench.loc[d]
                                       - 1.0)))
        bret = pd.Series(dict(brows))
        base_exp = pd.Series(base_df["invested"].astype(float).values,
                             index=base_ret.index)
        for n in GATE_N:
            dfn = ledgers[n]
            ret = x1_ret(dfn).reindex(base_ret.index).fillna(0.0)
            exp = pd.Series(
                dfn.set_index(pd.to_datetime(dfn["date"]))["invested"]
                .astype(float).reindex(base_ret.index).values,
                index=base_ret.index).fillna(0.0)
            ordn = next_ordinal()
            cells.append(score_cell(
                f"donchian-overlay-ext/x1-sector-mom12-ls/"
                f"idx-set100-n{n}-low20", 12,
                ret, base_ret,
                {"exposure": exp, "idx": base_idx, "bench_ret": bret},
                {"exposure": base_exp, "idx": base_idx,
                 "bench_ret": bret},
                ordn, outdir,
                ledger_name=f"ledger_x1-ls_n{n}.csv"))
            ordinals.append(ordn)
            extras[f"x1_n{n}"] = {
                "invested_months": int(dfn["invested"].sum()),
                "n_months": len(dfn),
                "port_net": dfn[["date", "regime_up", "invested",
                                 "port_gross", "port_net", "eq"]]
                .to_dict("records")}
        extras["x1_base_ledger"] = base_df[
            ["date", "earn_month", "regime_up", "invested", "port_gross",
             "port_net", "eq"]].to_dict("records")

    # ================= X2 — vi-quality-value ==========================
    if not a.skip_x2:
        print("X2: loading VI PIT selections + TR prices...",
              file=sys.stderr)
        vb = vi_module()
        vi = vi_panel_and_cal(vb, data_dir)
        sanity["x2_vi"] = {
            "n_score_dates": len(vi["sel_by_entry"]),
            "n_names": len(vi["names"]),
            "missing_panel": vi["missing_panel"],
            "tr_src_counts": {},
            "expected": "pit:v1abs canonical -0.2% total / +10.4pp "
                        "excess (vi-th-pit-book-tr-2026-12-15)"}
        srcs = {}
        for c in vi["cov"].values():
            srcs[c["src"]] = srcs.get(c["src"], 0) + 1
        sanity["x2_vi"]["tr_src_counts"] = srcs
        # ungated control
        rec0, costs0, tos0 = vi_book_sim(vi["sel_by_entry"], vi["P"],
                                         vi["cal"])
        ret0, nav0 = vi_nav_ret(rec0)
        idx0 = ret0.index
        sanity["x2_vi"]["control_total_ret_pct"] = round(
            (float(nav0.iloc[-1]) - 1.0) * 100, 2)
        sanity["x2_vi"]["control_window"] = [
            str(idx0[0].date()), str(idx0[-1].date())]
        # gate evaluated at each rebalance entry date (close of entry
        # day, causal — position earns from next day)
        entry_dates = sorted(vi["sel_by_entry"].keys())
        for n in GATE_N:
            pos = gates[f"idx-set100/n{n}"]
            gvals = gate_on_at(pos, entry_dates)
            flat_entries = {d for d, v in gvals.items() if v <= 0.5}
            rec, costs, tos = vi_book_sim(vi["sel_by_entry"], vi["P"],
                                          vi["cal"],
                                          flat_entries=flat_entries)
            retg, navg = vi_nav_ret(rec)
            retg = retg.reindex(idx0).fillna(0.0)
            # quarterly book: exposure proxy = share of quarters the
            # gate kept invested (flat-skip is all-or-nothing per
            # rebalance, so day-level exposure is not meaningful)
            n_flat_q = len(flat_entries)
            n_q = len(entry_dates)
            expo_g = 1.0 - n_flat_q / max(n_q, 1)
            expo_b = 1.0
            ordn = next_ordinal()
            cells.append(score_cell(
                f"donchian-overlay-ext/x2-vi-quality-value/"
                f"idx-set100-n{n}-low20-flat-skip", 252,
                retg, ret0,
                {"exposure": pd.Series(expo_g, index=idx0),
                 "idx": idx0},
                {"exposure": pd.Series(expo_b, index=idx0),
                 "idx": idx0},
                ordn, outdir,
                ledger_name=f"ledger_x2-vi_n{n}.csv"))
            ordinals.append(ordn)
            extras[f"x2_n{n}"] = {
                "flat_entry_dates": [str(d.date())
                                     for d in sorted(flat_entries)],
                "n_flat_quarters": n_flat_q, "n_quarters": n_q,
                "gate_on_pct_entries": round(
                    (n_q - n_flat_q) / max(n_q, 1) * 100, 1),
                "nav_records": rec}
        extras["x2_control_nav"] = rec0
        extras["x2_sel_by_entry"] = {
            str(k.date()): v for k, v in
            vi["sel_by_entry"].items()}

    # ================= X3 — gold ======================================
    if not a.skip_x3:
        print("X3: loading gold frames...", file=sys.stderr)
        df = gold_frames(data_dir)
        feats = mtf_mod.mtf_features(df)
        px_bg = df["xau_thb_bg"].astype(float)
        bh_ret = px_bg.pct_change().fillna(0.0)
        # restrict stats window to GOLD_START..CAP
        w_start = pd.Timestamp(GOLD_START)
        bh_ret_w = bh_ret[bh_ret.index >= w_start]
        bh_idx = bh_ret_w.index
        bh_stats = perf_stats(bh_ret_w, 252)
        sanity["x3_gold"] = {
            "window": [str(bh_idx[0].date()), str(bh_idx[-1].date())],
            "buyhold": bh_stats,
            "expected_bh": "xau_thb_bg buy-and-hold"}

        # ---- gate-long-only cells ---------------------------------
        for n in GATE_N:
            pos_gold = te.donchian_position(
                px_bg, n, "donchian-low-20", m=20, start=None)[0] \
                .astype(float)
            net, gross, cost, _px = gold_long_only(df, pos_gold)
            net_w = net[net.index >= w_start].fillna(0.0)
            expo = pos_gold.reindex(net_w.index,
                                    method="ffill").fillna(0.0)
            # base = buy-and-hold over identical window
            ordn = next_ordinal()
            cells.append(score_cell(
                f"donchian-overlay-ext/x3-gold-long-only/"
                f"xau-thb-bg-n{n}-low20", 252,
                net_w, bh_ret_w,
                {"exposure": expo, "idx": net_w.index,
                 "bench_ret": bh_ret_w},
                {"exposure": pd.Series(1.0, index=bh_idx),
                 "idx": bh_idx, "bench_ret": bh_ret_w},
                ordn, outdir,
                ledger_name=f"ledger_x3-longonly_n{n}.csv"))
            ordinals.append(ordn)
            extras[f"x3_longonly_n{n}"] = {
                "pos_on_pct": round(float(expo.mean()) * 100, 1),
                "n_flips": int((pos_gold.diff().abs().fillna(0)
                                > 0).sum())}

        # ---- gate-as-overlay cells --------------------------------
        for n in GATE_N:
            pos_idx = gates[f"idx-set100/n{n}"]
            for variant in ("base", "sm2-t15-mh730"):
                led_b, tr_b, w_b = gold_overlay(df, feats, pos_idx,
                                              variant)
                # ungated control for this variant (canonical run —
                # ext_flat=None is the live default)
                d = df.join(feats) if variant != "base" else df
                kw = {}
                if variant == "sm2-t15-mh730":
                    kw = dict(mtf_sell_max=2.0, trail_pct=15.0,
                              max_hold_days=730)
                led_u, tr_u = pt.run(d, GOLD_START, fill="close",
                                     cost_rt=0.0012, **kw)
                w_u = rmap.add_wealth(led_u)
                ret_g, _ = gold_ret_from_wealth(w_b, df)
                ret_u, _ = gold_ret_from_wealth(w_u, df)
                ret_g = ret_g[ret_g.index >= w_start].fillna(0.0)
                ret_u = ret_u[ret_u.index >= w_start].fillna(0.0)
                idxu = ret_u.index.intersection(ret_g.index)
                ret_g = ret_g.reindex(idxu).fillna(0.0)
                ret_u = ret_u.reindex(idxu).fillna(0.0)
                expo_g = w_b["in_pos"].astype(float).reindex(idxu) \
                    .fillna(0.0)
                expo_u = w_u["in_pos"].astype(float).reindex(idxu) \
                    .fillna(0.0)
                ordn = next_ordinal()
                cells.append(score_cell(
                    f"donchian-overlay-ext/x3-gold-overlay/"
                    f"{variant}/idx-set100-n{n}-low20", 252,
                    ret_g, ret_u,
                    {"exposure": expo_g, "idx": idxu,
                     "bench_ret": bh_ret.reindex(idxu).fillna(0.0)},
                    {"exposure": expo_u, "idx": idxu,
                     "bench_ret": bh_ret.reindex(idxu).fillna(0.0)},
                    ordn, outdir,
                    ledger_name=f"ledger_x3-overlay_{variant}_n{n}.csv"))
                ordinals.append(ordn)
                extras[f"x3_overlay_{variant}_n{n}"] = {
                    "gated": pt.summarize(led_b, tr_b),
                    "ungated": pt.summarize(led_u, tr_u),
                    "wealth_end_gated_thb": round(
                        float(w_b["wealth"].iloc[-1]), 1),
                    "wealth_end_ungated_thb": round(
                        float(w_u["wealth"].iloc[-1]), 1)}

    # ---- assembly ---------------------------------------------------
    result = {
        "schema_version": "donchian-overlay-ext/v1",
        "generated_at": str(pd.Timestamp.now()),
        "card": "trading-donchian-overlay-book-extensions",
        "program": "trading-strategy-evaluation-program",
        "freeze_record": "strategy-registry.json entry "
                         "'donchian-overlay-ext' registered 2026-12-19 "
                         "before first score",
        "scorer": "experiments/trading-strategy-eval/"
                  "donchian_overlay_ext_eval.py",
        "data": {"path": str(data_dir), "cap": CAP,
                 "holdout": HOLDOUT},
        "trials": {
            "cumulative_scored_variants_before": base_trials,
            "scored_this_run": n_scored,
            "cumulative_scored_variants_after": base_trials + n_scored,
            "per_cell_ordinals": ordinals},
        "sanity_base_reproduction": sanity,
        "extras": extras,
        "cells": cells,
    }
    if a.out:
        Path(a.out).mkdir(parents=True, exist_ok=True)
        (Path(a.out) / "donchian-overlay-ext-2026-12-19.json") \
            .write_text(json.dumps(result, indent=1, default=str))
    print(json.dumps({"scored": n_scored,
                      "sanity": {k: v for k, v in sanity.items()},
                      "verdicts": {c["id"]: c["verdict"] for c in cells}},
                     indent=1, default=str))


if __name__ == "__main__":
    main()
