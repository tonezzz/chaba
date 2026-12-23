#!/usr/bin/env python3
"""jh_trade_eval.py — trade-level P&L eval of regime->position rules
(OPS-2584; feeds the OPS-2437 late-January decision).

The gauge outputs regime probability, not timing. This script answers
the profit question: simulate daily position rules driven by the
production hazard scores over the full history, per leg, and measure
net P&L — including the insurance premium paid in missed rallies.

Timing convention (no lookahead): score s[t] is known at close t; the
position chosen at t earns leg return r[t+1]. Implemented as
pos.shift(1) * ret.

Rules (position in {0, 0.5, 1}):
  bh          always long (baseline)
  ensx_off    flat when score_ensx_h5>=0.9 AND score_ext_h5>=0.9;
              re-enter when score_ensx_h5 < re (hysteresis)
  ext_off     flat when score_ext_h5>=0.9 alone (ablation: is the
              union needed, or does extension suffice?)
  evt_off     flat when score_evt_h5>=0.9 AND score_ext_h5>=0.9
              (ablation: is evt needed?)
  ensx_half   0.5 under the ensx_off condition (half-size variant)
  emp_off     flat when score_emp_h5>=0.9 (emp-family ablation)

Metrics per rule x leg: total logret, ann. vol, maxDD, exposure,
turnover (position changes), and per-episode attribution: equity
delta vs bh inside [onset-10, onset+30] for EVERY detected episode
(top--top cap, default all). Plus calm-cost: mean daily strat-bh
return on hot days that are NOT inside any episode window.

Outputs:
  data/jh_trade_eval.json
  docs/reports/jh-trade-eval-<date>.md

Run (lab dir on tony-dell):
  .venv/bin/python research/jh_trade_eval.py [--top 50]
"""
import argparse
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

LAB = Path(__file__).resolve().parent.parent
DATA = LAB / "data"
REPORTS = LAB.parents[1] / "docs" / "reports"

LEGS = {
    "usd": ("jump_hazard_abs2.csv", "xau_ret"),
    "thb": ("jump_hazard_thb_abs2.csv", "xaut_ret"),
}
HOT = 0.9
REENTER = 0.7          # hysteresis: re-arm below this ensx score
WIN_PRE, WIN_POST = 10, 30   # episode attribution window (trading rows)


def load_leg(csv_name, ret_col):
    df = pd.read_csv(DATA / csv_name, parse_dates=["date"])
    # label (same recipe as jh_live_eval)
    r = df[ret_col]
    fwd = r.abs().shift(-1)[::-1].rolling(5).max()[::-1]
    df["y"] = (fwd > r.abs().quantile(0.98)).astype(float)
    df.loc[df.index[-5:], "y"] = np.nan
    return df


def find_episodes(df, ret_col, gap_rows=10):
    r = df[ret_col].abs()
    thr = r.quantile(0.98)
    pos = df.index[r >= thr].tolist()
    clusters = []
    for p in pos:
        if clusters and p - clusters[-1][-1] <= gap_rows:
            clusters[-1].append(p)
        else:
            clusters.append([p])
    return [{"onset_pos": int(c[0]), "onset": str(df.loc[c[0], "date"].date()),
             "peak": round(float(r.loc[c].max()), 4)} for c in clusters]


def pos_rule(df, rule, ret_col="xau_ret"):
    """Daily position series (0/0.5/1) indexed like df. NaN score -> not
    hot (conservative: rules only fire on observed heat). All exit
    rules share hysteresis: once out, re-enter when the gate score
    falls below REENTER."""
    n = len(df)
    if rule == "bh":
        return pd.Series(np.ones(n), index=df.index)
    if rule.startswith("trail"):
        # trailK_hot / trailK_always — non-directional risk overlay
        # (BEN-2588): while the gate is hot, stay long but armed with a
        # -K% trailing stop from the running peak; a stop-out exits until
        # price recovers above the stopped-from peak (uptrend resumes)
        # or the regime cools. trailK_always = stop armed unconditionally
        # (control: does conditioning on the regime add anything?).
        K = int(rule[5]) / 100.0
        hot = (pd.Series(True, index=df.index) if rule.endswith("_always")
               else ((df["score_ensx_h5"] >= HOT)
                     & (df["score_ext_h5"] >= HOT)))
        px = (1.0 + df[ret_col]).cumprod().astype(float)
        out = np.ones(n)
        state = "long"           # long | armed | stopped
        peak = stop_peak = np.nan
        for i in range(n):
            if not bool(hot.iat[i]):
                state, peak, stop_peak = "long", np.nan, np.nan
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
                    state, stop_peak = "stopped", peak
                    out[i] = 0.0
                else:
                    out[i] = 1.0
            else:  # stopped — re-enter when price reclaims the peak
                if p > stop_peak:    # uptrend resumed
                    state, peak = "armed", p
                    out[i] = 1.0
                else:
                    out[i] = 0.0
        return pd.Series(out, index=df.index)
    if rule in ("ensx_off", "ensx_half"):
        enter = ((df["score_ensx_h5"] >= HOT)
                 & (df["score_ext_h5"] >= HOT))
        gate = df["score_ensx_h5"]
        out_val = 0.0 if rule == "ensx_off" else 0.5
    elif rule == "ext_off":
        enter = df["score_ext_h5"] >= HOT
        gate = df["score_ext_h5"]
        out_val = 0.0
    elif rule == "evt_off":
        enter = ((df["score_evt_h5"] >= HOT)
                 & (df["score_ext_h5"] >= HOT))
        gate = df["score_ensx_h5"]
        out_val = 0.0
    elif rule == "emp_off":
        enter = df["score_emp_h5"] >= HOT
        gate = df["score_emp_h5"]
        out_val = 0.0
    else:
        raise ValueError(f"unknown rule {rule}")
    state = False
    out = np.ones(n)
    for i in range(n):
        if state:
            if gate.iat[i] < REENTER:
                state = False
        elif bool(enter.iat[i]):
            state = True
        out[i] = out_val if state else 1.0
    return pd.Series(out, index=df.index)


def equity_stats(pos, ret):
    """pos[t-1] earns ret[t]; NaN pos -> 1.0 (unscored warmup = long)."""
    p = pos.fillna(1.0).clip(0, 1)
    strat = (p.shift(1).fillna(1.0) * ret).dropna()
    eq = np.exp(strat.cumsum())
    dd = (eq / eq.cummax() - 1).min()
    yrs = len(strat) / 252.0
    ann = float(strat.sum()) / yrs if yrs else 0.0
    return {
        "logret": round(float(strat.sum()), 4),
        "ann_vol": round(float(strat.std() * np.sqrt(252)), 4),
        "maxdd": round(float(dd), 4),
        "calmar": round(ann / abs(dd), 3) if dd else None,
        "exposure": round(float(p.mean()), 3),
        "turnover": round(float((p.diff().abs() > 0).mean()), 4),
        "_eq": eq, "_strat": strat,
    }


def episode_attrib(df, pos, ret, episodes, top):
    """Per-episode: strat-vs-bh logret delta inside [onset-10,+30]."""
    p = pos.fillna(1.0).clip(0, 1)
    strat = (p.shift(1).fillna(1.0) * ret)
    bh = ret
    eps = sorted(episodes, key=lambda e: -e["peak"])[:top]
    rows = []
    for e in eps:
        lo, hi = e["onset_pos"] - WIN_PRE, e["onset_pos"] + WIN_POST
        lo, hi = max(0, lo), min(len(df) - 1, hi)
        if hi <= lo:
            continue
        d = float((strat.iloc[lo:hi] - bh.iloc[lo:hi]).sum())
        rows.append({"onset": e["onset"], "peak": e["peak"],
                     "delta_logret": round(d, 4)})
    saved = [r["delta_logret"] for r in rows if r["delta_logret"] > 0]
    lost = [r["delta_logret"] for r in rows if r["delta_logret"] < 0]
    return rows, {
        "episodes": len(rows),
        "sum_delta": round(sum(r["delta_logret"] for r in rows), 3),
        "n_saved": len(saved), "n_lost": len(lost),
        "median_delta": round(float(np.median(
            [r["delta_logret"] for r in rows])), 4) if rows else None,
    }


def calm_cost(df, pos, ret, episodes):
    """Mean daily (strat-bh) return on days where pos<1 outside every
    episode window — the whipsaw/insurance premium."""
    p = pos.fillna(1.0).clip(0, 1)
    strat = (p.shift(1).fillna(1.0) * ret)
    diff = (strat - ret)
    in_ep = np.zeros(len(df), dtype=bool)
    for e in episodes:
        lo = max(0, e["onset_pos"] - WIN_PRE)
        hi = min(len(df), e["onset_pos"] + WIN_POST + 1)
        in_ep[lo:hi] = True
    mask = (p < 1.0) & (~in_ep)
    mask = mask.fillna(False)
    vals = diff[mask & diff.notna()]
    return {"days_outside_eps": int(mask.sum()),
            "mean_daily_drag": round(float(vals.mean()), 6)
            if len(vals) else None,
            "total_drag": round(float(vals.sum()), 4) if len(vals) else 0}


def eval_leg(csv_name, ret_col, rules, top):
    df = load_leg(csv_name, ret_col)
    ret = df[ret_col]
    episodes = find_episodes(df, ret_col)
    out = {"csv": csv_name, "n_rows": len(df),
           "n_episodes": len(episodes), "rules": {}}
    for rule in rules:
        pos = pos_rule(df, rule, ret_col)
        st = equity_stats(pos, ret)
        eq, strat = st.pop("_eq"), st.pop("_strat")
        ep_rows, ep_sum = episode_attrib(df, pos, ret, episodes, top)
        cc = calm_cost(df, pos, ret, episodes)
        st["episodes"] = ep_sum
        st["calm_cost"] = cc
        st["per_episode"] = ep_rows
        out["rules"][rule] = st
    return out


def render_md(res, top):
    L = [f"# Jump-hazard trade eval — {res['generated']}", ""]
    L.append("Position rules on production scores; pos[t-1] earns"
             " ret[t] (no lookahead). `bh` = always long baseline."
             f" Episode attribution window [{WIN_PRE},+{WIN_POST}]d;"
             f" top {top} episodes by peak |ret|.")
    L.append("")
    for leg, r in res["legs"].items():
        L.append(f"## {leg.upper()} leg — {r['n_rows']} rows,"
                 f" {r['n_episodes']} episodes")
        L.append("")
        L.append("| rule | logret | ann_vol | maxDD | calmar | exposure |"
                 " turnover | ep_saved | ep_lost | ΣΔep | calm_drag/d |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|")
        for rule, m in r["rules"].items():
            ep = m["episodes"]; cc = m["calm_cost"]
            L.append(f"| {rule} | {m['logret']:+.3f} | {m['ann_vol']}"
                     f" | {m['maxdd']} | {m.get('calmar')}"
                     f" | {m['exposure']} | {m['turnover']}"
                     f" | {ep['n_saved']} | {ep['n_lost']}"
                     f" | {ep['sum_delta']:+.3f}"
                     f" | {cc['mean_daily_drag']} |")
        L.append("")
        # worst/best episode deltas for the lead rule
        lead = "ensx_off"
        if lead in r["rules"]:
            pe = r["rules"][lead]["per_episode"]
            if pe:
                worst = sorted(pe, key=lambda x: x["delta_logret"])[:3]
                best = sorted(pe, key=lambda x: -x["delta_logret"])[:3]
                L.append(f"**{lead}** worst episodes: " + "; ".join(
                    f"{e['onset']} {e['delta_logret']:+.3f}"
                    for e in worst))
                L.append(f"**{lead}** best episodes: " + "; ".join(
                    f"{e['onset']} {e['delta_logret']:+.3f}"
                    for e in best))
                L.append("")
    L.append("_generated by research/jh_trade_eval.py — synthetic"
             " position rules on OOS scores; not a trading system,"
             " no costs/slippage._")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=50)
    ap.add_argument("--rules", default="bh,ensx_off,ext_off,evt_off,"
                                        "ensx_half,emp_off,"
                                        "trail3_hot,trail5_hot,trail3_always")
    ap.add_argument("--json-out", default=str(DATA / "jh_trade_eval.json"))
    ap.add_argument("--md-out", default=None)
    args = ap.parse_args()
    rules = [r.strip() for r in args.rules.split(",") if r.strip()]
    res = {"generated": str(date.today()), "top": args.top,
           "legs": {leg: eval_leg(c, r, rules, args.top)
                    for leg, (c, r) in LEGS.items()}}
    Path(args.json_out).write_text(json.dumps(res, indent=2))
    md_out = Path(args.md_out) if args.md_out else (
        REPORTS / f"jh-trade-eval-{res['generated']}.md")
    md_out.parent.mkdir(parents=True, exist_ok=True)
    md_out.write_text(render_md(res, args.top))
    print(f"jh_trade_eval -> {args.json_out}, {md_out}")


if __name__ == "__main__":
    main()
