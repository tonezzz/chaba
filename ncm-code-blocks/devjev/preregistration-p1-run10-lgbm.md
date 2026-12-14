# DevJev P1 run 10 pre-registration (LightGBM block head)

**Status:** PRE-REGISTERED before the run. No run-10 result known when written.
No retune after results. No secrets. No authority keys. No execution. No spend.
No adoption. No promotion.

Created 2026-12-06 after run 9 (`p1v9/results.json`: all gates pass under the
corrected top-1 ECE, verdict `watch`). Runs 1-9 are NOT retuned or re-scored.

## Why run 10

The block head is a one-hidden-layer MLP over a frozen hashed bag-of-tokens
encoder. Before collecting more data or changing the encoder, test whether a
strong tabular learner finds signal the MLP misses on exactly the same
features, folds and gates. `lightgbm` 4.7.0 is installed in the project
`.venv`; run with `.venv/bin/python`.

## One declared change vs run 9

**Block head only:** `t1.BlockHead` + `t1.train_head` are replaced by
`lightgbm.LGBMClassifier` with these fixed hyperparameters (declared before the
run, not tuned):

`n_estimators=300, learning_rate=0.05, num_leaves=15, min_child_samples=10,
subsample=0.8, subsample_freq=1, colsample_bytree=0.5, reg_lambda=1.0,
random_state=42, verbosity=-1, n_jobs=1`

fitted on `X[it]` / `yb[it]`. The isotonic calibration on inner-val, the
parameter heads (MLP), the shuffled control (MLP), the assemble step, the
dataset v4, folds, salt and every gate floor are identical to run 9. ECE is the
corrected top-1 measurement.

## Gates (out-of-fold aggregates; all must pass)

| gate | floor |
| --- | --- |
| `block_choice_accuracy` | `>= 0.50` (chance 0.0769, majority 0.4554) |
| `param_fill_f1` | `>= 0.50` |
| `schema_valid` | `>= 0.99` |
| `contract_success` | `>= 0.90` |
| `guard_violations` | `= 0` |
| `replay_mismatches` | `= 0` |
| `ECE` (top-1) | `<= 0.10` |
| `shuffled_control` | `<= max(chance, majority) + 0.05` |
| `nondegeneracy` | all checks |
| `heldout_unseen` | `true` |
| `in_sample_check` | separate |
| `retry` | `<= 2` |
| `no_promotion` | required |

A failed floor is an honest negative; never edited afterwards.

## Pre-declared reading

Compare block choice with run 9 (0.6040, fold mean 0.6276). McNemar against
run 9's saved predictions decides whether any difference is real (run 9 vs 10
share the same folds and gold). This run does NOT change the unit's gates or
promote anything; it only answers whether the block head or the features are
the bottleneck.

Note: the `mapie` conformal-escalation exploration is a separate strand and is
NOT part of run 10.

## Artifacts (`p1v10/`)

Same set as run 9.

## Unit

`devjev-code-block-assemble` `v0r10-lgbm-block`. No capability claim without
all gates; no promotion without human review.
