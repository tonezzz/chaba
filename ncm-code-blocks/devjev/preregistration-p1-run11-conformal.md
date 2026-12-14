# DevJev P1 run 11 pre-registration (conformal escalation exploration, mapie)

**Status:** PRE-REGISTERED before the run. No run-11 result known when written.
No retune after results. No secrets. No authority keys. No execution. No spend.
No adoption. No promotion.

Created 2026-12-06 while run 10 was still running, after run 9
(`p1v9/results.json`: all gates pass under the corrected top-1 ECE, verdict
`watch`). Runs 1-10 are NOT retuned or re-scored. Run 11 does not depend on
run 10's outcome.

## Why run 11

The loop's safety valve is escalation (P5: bounded retry, then escalate on
uncertainty). Today escalation is a fixed rule based on render/verify failure.
A conformal prediction set gives a distribution-free coverage guarantee for
"escalate when the gold block is not in the set". `mapie` 1.6.0 is installed in
the project `.venv`; run with `.venv/bin/python`.

## Design (no model change vs run 9)

Identical machinery to run 9: same MLP block head, dataset v4, folds, salt,
seeds, isotonic point prediction, parameter heads, control, assemble, gates.
The only addition is a **conformal analysis** on the same per-fold block-head
probabilities:

- `mapie.classification.SplitConformalClassifier(estimator=<prefit wrapper>,
  confidence_level=0.9, conformity_score="lac", prefit=True)`.
- Per fold: `conformalize(X[iv], yb[iv])` on inner-val (~121 examples), then
  `predict_set(X[te])` on the held-out fold.
- Wrapper: a minimal sklearn-compatible object exposing the trained head's
  `predict_proba` (and `classes_`); no fitting inside mapie.

## Reported metrics (descriptive; gates unchanged)

| metric | definition |
| --- | --- |
| `coverage` | fraction of held-out examples with gold block in the 90% set |
| `coverage_per_fold` | same per fold |
| `mean_set_size` | average number of blocks in the set |
| `escalation_rate` | fraction with set size > 1 (would escalate) |
| `point_accuracy` | run-9-style point prediction accuracy (context) |
| `coverage_binomial_95ci` | Clopper-Pearson interval on coverage |

## Pre-declared interpretation

- `coverage >= 0.85` and `escalation_rate < 0.5`: the conformal set is a usable
  escalation trigger; propose a follow-up design (escalate when gold ∉ set,
  measure cost vs accuracy).
- `coverage < 0.85`: split conformal with ~121 calibration examples is too
  noisy at 90%; do not build on it.
- `coverage` near 1.0 with `mean_set_size` near 13: uninformative sets; report
  as such.

No gate is added, removed or changed by this run; the unit's gate verdict
stays run 9's. No retune, no adoption, no promotion, no spend.

## Artifacts (`p1v11/`)

Same set as run 9 plus `conformal.json` (coverage, set sizes, escalation rate,
per-fold values, the mapie version and the declared parameters).

## Unit

`devjev-code-block-assemble` `v0r11-conformal-explore`. Exploration only.
