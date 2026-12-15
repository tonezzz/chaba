#!/usr/bin/env python3
"""jh_trail_sweep.py — sensitivity sweep of the trailK_hot overlay
(BEN-2588 follow-up).

trail3_hot was the only rule to beat buy&hold (USD leg, +0.175 logret).
One parameter set out of ~9 tested — multiple-comparison risk is real.
This sweep asks: is the edge a plateau or a lucky point?

Grid per leg:
  K         trail width        {2,3,4,5,7}%
  gate      arm condition      7 variants (ensx&ext @.9 is production)
  reentry   stopped->long rule {peak, cool, retrace, t5, t10}

Metrics per cell: logret, maxDD, calmar, exposure, vs-bh delta, and
split-half deltas (h1/h2) for era-stability. Multiple-comparison
summary: how many cells beat bh, median delta — the honest prior.

Outputs:
  data/jh_trail_sweep.json
  docs/reports/jh-trail-sweep-<date>.md

Run (lab dir on tony-dell):
  .venv/bin/python research/jh_trail_sweep.py
"""
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jh_trade_eval import (LEGS, REENTER, WIN_POST, WIN_PRE, calm_cost,
                           equity_stats, episode_attrib, find_episodes,
                           load_leg)

LAB = Path(__file__).resolve().parent.parent
DATA = LAB / "data"
REPORTS = LAB.parents[1] / "docs" / "reports"

KS = [0.02, 0.03, 0.04, 0.05, 0.07]
REENTRIES = ["peak", "cool", "retrace", "t5", "t10"]


def make_gate(df, name):
    s_e, s_x, s_v = (df["score_ensx_h5"], df["score_ext_h5"],
                     df["score_evt_h5"])
    if name == "ensx&ext@.9":
        return (s_e >= 0.9) & (s_x >= 0.9)
    if name == "ensx@.9":
        return s_e >= 0.9
    if name == "ext@.9":
        return s_x >= 0.9
    if name == "evt&ext@.9":
        return (s_v >= 0.9) & (s_x >= 0.9)
    if name == "ensx&ext@.8":
        return (s_e >= 0.8) & (s_x >= 0.8)
    if name == "ensx|ext@.9":
        return (s_e >= 0.9) | (s_x >= 0.9)
    if name == "always":
        return pd.Series(True, index=df.index)
    raise ValueError(name)


GATES = ["ensx&ext@.9", "ensx@.9", "ext@.9", "evt&ext@.9",
         "ensx&ext@.8", "ensx|ext@.9", "always"]


def trail_pos(df, ret_col, K, gate, reentry):
    """Parameterized trailK_hot. States: long | armed | stopped.
    Gate False -> reset to long (regime cool always re-arms).
    Stopped re-entry rules:
      peak    p > peak at stop time (uptrend resumed)   [production]
      cool    never on price — only gate-off resets    [pure regime]
      retrace p > stop-trigger price * (1+K)            [bounce]
      t5/t10  N trading days after stop-out, at market [time stop]"""
    n = len(df)
    px = (1.0 + df[ret_col]).cumprod().astype(float)
    out = np.ones(n)
    state = "long"
    peak = stop_peak = stop_px = np.nan
    stopped_i = -1
    for i in range(n):
        if not bool(gate.iat[i]):
            state, peak, stop_peak, stopped_i = "long", np.nan, np.nan, -1
            out[i] = 1.0
            continue
        p = float(px.iat[i])
        if state == "long":
            state, peak = "armed", p
            out[i] = 1.0
        elif state == "armed":
            if not np.isnan(peak) and p > peak:
                peak = p
            if p <= peak * (1 - K):
                state, stop_peak, stop_px = "stopped", peak, p
                stopped_i = i
                out[i] = 0.0
            else:
                out[i] = 1.0
        else:  # stopped
            if reentry == "peak":
                re = p > stop_peak
            elif reentry == "retrace":
                re = p > stop_px * (1 + K)
            elif reentry == "t5":
                re = i - stopped_i >= 5
            elif reentry == "t10":
                re = i - stopped_i >= 10
            else:  # cool — only the gate-off branch re-arms
                re = False
            if re:
                state, peak = "armed", p
                out[i] = 1.0
            else:
                out[i] = 0.0
    return pd.Series(out, index=df.index)


def half_deltas(strat, ret):
    """strat-bh logret in each half of the sample."""
    d = (strat - ret).dropna()
    h = len(d) // 2
    return round(float(d.iloc[:h].sum()), 3), round(
        float(d.iloc[h:].sum()), 3)


def eval_cell(df, ret, ret_col, episodes, K, gate_name, reentry):
    gate = make_gate(df, gate_name)
    pos = trail_pos(df, ret_col, K, gate, reentry)
    st = equity_stats(pos, ret)
    eq, strat = st.pop("_eq"), st.pop("_strat")
    _, ep = episode_attrib(df, pos, ret, episodes, len(episodes))
    cc = calm_cost(df, pos, ret, episodes)
    h1, h2 = half_deltas(strat, ret)
    return {"K": K, "gate": gate_name, "reentry": reentry,
            "logret": st["logret"], "maxdd": st["maxdd"],
            "calmar": st["calmar"], "exposure": st["exposure"],
            "turnover": st["turnover"],
            "delta_vs_bh": round(st["logret"] - BHT[ret.name], 4),
            "h1_delta": h1, "h2_delta": h2,
            "ep_saved": ep["n_saved"], "ep_lost": ep["n_lost"],
            "ep_sum_delta": ep["sum_delta"],
            "calm_drag": cc["mean_daily_drag"]}


BHT = {}


def render_md(res):
    L = [f"# Trail-overlay sensitivity sweep — {res['generated']}", ""]
    L.append("Grid: K in {2,3,4,5,7}% x 7 gates x 5 re-entry rules"
             f" = {res['cells_per_leg']} cells/leg. pos[t-1] earns"
             " ret[t] (no lookahead). delta_vs_bh = strat logret minus"
             " buy&hold over full sample; h1/h2 = same delta in each"
             " sample half (era stability).")
    L.append("")
    for leg, r in res["legs"].items():
        L.append(f"## {leg.upper()} leg — bh logret {r['bh_logret']},"
                 f" {r['n_cells']} cells, {r['n_beat_bh']} beat bh"
                 f" ({r['pct_beat']:.0f}%), median delta"
                 f" {r['median_delta']:+.3f}")
        L.append("")
        L.append("| K | gate | reentry | logret | Δbh | maxDD | calmar"
                 " | expo | h1Δ | h2Δ | epΔ |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|")
        for c in r["top"]:
            L.append(f"| {c['K']*100:.0f}% | {c['gate']} | {c['reentry']}"
                     f" | {c['logret']:+.3f} | {c['delta_vs_bh']:+.3f}"
                     f" | {c['maxdd']} | {c['calmar']}"
                     f" | {c['exposure']} | {c['h1_delta']:+.3f}"
                     f" | {c['h2_delta']:+.3f} | {c['ep_sum_delta']:+.3f} |")
        L.append("")
        # neighbourhood of the production config
        prod = [c for c in r["cells"]
                if c["K"] == 0.03 and c["gate"] == "ensx&ext@.9"]
        if prod:
            L.append("**Production config neighbourhood"
                     " (K=3%, ensx&ext@.9):**")
            L.append("")
            L.append("| reentry | Δbh | maxDD | calmar | expo | h1Δ | h2Δ |")
            L.append("|---|---|---|---|---|---|---|")
            for c in sorted(prod, key=lambda x: -x["delta_vs_bh"]):
                L.append(f"| {c['reentry']} | {c['delta_vs_bh']:+.3f}"
                         f" | {c['maxdd']} | {c['calmar']}"
                         f" | {c['exposure']} | {c['h1_delta']:+.3f}"
                         f" | {c['h2_delta']:+.3f} |")
            L.append("")
    L.append("_generated by research/jh_trail_sweep.py — synthetic"
             " overlay grid on OOS scores; no costs/slippage; best-of-"
             f"{res['cells_per_leg']} selection bias applies to 'top'"
             " rows — judge by beat-rate and h1/h2 consistency, not"
             " the max._")
    return "\n".join(L) + "\n"


def main():
    legs = {}
    for leg, (csv_name, ret_col) in LEGS.items():
        df = load_leg(csv_name, ret_col)
        ret = df[ret_col]
        episodes = find_episodes(df, ret_col)
        BHT[ret_col] = equity_stats(
            pd.Series(np.ones(len(df)), index=df.index), ret)["logret"]
        cells = []
        for K in KS:
            for g in GATES:
                for re_ in REENTRIES:
                    cells.append(eval_cell(df, ret, ret_col, episodes,
                                           K, g, re_))
        deltas = [c["delta_vs_bh"] for c in cells]
        legs[leg] = {
            "csv": csv_name, "n_rows": len(df),
            "n_episodes": len(episodes), "bh_logret": BHT[ret_col],
            "cells": cells, "n_cells": len(cells),
            "n_beat_bh": sum(1 for d in deltas if d > 0),
            "pct_beat": round(100 * sum(1 for d in deltas if d > 0)
                              / len(deltas), 1),
            "median_delta": round(float(np.median(deltas)), 4),
            "top": sorted(cells, key=lambda c: -c["delta_vs_bh"])[:15],
        }
        print(f"{leg}: {len(cells)} cells, "
              f"{legs[leg]['n_beat_bh']} beat bh, "
              f"median delta {legs[leg]['median_delta']:+.3f}",
              flush=True)
    res = {"generated": str(date.today()),
           "cells_per_leg": len(KS) * len(GATES) * len(REENTRIES),
           "legs": legs}
    (DATA / "jh_trail_sweep.json").write_text(json.dumps(res, indent=2))
    md = render_md(res)
    md_out = REPORTS / f"jh-trail-sweep-{res['generated']}.md"
    md_out.parent.mkdir(parents=True, exist_ok=True)
    md_out.write_text(md)
    print(f"jh_trail_sweep -> {DATA/'jh_trail_sweep.json'}, {md_out}")


if __name__ == "__main__":
    main()
