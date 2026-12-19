#!/usr/bin/env python3
"""Trendline God family phase-2 scorer — card
trading-trendline-phase2-t3-sensitivities (OPS-2723).

Phase-2 gate assessment (recorded BEFORE scoring per card spec):
phase-1 T1 verdict INCUBATE-FORWARD (not falsified — mechanism
verifiably engages, no demonstrated excess) + OPS-2708
donchian-overlay produced 4 incubate-forward risk-overlay cells on
the same frozen T1 machinery = GATE MET. T3 canonical may now score.

Scope — all pre-registered in strategy-registry.json:

  * trend-pivot-trendline canonical cell x 3 index expressions = 3
    scored variants (5-bar fractal pivots, 2-pivot anchor, break
    entry, pivot-low exit; retest entry NOT scored — declared
    variant, not canonical).
  * Declared sensitivities from pending_pre_registrations:
      - top-decile funnel cohort on basket legs: T1 6 + T2 2 = 8
      - pre-2016 index history on index legs: T1 18 + T2 6 = 24
    = 32 sensitivity cells (Tony directive "all candidates" — the
    phase-0 freeze declares them for T1 AND T2 and does not
    condition them on verdict, so the full declared set runs).

Total 35 newly scored variants; trials.cumulative_scored_variants
1159 -> 1194 (per-cell ordinals under counter_rule).

Contract unchanged: trendline_eval.py machinery; PIT universe;
0.15%/side; split-half 2021-01-01; NW-t lag 5; per-cell DSR vs
trials at own ordinal; scored window hard-capped 2026-12-18 —
holdout 2026-12-19 -> 2027-06-30 untouched.

Run (needs pandas/numpy; data is gitignored — point --data at the
shared data tier or the exec checkout):

  python experiments/trading-strategy-eval/trendline_eval_phase2.py \
    --data $DATA_DIR/gold-thb-usd-causality/data \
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
sys.path.insert(0, str(ROOT.parent / "gold-thb-usd-causality" / "live"))

import score_wave1 as sw  # noqa: E402
import deflated_sharpe as ds  # noqa: E402
import trendline_eval as te  # noqa: E402

REGISTERED = te.REGISTERED          # 2026-12-19 family freeze date
HOLDOUT_START = te.HOLDOUT_START
HOLDOUT_END = te.HOLDOUT_END
START = te.START                    # 2016-01-04 canonical window
HIST_START = "1990-01-01"           # pre-2016 index sensitivity start
SENS_DECILE = "decile-cohort"
SENS_PRE2016 = "pre2016-index-window"


def t1_cells():
    return [(n, ex, te.T1_EXIT_M.get(ex)) for n in te.T1_N
            for ex in te.T1_EXITS]


def build_plan():
    """Ordered list of (cell_id, family, kind, expr, params,
    sensitivity, callable-spec) — deterministic for ordinal
    assignment."""
    plan = []
    # 1) T3 canonical — 3 index expressions
    for expr in te.INDEX_CSV:
        plan.append({
            "id": te.cell_id("trend-pivot-trendline", expr, "canonical"),
            "family": "trend-pivot-trendline", "engine": "pivot",
            "expr": expr, "params": "canonical",
            "sensitivity": "canonical"})
    # 2) decile-cohort sensitivity — basket legs only (index legs do
    #    not use the funnel; re-scoring them would be identical
    #    re-scores, not new variants)
    for n, ex, m in t1_cells():
        plan.append({
            "id": te.cell_id("trend-donchian", "basket-ew",
                             f"n{n}-{ex}") + "@" + SENS_DECILE,
            "family": "trend-donchian", "engine": "donchian",
            "expr": "basket-ew", "params": f"n{n}-{ex}",
            "sensitivity": SENS_DECILE, "n": n, "exit": ex, "m": m})
    for L in te.T2_L:
        plan.append({
            "id": te.cell_id("trend-regression-channel", "basket-ew",
                             f"L{L}") + "@" + SENS_DECILE,
            "family": "trend-regression-channel", "engine": "regchannel",
            "expr": "basket-ew", "params": f"L{L}",
            "sensitivity": SENS_DECILE, "L": L})
    # 3) pre-2016 index sensitivity — index legs only (declared
    #    +18 T1 / +6 T2; basket legs NOT declared for this window)
    for expr in te.INDEX_CSV:
        for n, ex, m in t1_cells():
            plan.append({
                "id": te.cell_id("trend-donchian", expr,
                                 f"n{n}-{ex}") + "@" + SENS_PRE2016,
                "family": "trend-donchian", "engine": "donchian",
                "expr": expr, "params": f"n{n}-{ex}",
                "sensitivity": SENS_PRE2016, "n": n, "exit": ex, "m": m})
        for L in te.T2_L:
            plan.append({
                "id": te.cell_id("trend-regression-channel", expr,
                                 f"L{L}") + "@" + SENS_PRE2016,
                "family": "trend-regression-channel",
                "engine": "regchannel", "expr": expr, "params": f"L{L}",
                "sensitivity": SENS_PRE2016, "L": L})
    return plan


def score_cell(cell, ctx):
    """Run one declared cell -> (ledger_df, n_entries)."""
    eng, expr = cell["engine"], cell["expr"]
    sens = cell["sensitivity"]
    if sens == SENS_DECILE:
        start = START
        pan, cohorts, B, B_close, B_atr = ctx["decile"]
        if eng == "donchian":
            pos, trades = te.donchian_position(
                B_close["close"], cell["n"], cell["exit"], m=cell["m"],
                atr=B_atr, start=start)
        else:
            pos, trades = te.regchannel_position(B_close["close"],
                                                 cell["L"], start=start)
        led = te.run_basket(pan, cohorts, B, pos, start, ctx["end"])
    elif sens == SENS_PRE2016:
        start = HIST_START
        df = ctx["index"][expr]
        atr = ctx["index_atr"][expr]
        if eng == "donchian":
            pos, trades = te.donchian_position(
                df["close"], cell["n"], cell["exit"], m=cell["m"],
                atr=atr, start=start)
        elif eng == "regchannel":
            pos, trades = te.regchannel_position(df["close"], cell["L"],
                                                 start=start)
        else:
            raise ValueError(f"bad engine {eng} for index expr")
        led, _ = te.score_expression_single(ctx["data_dir"], expr, pos,
                                            start, ctx["end"])
    else:  # canonical T3
        start = START
        df = ctx["index"][expr]
        pos, trades = te.pivot_trendline_position(df, start=start)
        led, _ = te.score_expression_single(ctx["data_dir"], expr, pos,
                                            start, ctx["end"])
    n_entries = sum(1 for t in trades if t["side"] == "BUY")
    return led, n_entries


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", required=True,
                    help="gold-thb-usd-causality data dir")
    ap.add_argument("--out", default=None,
                    help="report output dir (scorecards + ledgers)")
    a = ap.parse_args()
    data_dir = Path(a.data)

    reg = json.loads((ROOT / "strategy-registry.json").read_text())
    base_trials = int(reg["multiple_testing"]["trials"]
                      ["cumulative_scored_variants"])

    # ---- panels (once) -------------------------------------------------
    pan = te.load_funnel_panels(data_dir)
    cap = (pd.Timestamp(HOLDOUT_START) - pd.Timedelta(days=1)).date()
    data_end = min(pan["cal"][-1].date(), cap)
    end = str(data_end)
    # decile funnel -> basket index (the declared cohort sensitivity)
    cohorts_d = te.compute_cohorts(pan, 0.10)
    B_d, _, _, _ = te.build_basket_index(pan, cohorts_d)
    B_d_atr = te.atr14(pd.DataFrame({"close": B_d}))
    pan["bench_close"] = pd.read_csv(data_dir / te.BENCH_CAL,
                                     parse_dates=["date"]) \
        .set_index("date")["close"].astype(float).sort_index()
    index = {e: te.load_index(data_dir, csv)
             for e, csv in te.INDEX_CSV.items()}
    index_atr = {e: te.atr14(df) for e, df in index.items()}
    ctx = {"data_dir": data_dir, "end": end,
           "decile": (pan, cohorts_d, B_d,
                      pd.DataFrame({"close": B_d}), B_d_atr),
           "index": index, "index_atr": index_atr}

    plan = build_plan()
    assert len(plan) == 35, f"expected 35 declared cells, got {len(plan)}"

    outdir = Path(a.out) / "trendline-phase2" if a.out else None
    cards, ledger_map = [], {}
    for i, cell in enumerate(plan):
        led, n_entries = score_cell(cell, ctx)
        if led.empty:
            continue
        metrics = sw.equity_metrics(led, 1.0)
        bser = pd.Series(led["bench_eq"].astype(float).values,
                         index=pd.to_datetime(led["date"]))
        metrics = te.enrich_metrics(led, bser, metrics)
        metrics["n_signal_entries"] = n_entries
        metrics["sensitivity"] = cell["sensitivity"]
        metrics["dsr"] = te.dsr_block(led, base_trials + i + 1)
        metrics["cost_model"] = ("0.15%/side per |dw| on flips; basket "
                                 "legs add monthly cohort turnover")
        wend = str(pd.to_datetime(led["date"]).iloc[-1].date())
        verified = wend < REGISTERED
        vreasons = [f"evaluation window ends {wend}, before registry "
                    f"registration {REGISTERED}",
                    f"scored window capped at {cap}; forward holdout "
                    f"{HOLDOUT_START} -> {HOLDOUT_END} reserved for "
                    "paper accumulation"]
        cards.append({
            "id": cell["id"],
            "name": cell["id"],
            "wave": 2,
            "phase": 2,
            "horizon": "H2-weeks-to-H3-months",
            "status": "scored-phase2",
            "registered": REGISTERED,
            "holdout_start": HOLDOUT_START,
            "holdout_end": HOLDOUT_END,
            "definition_hash": "see strategy-registry.json entry",
            "evidence": metrics,
            "verdict": {"state": "scored-phase2",
                        "reasons": ["phase-2 discovery score — "
                                    "verdict belongs to the wave-2 "
                                    "tournament + forward paper"],
                        "caveats": ["insample-only until forward "
                                    "paper holdout accrues",
                                    "index legs are price-return "
                                    "series (no TR index exists)"]},
            "verification": {
                "state": "verified" if verified else "insample-only",
                "reasons": vreasons,
            },
        })
        ledger_map[cell["id"]] = led

    if outdir:
        outdir.mkdir(parents=True, exist_ok=True)
        (outdir / "trendline-scorecards.json").write_text(
            json.dumps({"schema_version":
                        "trading-strategy-scorecard/v1",
                        "generated_at": str(pd.Timestamp.now()),
                        "phase": 2,
                        "data": {"path": str(data_dir),
                                 "end": str(pan["cal"][-1].date()),
                                 "scored_window_end": end,
                                 "holdout_start": HOLDOUT_START,
                                 "holdout_end": HOLDOUT_END},
                        "gate": ("MET 2026-12-19 — phase-1 T1 "
                                 "INCUBATE-FORWARD (not falsified) + "
                                 "OPS-2708 donchian-overlay "
                                 "incubate-forward cells on the same "
                                 "frozen T1 machinery"),
                        "strategies": cards}, indent=1))
        for sid, led in ledger_map.items():
            led.to_csv(outdir / f"ledger_{sid.replace('/', '_')}.csv",
                       index=False)
        md = ["# Trendline family scorecards (phase 2)\n",
              "Gate: MET — T1 incubate-forward + OPS-2708 overlay "
              "incubate cells.\n"]
        for c in cards:
            ev = c["evidence"]
            md.append(
                f"- `{c['id']}` [{ev.get('sensitivity')}]: "
                f"{ev.get('total_ret_pct')}% "
                f"CAGR {ev.get('cagr_pct')}% Sharpe "
                f"{ev.get('sharpe')} maxDD {ev.get('maxdd_pct')}% "
                f"vs bench {ev['benchmark']['total_ret_pct']}% "
                f"NWt {ev.get('nw_t_active_lag5')} "
                f"DSR {((ev.get('dsr') or {}).get('dsr'))}")
        (outdir / "trendline-scorecards.md").write_text("\n".join(md))
    print(json.dumps({"scored": len(cards),
                      "base_trials": base_trials,
                      "last_ordinal": base_trials + len(cards),
                      "out": str(outdir) if outdir else None}, indent=1))


if __name__ == "__main__":
    main()
