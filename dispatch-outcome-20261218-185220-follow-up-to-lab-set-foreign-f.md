# Dispatch outcome — lab-flow-rotation-overlay (2026-12-18)

## What was done

Follow-up to lab-set-foreign-flow-signal (OPS-0128): tested whether the
cross-sectional monthly foreign-flow signal is harvestable as a
rotation overlay vs SET50 buy-and-hold, net of the 0.70% RT cost stack.

- **Data assembled in worktree** (all gitignored `data/`): copied
  `set-foreign-trade.csv` (383 monthly obs, 1995-01→2026-11) from
  tony-dell's gold-lab exec checkout, and 87 `set_stocks/*.csv` daily
  closes from idc03's served checkout (`~/CascadeProjects/
  chaba-tony-dell/experiments/fdi-sector-impact/data/set_stocks`,
  read-only). Neither host's checkout was modified.
- **New script** `experiments/fdi-sector-impact/research/
  flow_rotation_overlay.py` — reuses `flow_study.py`'s `build_flow`,
  `build_monthly_panels`, `shifted_flow` verbatim (no re-derived flow
  data, per card constraint). Scores V1 long-only tilt / V2 petrochem
  rotation / V3 50/50 combined, each at lag0 (literal "next
  month-start") and lag1 (publication-lag honest timing), against 500
  shifted-flow + 500 random-month placebos per cell (12,000 strategy
  runs total). Monthly granularity only.
- **Report** `docs/reports/set-foreign-flow-rotation-2026-12-18.md`.

## Result — VERDICT: one marginal survivor, era-decayed → MONITOR-ONLY

- lag0 (literal spec timing): **all 3 variants NULL** — net Sharpe
  0.36–0.37 vs SET50 BH 0.42, placebo p 0.19–0.69.
- lag1 (implementable timing): **V1 tilt survives** — net Sharpe
  0.454 vs 0.422, net ann +7.4% vs +6.7%, shifted-flow p<0.002,
  random-month p=0.010, survives Bonferroni (α=0.033). V2 NULL, V3
  marginal/fails Bonferroni.
- **Robustness kills the live-book case:** all net excess vs SET50 BH
  accrues in 2001–2010 (+24.5%); 2011–2018 −2.5%, 2019–2026 −5.2%.
  Mechanism = structural CYC-basket premium (BH Sharpe 0.489 vs 0.422)
  timed by a signal that fires only 7% of months (19 episodes/25y).
  Net edge ≈ +0.7%/yr and decaying.
- Done-when answered: report states the overlay beats SET50 BH net of
  costs with p<0.10 **only** for V1@lag1; literal pre-registered timing
  fails. **No live-book integration card proposed** — flow stays a
  watch_state regime input; revisit when the daily investor-type
  collector has ~18–24 months of rows (same trigger as OPS-0128).

## How to verify

```bash
cd experiments/fdi-sector-impact
../../.venv/bin/python research/flow_rotation_overlay.py --boot 500 --seed 7
# -> data/flow_rotation_{monthly,placebo,verdict}.csv,
#    data/flow_rotation_overlay.json  (data/ is gitignored)
```

Note: this worktree had no pandas; created `.venv` (gitignored) with
pandas/numpy/pyyaml. The script needs `data/set_stocks/` +
`data/set-foreign-trade.csv` which are not in git — provenance
documented in the report's Reproduce section.

Committed on `dispatch/20261218-185220-follow-up-to-lab-set-foreign-f`
(b69a1e7): script + report. No push per dispatch rules.

lessons:
- Dispatch worktrees lack `experiments/fdi-sector-impact/data/` — set_stocks lives in idc03's served checkout `~/CascadeProjects/chaba-tony-dell/...` and set-foreign-trade.csv in tony-dell's `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/`; pull both via ssh tar/scp into the worktree (read-only on remotes).
- con01 has no pandas anywhere — `python3 -m venv .venv && pip install pandas numpy pyyaml` works (~1 min) and `.venv` is gitignored.
- In monthly rotation overlays, distinguish signal-month→earn-month lag: "next month-start" (lag0) is lookahead-contaminated when monthly flow publishes weeks late; the publication-lag timing (lag1) is the honest primary — results can flip sign/magnitude between them (here 0.37 vs 0.45 Sharpe).
- Always era-split backtest excess: V1's "significant" p<0.002 came entirely from 2001–2010; post-2010 excess was negative — placebo p alone would have over-called a dead edge.
