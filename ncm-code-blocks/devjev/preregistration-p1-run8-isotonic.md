# DevJev P1 run 8 pre-registration (isotonic calibration on inner-val)

**Status:** PRE-REGISTERED before the run. No run-8 result known when written.
No retune after results. No secrets. No authority keys. No execution. No spend.
No adoption. No promotion.

Created 2026-12-05 after run 7 (`p1v7/results.json`: block 0.6073, ECE 0.2349,
control PASS, verdict `stop`). Runs 1-7 are NOT retuned or re-scored.

## Why run 8

Run 7's saved predictions were diagnosed before this pre-registration:
mean calibrated confidence 0.296 vs accuracy 0.607 (the model is
**underconfident**), and even the best global confidence rescale only reaches
ECE 0.1872. Temperature scaling is a one-parameter family and cannot express
the needed monotone mapping; isotonic regression can.

## One declared change vs run 7

**Calibration method:** per fold, fit `sklearn.isotonic.IsotonicRegression`
(sklearn 1.9.1, `out_of_bounds="clip"`, `y_min=0`, `y_max=1`) on inner-val
pairs `(max softmax prob, correctness)` and apply it to the max softmax
probability of the held-out fold. Temperature scaling (`temperature_fit`) is
removed. The predicted block stays the argmax of the softmax probabilities
(isotonic acts on the max only, so the argmax is unchanged by construction).

Everything else is identical to run 7: dataset v4 (`p1s4/`, 606 examples),
folds (`devjev-p1-cv-20261205`), encoder/heads/hyperparameters/seeds,
parameter heads, shuffled control, assemble step, retry rule, ECE bins.

**Expected invariance (a built-in consistency check):** because the argmax is
unchanged and all other components are identical and seeded, every
non-calibration metric (`block_choice_accuracy`, per-fold accuracies, param F1,
schema/contract/guard/replay, control, nondegeneracy, retries) is expected to
reproduce run 7 exactly. A difference there means the run is not clean and is
reported as such. Only `conf` and the ECE values may change.

## Gates (out-of-fold aggregates; all must pass)

| gate | floor |
| --- | --- |
| `block_choice_accuracy` | `>= 0.50` (chance 0.0769, majority 0.4554) |
| `param_fill_f1` | `>= 0.50` |
| `schema_valid` | `>= 0.99` |
| `contract_success` | `>= 0.90` |
| `guard_violations` | `= 0` |
| `replay_mismatches` | `= 0` |
| `ECE` | `<= 0.10` |
| `shuffled_control` | `<= max(chance, majority) + 0.05` |
| `nondegeneracy` | all checks |
| `heldout_unseen` | `true` |
| `in_sample_check` | separate |
| `retry` | `<= 2` |
| `no_promotion` | required |

A failed floor is an honest negative; never edited afterwards.

## Pre-declared reading

- ECE passes: isotonic was the missing calibration capacity; record as
  `watch` by gates, still no promotion without human review.
- ECE fails: the probabilities' ranking information itself is too weak, not
  just their scale; the next lever is a block-head ensemble or a better
  encoder, not more calibration. Recorded as such.

## Artifacts (`p1v8/`)

Same set as run 7.

## Unit

`devjev-code-block-assemble` `v0r8-isotonic`. No capability claim without all
gates; no promotion without human review.
