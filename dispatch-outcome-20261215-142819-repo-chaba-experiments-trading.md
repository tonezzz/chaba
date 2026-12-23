# Dispatch outcome — edge-exhaust-registry-multiple-testing (BEN-2540)

Commit `1627b8a5930` on `dispatch/20261215-142819-repo-chaba-experiments-trading` (not pushed).

## What changed

- `experiments/trading-strategy-eval/deflated_sharpe.py` (new) — Bailey &
  López de Prado (2014) deflated Sharpe: `expected_max_sharpe` (E[max SR]
  under the null across N trials), `psr`, `deflated_sharpe`,
  `required_sharpe_period` (numerical solve for the 5% bar),
  `bonferroni_sharpe_period`, and `deflated_rho` (Fisher-z analogue for
  correlations). Verified: N=1 reduces to plain PSR; G(N) matches known
  expected-max-of-N-normal values; required Sharpe at N=1 matches the
  closed-form z₉₅/√(T−1).
- `experiments/trading-strategy-eval/multiple_testing_census.py` (new) —
  reproducible census → JSON artifact.
- `experiments/trading-strategy-eval/strategy-registry.json` — new
  top-level `multiple_testing` block: register-before-score rule,
  `trials.cumulative_scored_variants: 1005`, DSR bar table, survivor
  verdicts.
- `docs/reports/edge-exhaust/multiple-testing-2026-12-15.{md,json}` — the
  report + machine-readable artifact.

## Findings

1. **Trials census**: ~1,005 distinct scored variants (~2,124 scored
   runs) across 8 families — registry god strategies + wave-1 (~50),
   eval_mtf 15-grid, gold paper books (~6 rules/8 books) + gold research
   (~80: trended grids 39, flow/sentiment/window/vah ~30, jump-hazard
   ~20), signal screens (624 unique cells + ~1,060 re-slices/runs),
   VI quant (~45), shadow books (forward trackers, 0 new variants),
   misc research (~185). Counting rule: re-scores of identical rules on
   corrected data count once.
2. **DSR results — nothing clears**: at the census N≈1,000 the required
   insample Sharpe is ~1.1–1.5 annualized; every survivor is far below
   (MAI dual-mom 0.626→DSR 0.13, sector-mom12 0.55→0.21, mom6-PIT
   0.22→0.01, gold base 0.688→0.19, gold best-active sm2-mh730
   0.745→0.25). Even at N=5 all DSRs <0.95 — the candidates' Sharpes
   are only ~2σ vs zero before selection correction. Gold Sharpes were
   computed this dispatch by replaying `paper_trade.run()` in-memory
   (daily equity = N0 + realized + open MTM, cost_rt=0.0012,
   2015-06→2026-10); note `mtf-sellmax2`/`sm2-trail25` Sharpe 0.752 is
   degenerate (1 roundtrip ≈ buy-hold) and `insample-vol` can't be
   reproduced here (gc_f_daily_vol.csv absent → vol filters no-op).
3. **VI rho**: TH fwd-12m per-date mean ρ=+0.183 clears the VI-family
   multiple-testing bar under pooled/raw n_eff but fails under the
   conservative effective-n (≈5 independent years × ~76 names →
   z 3.60 < bar 3.88); US ρ +0.041 fails everywhere.
4. **Registry rule (encoded)**: register-before-score + trials counter
   incrementing per newly scored variant; promotion requires
   DSR≥0.95 against `trials.cumulative` — candidates that can't reach
   it insample must justify promotion on forward-OOS evidence.

## How to verify

- `python3 experiments/trading-strategy-eval/multiple_testing_census.py
  --out /tmp/mt.json` reproduces the JSON.
- `python3 experiments/trading-strategy-eval/deflated_sharpe.py
  --n-trials 1000 --sharpe 0.63 --periods-per-year 252 --n-obs 2804
  --skew -1.32 --kurt 24.12` → DSR≈0.13.
- Report: `docs/reports/edge-exhaust/multiple-testing-2026-12-15.md`.

## Caveats

- Family-level counts marked `~` where sources don't publish exact cell
  counts; conclusion insensitive (nothing clears even at N=5).
- Trials are correlated; effective independent N < 1,005 — but N=50
  already fails every survivor.
- Sector/mom6 Sharpes assumed normal moments (ledgers on tony-dell).

lessons:
- Gold `paper_trade.py` has no Sharpe — reconstruct daily equity as N0 + cumulative CONVERT pnl + open mtm_thb (exclude FLAT rows' stale mtm) to get one; sellmax-style variants that never sell degenerate to buy-hold Sharpe.
- `gc_f_daily_vol.csv` is not committed — vol-filter gold variants are not reproducible outside tony-dell's lab data dir.
- VI backtest JSONs carry per-date Spearman + t already — check `stats.by_region` before recomputing; effective-n for overlapping forward windows is the honest denominator, not pooled name-date obs.
- strategy-registry.json tolerates new top-level blocks (consumers read `strategies`/`wave_1` only) — safe place for program-level counters.
