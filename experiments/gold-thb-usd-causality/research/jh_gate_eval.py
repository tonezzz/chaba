#!/usr/bin/env python3
"""jh_gate_eval.py — evt-saturation gate A/B (BEN-2588 follow-up).

score_evt saturates at 1.0 through persistent high-vol regimes:
p_evt's ceiling is structural (h * zeta ~ 0.25 when thr/rv20 < u_e),
so trailing_pct pins at 1.0 for weeks-months. ensx=max(evt,ext)
inherits the pin — 34.5% of all days >=0.9; the evt component stops
discriminating exactly when vol regimes persist.

Consumers use GATES (conjunctions), not raw scores — so this eval
A/Bs gate definitions driving trail3_cool (K=3%, cool re-entry) over
full history per leg: delta_vs_bh, exposure, hot-day fraction,
split-half deltas, episode saved/lost.

Gate candidates:
  ensx&ext      production: ensx>=.9 AND ext>=.9
  ext           ext>=.9 alone (ablation: is evt needed?)
  evt&ext_fresh evt>=.9 AND ext>=.9 AND streak_evt<=30
  evt&ext_perst evt>=.9 AND ext>=.9 AND streak_evt>=5 (anti-flicker)
  emp&ext       emp>=.9 AND ext>=.9 (emp substitute — finer granularity)
  lr&ext        score_h5>=.9 AND ext>=.9 (LR primary substitute)
  evtD&ext      streak-decayed evt>=.9 AND ext>=.9
                evt_eff = score_evt * clip(1-(streak-15)/45, .3, 1)

Plus score-level window_metrics (lift/recall@0.9/prec@0.9/hot%) for
each gate's "fire" condition on full history and last 500 rows.

Outputs: data/jh_gate_eval.json + docs/reports/jh-gate-eval-<date>.md
Run on tony-dell lab dir: .venv/bin/python research/jh_gate_eval.py
"""
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "live"))

from jh_live_eval import add_abs2_label, window_metrics  # noqa: E402
from jh_trade_eval import (LEGS, calm_cost, episode_attrib,  # noqa: E402
                           equity_stats, find_episodes, load_leg)
from trail_overlay import trail_frame  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
REPORTS = Path(__file__).resolve().parents[2] / "docs" / "reports"
K = 0.03
REENTRY = "cool"
FRESH_MAX = 30
PERSIST_MIN = 5
DECAY_START, DECAY_SPAN, DECAY_FLOOR = 15, 45, 0.3


def _s(df, col):
    return df[col] if col in df.columns else pd.Series(np.nan,
                                                       index=df.index)


def make_gates(df):
    ensx = _s(df, "score_ensx_h5")
    ext = _s(df, "score_ext_h5")
    evt = _s(df, "score_evt_h5")
    emp = _s(df, "score_emp_h5")
    lr = _s(df, "score_h5")
    stk = _s(df, "streak_evt_h5").fillna(0)
    hot9 = lambda s: s >= 0.9  # noqa: E731
    evt_eff = evt * np.clip(1 - (stk - DECAY_START) / DECAY_SPAN,
                            DECAY_FLOOR, 1.0)
    return {
        "ensx&ext": hot9(ensx) & hot9(ext),
        "ext": hot9(ext),
        "evt&ext_fresh": hot9(evt) & hot9(ext) & (stk <= FRESH_MAX),
        "evt&ext_perst": hot9(evt) & hot9(ext) & (stk >= PERSIST_MIN),
        "emp&ext": hot9(emp) & hot9(ext),
        "lr&ext": hot9(lr) & hot9(ext),
        "evtD&ext": hot9(evt_eff) & hot9(ext),
    }, {"evt_eff": evt_eff}


def half_deltas(strat, ret):
    d = (strat - ret).dropna()
    h = len(d) // 2
    return round(float(d.iloc[:h].sum()), 3), round(
        float(d.iloc[h:].sum()), 3)


def eval_leg(csv_name, ret_col):
    df = load_leg(csv_name, ret_col)
    ret = df[ret_col]
    df["y"] = add_abs2_label(ret)
    episodes = find_episodes(df, ret_col)
    gates, extras = make_gates(df)
    # bh reference
    pos_bh = pd.Series(np.ones(len(df)), index=df.index)
    bh = equity_stats(pos_bh, ret)["logret"]
    out = {"csv": csv_name, "n_rows": len(df), "bh_logret": bh,
           "gates": {}}
    for name, gate in gates.items():
        fr = trail_frame(df, ret_col, K, REENTRY, gate=gate)
        pos = fr["pos"]
        st = equity_stats(pos, ret)
        eq, strat = st.pop("_eq"), st.pop("_strat")
        _, ep = episode_attrib(df, pos, ret, episodes, len(episodes))
        h1, h2 = half_deltas(strat, ret)
        out["gates"][name] = {
            "logret": st["logret"], "maxdd": st["maxdd"],
            "calmar": st["calmar"], "exposure": st["exposure"],
            "delta_vs_bh": round(st["logret"] - bh, 4),
            "h1_delta": h1, "h2_delta": h2,
            "hot_frac": round(float(gate.mean()), 4),
            "ep_saved": ep["n_saved"], "ep_lost": ep["n_lost"],
            "ep_sum_delta": ep["sum_delta"],
        }
    # score-level discrimination for the fire condition (full + last500)
    out["score_metrics"] = {}
    cand_scores = dict(gates)
    cand_scores.update(extras)
    for name, g in cand_scores.items():
        # use the gate/score series itself as the "score" for window_metrics
        sig = g if g.dtype == bool else g.astype(float)
        full = window_metrics(sig, df["y"])
        sub = df.tail(500)
        sig_r = sig.loc[sub.index]
        recent = window_metrics(sig_r, sub["y"])
        out["score_metrics"][name] = {"full": full, "recent500": recent}
    return out


def render_md(res):
    L = [f"# Jump-hazard gate A/B — evt saturation — {res['generated']}",
         "",
         "trail3_cool (K=3%, cool re-entry) driven by each gate; "
         "pos[t-1] earns ret[t]. delta_vs_bh over full sample; "
         "h1/h2 = split-half deltas (era stability).", ""]
    for leg, r in res["legs"].items():
        L.append(f"## {leg.upper()} leg — bh {r['bh_logret']:+.3f}")
        L.append("")
        L.append("| gate | Δbh | logret | maxDD | calmar | expo | "
                 "hot% | h1Δ | h2Δ | ep saved/lost | epΔ |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|")
        for name, m in sorted(r["gates"].items(),
                              key=lambda x: -x[1]["delta_vs_bh"]):
            L.append(f"| {name} | {m['delta_vs_bh']:+.3f} "
                     f"| {m['logret']:+.3f} | {m['maxdd']} "
                     f"| {m['calmar']} | {m['exposure']} "
                     f"| {m['hot_frac']*100:.1f}% "
                     f"| {m['h1_delta']:+.3f} | {m['h2_delta']:+.3f} "
                     f"| {m['ep_saved']}/{m['ep_lost']} "
                     f"| {m['ep_sum_delta']:+.3f} |")
        L.append("")
    L.append("_generated by research/jh_gate_eval.py — synthetic "
             "gate grid on OOS scores; no costs; best-of-N selection "
             "bias applies._")
    return "\n".join(L) + "\n"


def main():
    legs = {leg: eval_leg(c, r) for leg, (c, r) in LEGS.items()}
    res = {"generated": str(date.today()), "legs": legs}
    (DATA / "jh_gate_eval.json").write_text(json.dumps(res, indent=2))
    md = render_md(res)
    md_out = REPORTS / f"jh-gate-eval-{res['generated']}.md"
    md_out.parent.mkdir(parents=True, exist_ok=True)
    md_out.write_text(md)
    print(f"jh_gate_eval -> {DATA/'jh_gate_eval.json'}, {md_out}")


if __name__ == "__main__":
    main()
