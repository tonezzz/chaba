#!/usr/bin/env python3
"""Robustness checks for session_intraday_jump_conditioned — alternative
regime definitions on the same panels:
  A) same-day score_h5 (NOT lagged — mild lookahead, sensitivity only)
  B) per-date cross-sectional decile of lagged score_h5
  C) lagged score_emp_h5 thresholds
Run inline; prints paired day-diffs for headline variants.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from session_intraday_jump_conditioned import (  # noqa: E402
    DEFAULT_DATA, H1_VARIANTS, FINE_VARIANTS, attach_scores, build_1h_panel,
    build_fine_panel, load_scores, paired_day_diff, regime_of, regime4,
    score_variant)
from session_intraday_eval1 import COST_RT  # noqa: E402

SCORES = "data/jump-retest/set_jump_risk_scores.csv"


def add_regimes(p, score_col, xs=False):
    p = p.copy()
    if xs:
        # per-date cross-sectional decile of the (lagged) score
        p["xs_dec"] = p.groupby("date")[score_col].transform(
            lambda s: pd.qcut(s.rank(method="first"), 10,
                              labels=False, duplicates="drop")
            if s.notna().sum() >= 10 else np.nan)
        p["regime"] = np.where(p["xs_dec"] == 9, "topdec",
                      np.where(p["xs_dec"] == 0, "vlo",
                               np.where(p["xs_dec"].isna(), "no_score",
                                        "mid")))
    else:
        p["regime"] = p[score_col].map(regime_of)
    return p


def main():
    scores = load_scores(SCORES)
    symbols = sorted(scores.keys())
    panels = {}
    for iv, bm in (("5m", 5), ("15m", 15), ("1h", 60)):
        p = (build_1h_panel(DEFAULT_DATA, symbols) if iv == "1h"
             else build_fine_panel(DEFAULT_DATA, iv, bm, symbols))
        p = attach_scores(p, scores)
        if iv == "1h" and "lunch_gap" in p.columns:
            p["gapdn_long_pnl"] = p["gap_fade_pnl"].where(p["lunch_gap"] < 0)
        panels[iv] = p
        print(iv, len(p), flush=True)

    checks = [
        ("A_same_day_score_h5", "score_h5", False),
        ("B_xs_decile_lag", "score_h5_lag", True),
        ("C_emp_lag", "score_emp_h5_lag", False),
    ]
    for name, col, xs in checks:
        print(f"\n===== {name} (col={col}, xs={xs}) =====")
        for iv, panel in panels.items():
            p = add_regimes(panel, col, xs)
            vlist = H1_VARIANTS if iv == "1h" else FINE_VARIANTS
            for key, pnl_col, _ in vlist:
                tr = p[p[pnl_col].notna()].copy()
                tr["net"] = tr[pnl_col] + COST_RT
                scored = tr[tr["regime"] != "no_score"]
                hi = {"hi75", "topdec"} if not xs else {"topdec"}
                lo = {"lo50"} if not xs else {"vlo"}
                pdif = paired_day_diff(scored, hi, lo)
                if pdif["n_dates"] >= 5:
                    print(f"  {iv:3s} {key:12s} n={len(scored):5d} "
                          f"dates={pdif['n_dates']:4d} "
                          f"diff={pdif['mean_diff_bp']:+7.2f}bp "
                          f"t={pdif['t'] if pdif['t'] is None else round(pdif['t'],2)}")


if __name__ == "__main__":
    main()
