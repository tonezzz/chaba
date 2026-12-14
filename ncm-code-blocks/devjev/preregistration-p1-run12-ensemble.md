# DevJev P1 run 12 pre-registration (MLP + LightGBM ensemble block head)

**Status:** PRE-REGISTERED before the run. No run-12 result known when written.
No retune after results. No secrets. No authority keys. No execution. No spend.
No adoption. No promotion.

Created 2026-12-06 after runs 10-11. Runs 1-11 are NOT retuned or re-scored.

## Why run 12

Run 10 measured that the MLP and LightGBM block heads have equal accuracy
(McNemar p=0.8546) but disagree on ~119 of 606 examples -- their errors are
largely decorrelated. Averaging two decorrelated predictors is the cheapest
way to test whether that disagreement carries complementary signal.

## One declared change vs run 9

**Block-head probability only:** `prob = 0.5 * (prob_mlp + prob_lgbm)` where

- `prob_mlp` = the run-9 MLP head (`t1.BlockHead` + `t1.train_head`, seed 42,
  same hyperparameters), and
- `prob_lgbm` = `lightgbm.LGBMClassifier` with the exact declared
  hyperparameters of run 10 (`n_estimators=300, learning_rate=0.05,
  num_leaves=15, min_child_samples=10, subsample=0.8, subsample_freq=1,
  colsample_bytree=0.5, reg_lambda=1.0, random_state=42, verbosity=-1,
  n_jobs=1`),

both fitted on the same `X[it]` / `yb[it]`. Isotonic calibration on inner-val
(of the ensemble max probability), argmax of the ensemble mean, parameter
heads (MLP), shuffled control (MLP), assemble step, dataset v4, folds, salt
and every gate floor are identical to run 9. ECE is the corrected top-1
measurement.

Run with the project venv: `.venv/bin/python p1_run12.py`.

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
run 9's saved predictions decides whether any difference is real (same folds
and gold). If the ensemble does not significantly beat run 9, the decorrelated
errors do not translate into accuracy at this data size, and the next lever is
the encoder (not more heads).

## Artifacts (`p1v12/`)

Same set as run 9.

## Unit

`devjev-code-block-assemble` `v0r12-ensemble`. No capability claim without
all gates; no promotion without human review.
