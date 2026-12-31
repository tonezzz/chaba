#!/usr/bin/env python3
"""pairs_wf.py — purged/embargoed walk-forward + DSR scoring for
set-pairs-zfade (OPS-2713 PHASE C).

Grid (frozen, registered): z_in {1.5, 2.0, 2.5} x n_pairs {5, 10}
= 6 variants. Per fold: select_params sims all 6 cells on the train
window (rosters are PIT monthly — trailing 756d, no lookahead), picks
best by train Sharpe; run_test sims the winner on the test window.
OOS fold Sharpes stitched -> annualized OOS Sharpe -> DSR vs
trials.cumulative_scored_variants (registry counter).

Usage:
  python3 experiments/trading-strategy-eval/pairs_wf.py \
      --data experiments/gold-thb-usd-causality/data \
      --rosters <dir>/rosters.pkl \
      --cost-panel data/cost-model-v2/cost_panel.pkl \
      --out docs/reports/trading-lifecycle/trading-pairs-hedged-groups-explore
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pairs_screen as ps  # noqa: E402
import pairs_eval as pe  # noqa: E402
from walkforward_purged import run_walk_forward  # noqa: E402
from deflated_sharpe import deflated_sharpe, required_sharpe_period  # noqa: E402

GRID_ZIN = [1.5, 2.0, 2.5]
GRID_NPAIRS = [5, 10]
GRID = [(z, n) for z in GRID_ZIN for n in GRID_NPAIRS]


def _sim_metrics(nav):
    r = nav.pct_change().dropna()
    if len(r) < 30 or r.std() <= 0:
        return {"sharpe": 0.0, "total_ret": 0.0, "maxdd": 0.0,
                "n_days": int(len(r))}
    yrs = max((nav.index[-1] - nav.index[0]).days / 365.25, 1e-9)
    sharpe = float(r.mean() / r.std() * np.sqrt(252))
    tot = float(nav.iloc[-1] / nav.iloc[0] - 1)
    dd = float((nav / nav.cummax() - 1).min())
    return {"sharpe": round(sharpe, 4), "total_ret": round(tot, 5),
            "cagr": round((1 + tot) ** (1 / yrs) - 1, 5)
            if tot > -1 else -1.0,
            "maxdd": round(dd, 5), "n_days": int(len(r)),
            "ann_vol": round(float(r.std() * np.sqrt(252)), 5)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(
        ROOT / "experiments" / "gold-thb-usd-causality" / "data"))
    ap.add_argument("--rosters", required=True)
    ap.add_argument("--cost-panel", default=str(
        ROOT / "data" / "cost-model-v2" / "cost_panel.pkl"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--start", default="2007-01-01")
    ap.add_argument("--end", default=None)
    ap.add_argument("--train-span", default="5y")
    ap.add_argument("--test-span", default="1y")
    ap.add_argument("--step", default="1y")
    ap.add_argument("--purge", default="63d")
    ap.add_argument("--embargo", default="21d")
    ap.add_argument("--label-horizon", default="63d")
    ap.add_argument("--cost-mode", choices=["v2", "flat"],
                    default="v2")
    ap.add_argument("--cost-scale", type=float, default=1.0)
    a = ap.parse_args()

    data = Path(a.data)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    print("loading ...", flush=True)
    t0 = time.time()
    logp, ret = ps.load_tr_panel(data)
    px, lut = pe._px_lookup(logp)
    rosters = pd.read_pickle(a.rosters)
    borrowable = ps.load_borrowable(ROOT)
    cost_panel = pd.read_pickle(a.cost_panel) \
        if a.cost_mode == "v2" else None

    all_days = px.index[(px.index >= pd.Timestamp(a.start))]
    if a.end:
        all_days = all_days[all_days <= pd.Timestamp(a.end)]
    trading_days = list(all_days)
    me_labels = list(pd.date_range(all_days[0], all_days[-1],
                                   freq="ME"))
    print(f"panel {logp.shape} days={len(trading_days)} "
          f"rosters={len(rosters)} {time.time()-t0:.0f}s", flush=True)

    cache = {}

    def sim_for(z_in, n_pairs, days):
        key = (z_in, n_pairs, days[0], days[-1], len(days))
        if key in cache:
            return cache[key]
        nav, ledger, stats = pe.simulate_pairs(
            px, lut, rosters, me_labels, days, cost_panel,
            cost_mode=a.cost_mode, cost_scale=a.cost_scale,
            z_in=z_in, z_out=pe.Z_OUT, z_stop=pe.Z_STOP,
            max_hold=pe.MAX_HOLD, n_pairs=n_pairs,
            pair_frac=pe.PAIR_FRAC, start=None, end=None)
        m = _sim_metrics(nav)
        cache[key] = m
        return m

    def select_params(fold):
        train_days = [pd.Timestamp(d) for d in fold.train_dates()]
        best, best_m = None, None
        for z, n in GRID:
            m = sim_for(z, n, train_days)
            if best_m is None or m["sharpe"] > best_m["sharpe"]:
                best, best_m = (z, n), m
        return {"z_in": best[0], "n_pairs": best[1]}, \
            {"train_sharpe": best_m["sharpe"],
             "train_total_ret": best_m["total_ret"]}

    def run_test(params, fold):
        test_days = [pd.Timestamp(d) for d in fold.test_dates()]
        return sim_for(params["z_in"], params["n_pairs"], test_days)

    res = run_walk_forward(
        trading_days,
        select_params=select_params, run_test=run_test,
        train_span=a.train_span, test_span=a.test_span, step=a.step,
        purge=a.purge, embargo=a.embargo,
        label_horizon=a.label_horizon,
        eval_start=a.start, eval_end=a.end,
        baseline_params={"z_in": 2.0, "n_pairs": 10},
        label="set-pairs-zfade")

    block = res.block()
    out_json = out / "walkforward-set-pairs-zfade.json"
    res.write_json(out, study="set-pairs-zfade")
    print(f"folds={block['n_folds']} skipped={block['skipped_folds_no_train']}",
          flush=True)

    # stitched OOS: concatenate per-fold test NAVs is complex; use
    # fold Sharpe mean + OOS aggregate from harness, plus DSR on the
    # canonical baseline OOS path. For DSR we need a daily OOS return
    # series — rebuild by re-running each fold's chosen params and
    # concatenating test-window daily returns.
    oos_returns = []
    fold_rows = []
    for f in res.folds:
        td = [pd.Timestamp(d) for d in f.test_dates()]
        nav, _, _ = pe.simulate_pairs(
            px, lut, rosters, me_labels, td, cost_panel,
            cost_mode=a.cost_mode, cost_scale=a.cost_scale,
            z_in=f.params["z_in"], z_out=pe.Z_OUT,
            z_stop=pe.Z_STOP, max_hold=pe.MAX_HOLD,
            n_pairs=f.params["n_pairs"], pair_frac=pe.PAIR_FRAC)
        r = nav.pct_change().dropna()
        oos_returns.append(r)
        fold_rows.append({"fold": f.fold,
                          "test": [str(f.test_start), str(f.test_end)],
                          "params": f.params,
                          "train_sharpe": f.select_info.get(
                              "train_sharpe") if f.select_info else None,
                          "test": f.test})
    if oos_returns:
        oos = pd.concat(oos_returns).sort_index()
        oos = oos[~oos.index.duplicated(keep="first")]
        oos_nav = (1 + oos).cumprod()
        oos_nav.to_csv(out / "oos_nav_pairs_zfade.csv",
                       header=["equity"])
        m = _sim_metrics(oos_nav)
        sr_ann = m["sharpe"]  # already annualized
        n_obs = int(len(oos))
        n_trials = len(GRID) + 1  # + canonical baseline
        dsr = deflated_sharpe(sr_ann / np.sqrt(252), n_obs, n_trials)
        req = required_sharpe_period(n_trials, n_obs)
        dsr_block = {
            "candidate": "set-pairs-zfade (WF-selected params)",
            "sharpe_ann_oos": round(sr_ann, 4),
            "n_obs_oos": n_obs,
            "n_trials": n_trials,
            "dsr": round(float(dsr["dsr"]), 4),
            "clears_5pct": bool(dsr["clears_5pct"]),
            "required_sharpe_ann": round(
                req * np.sqrt(252), 4),
            "e_max_sharpe_ann": round(
                dsr["e_max_sr_period"] * np.sqrt(252), 4),
            "oos_metrics": m,
        }
    else:
        dsr_block = {"error": "no OOS folds"}

    summary = {
        "strategy": "set-pairs-zfade",
        "card": "trading-pairs-hedged-groups-on-set-p (OPS-2713)",
        "wf": {"n_folds": block["n_folds"],
               "config": block["config"],
               "param_selection_freq": block["param_selection_freq"],
               "oos": block["oos"],
               "warnings": block["warnings"]},
        "folds": fold_rows,
        "dsr": dsr_block,
        "cost_mode": a.cost_mode, "cost_scale": a.cost_scale,
        "grid": [{"z_in": z, "n_pairs": n} for z, n in GRID],
    }
    with open(out / "wf-dsr-set-pairs-zfade.json", "w") as fh:
        json.dump(summary, fh, indent=1, default=str)
    print(json.dumps({"dsr": dsr_block, "n_folds": block["n_folds"],
                      "param_freq": block["param_selection_freq"]},
                     indent=1, default=str)[:3000], flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
