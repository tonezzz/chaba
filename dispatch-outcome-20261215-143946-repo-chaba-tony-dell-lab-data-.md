# Dispatch outcome — edge-exhaust-vi-cohort-decay (2026-12-15)

## What was done
Built `scripts/vi-cohort-decay.py` (~870 lines) and ran it against the
existing VI machinery: TH obs panel from `docs/reports/vi-backtest-2026-12-13.json`
(1377 name-dates, 18 quarterly score dates 2022-06→2026-09), forensic flags
from `vi-flags-backtest-2026-12-13.json`, SET index bars, US10Y (^TNX cache),
and a manually-encoded BOT MPC policy-rate decision table (BOT rate is not in
any local CSV or FRED; sourced from the official MPC xlsx).

## Result — verdict: structural decay, not regime
- **Cliff, not gradual.** IC12 positive on all 11 pre-2025 dates (mean
  +0.217), then +0.15 / −0.05 / +0.08 on the three 2025 cohorts; 6m IC went
  negative on 2025-12 and 2026-03 entries. Two-segment changepoint scan puts
  the break at entries ~2025-06 onward.
- **No market regime separates it.** IC is statistically flat across SET
  200d position, 6m/12m index momentum, cheap-vs-rich universe valuation
  (median EY, median P/B), market sign, and US10Y level. The only separator
  (BOT rate ≤1.75% / 6m easing) is calendar-collinear with the post-2024
  sample — regime-conditional vs structural is not identifiable from 18
  dates; component attribution breaks the tie.
- **The decay is the quality pillars.** valuation IC12 0.209→0.245, owner
  0.226→0.220, balance_sheet 0.145→0.176 held/improved; profitability
  0.017→−0.175, moat 0.024→−0.219, consistency ~0→−0.10 collapsed. The
  composite fell because 3 of 6 components turned harmful.
- **Flags do not predict underperformance** — flagged names beat clean on
  excess returns in both periods (2025+: +12.4% vs +2.6%; top-score half
  +23.9% vs +6.9%). Do not use as a gate.
- **Recommendation:** adopt vi-v1-no-quality weighting
  (balance_sheet+owner+valuation) for the paper-trade score; kill criterion =
  2 consecutive quarterly refreshes with core-sleeve IC ≤0 at 6m/12m.

## Deliverables
- `docs/reports/edge-exhaust/vi-cohort-decay-2026-12-15.md` (report + verdict)
- `docs/reports/edge-exhaust/vi-cohort-decay-2026-12-15.json` (full payload
  incl. per-date ICs, regime buckets, component ICs, flags stats, verdict)
- `scripts/vi-cohort-decay.py` (regenerator)
- Commit `ec66006cc26` on dispatch branch
  `dispatch/20261215-143946-repo-chaba-tony-dell-lab-data-` (not pushed).
- Card comms posted on `edge-exhaust-vi-cohort-decay` (final) and
  `vi-score-reweight-evidence-based` (cross-posted as new decision-grade
  evidence for OPS-2441).

## How to verify
`python3 scripts/vi-cohort-decay.py` regenerates both report files (reads
`docs/reports/vi-backtest-2026-12-13.json`, `vi-flags-backtest-*.json`,
SET csv at `experiments/gold-thb-usd-causality/data/set.csv`, cached US10Y
in `data/vi-cohort-decay/`). Spot-check: `per_date_ic12` in the JSON vs the
§1 table in the MD; component deltas vs §3.

lessons:
- BOT policy rate is not in local CSVs or FRED — encode the MPC decision table as an explicit (date, rate) list in the script and cite the BOT xlsx.
- vi-flags-backtest JSON rows join cleanly onto vi-backtest obs by sym+score_date — reuse for flag-conditioned stats instead of rebuilding.
- SET index csv lives outside the worktree at experiments/gold-thb-usd-causality/data/set.csv; read-only cross-checkout reads work, keep report paths inside the worktree.
- With ~14 IC dates, slow-moving regime vars (policy rate) are calendar-collinear with the post-2024 sample — regime-vs-structural needs component attribution to break the tie, say so in the verdict.
- Extract authored verdict text into a module constant shared by payload and markdown so the JSON companion carries the conclusion too.
