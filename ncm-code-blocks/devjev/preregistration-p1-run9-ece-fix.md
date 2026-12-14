# DevJev P1 run 9 pre-registration (measurement correction: top-1 ECE)

**Status:** PRE-REGISTERED before the run. No run-9 result known when written.
No retune after results. No secrets. No authority keys. No execution. No spend.
No adoption. No promotion.

Created 2026-12-05 after run 8 (`p1v8/results.json`: ECE 0.1323 under the old
measurement, verdict `stop`). Runs 1-8 are NOT retuned or re-scored, and no
saved artifact is edited.

## Finding that motivates run 9 (already measured, stated up front)

`p1_train.ece` takes `max(axis=1)` of its probability argument. Runs 1-8 passed
`[conf, 1-conf]`, so whenever `conf < 0.5` the function measured `1 - conf`
instead of the top-1 confidence. A post-hoc diagnostic
(`diagnostics-ece-correction.json`, torchmetrics 1.9.0
`BinaryCalibrationError`) confirms it: computing ECE on the true 1-D top-1
confidence reproduces torchmetrics exactly on all 7 saved runs, and changes:

| run | reported (buggy) ECE | corrected ECE |
| --- | --- | --- |
| 3 | 0.2592 | 0.3277 |
| 4 | 0.2950 | 0.3909 |
| 5 | 0.2345 | 0.3330 |
| 6 | 0.1444 | 0.3052 |
| 7 | 0.2349 | 0.3111 |
| 8 | 0.1323 | **0.0527** |

So earlier "calibration is improving" readings were an artifact of the bug, and
run 8's isotonic result is the only one actually calibrated. The run-8
corrected ECE bootstrap 95% CI is [0.0401, 0.0958] with per-fold values
0.1033 / 0.0564 / 0.1009 / 0.0888 / 0.0630.

## One declared change vs run 8

**ECE measurement only:** per-fold and aggregate ECE are computed on the true
top-1 confidence (`t1.ece(conf_1d, correct)`), matching the gate's stated
definition ("top-label ECE"). The model, calibration method (isotonic on
inner-val), dataset v4, folds, seeds, hyperparameters, parameter heads,
control, assemble step and every gate floor are identical to run 8.

This is a **replication under a corrected measurement**, not a discovery run:
the diagnostic above already suggests the outcome. Its purpose is an
independent confirmation (fresh head init) with a pre-registered protocol, so
the corrected number is not a post-hoc gate flip.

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

- All gates pass: the unit reaches `watch` (no promotion without human review);
  record that the only prior blocker was the measurement bug.
- ECE fails again: run 8's 0.0527 was init luck; report the CI and the
  per-fold spread and do not average the two runs into a claim.

## Artifacts (`p1v9/`)

Same set as run 8, with `ece.json` recording both measurements.

## Unit

`devjev-code-block-assemble` `v0r9-isotonic-ecefix`. No capability claim
without all gates; no promotion without human review.
