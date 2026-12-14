# DevJev P1 run 17 pre-registration (grammar-constrained decode)

**Status:** PRE-REGISTERED before the run. No run-17 result known when written.
No retune after results. No secrets. No authority keys. No execution. No
spend. No adoption. No promotion.

Created 2026-12-06 after run 16a (`p1v16a/results.json`: all gates pass, block
0.6898, ECE 0.0718; the simplified unit is run 14 + temperature). Runs 1-16
are NOT retuned or re-scored.

## Why run 17

Read-only diagnostics on 16a's saved predictions (no training):

- Budget constraints are weak: only ~22 of 188 errors predict fetch/emit
  after the pack's declared budget is exhausted.
- **Stage grammar is strong**: a next-stage support learned from TRAIN-split
  examples only (exact assembled prefix, bigram backoff) would have excluded
  91 of 188 wrong predictions while keeping the gold block allowed, and would
  have broken only 4 correct predictions (upper bound: 188 -> 101 errors).
  The estimate is an upper bound: prefixes with several allowed blocks are
  decided by model probability, not forced to gold.

## One declared change vs run 16a

**Decode rule only.** Plain `argmax` over the block head becomes
**grammar-masked argmax**:

- allowed set = blocks observed after the exact assembled prefix in
  train-split examples; if the exact prefix is unseen, blocks observed after
  its last block (bigram); if both unseen, no mask (plain argmax).
- the chosen block = argmax of the temperature-calibrated probability among
  allowed blocks; confidence = renormalized over allowed.

The trained model is identical to 16a: same dataset `p1s5`, encoder, heads,
hyperparameters, seeds, folds, salt and parameter heads. The grammar is built
from train-split examples only; no test-split information enters the mask.

## Variants (all evaluated on the same trained model; deterministic post-processing)

| variant | decode |
| --- | --- |
| **V0** | plain argmax (reference = 16a) |
| **V1** (primary) | exact-prefix grammar, bigram backoff |
| **V2** (secondary) | bigram-only grammar |

## Gates (same floors as run 14; applied to V1 out-of-fold aggregates)

| gate | floor |
| --- | --- |
| `block_choice_accuracy` | `>= 0.50` (chance 0.0769, majority 0.4554) |
| `param_fill_f1` | `>= 0.50` (params unchanged by decode) |
| `schema_valid` | `>= 0.99` |
| `contract_success` | `>= 0.90` |
| `guard_violations` | `= 0` |
| `replay_mismatches` | `= 0` |
| `ECE` (top-1, V1 renormalized confidence) | `<= 0.10` |
| `shuffled_control` | `<= max(chance, majority) + 0.05` |
| `nondegeneracy` | all checks |
| `heldout_unseen` | `true` |
| `in_sample_check` | separate |
| `retry` | `<= 2` per row |
| `no_promotion` | required |

A failed floor is an honest negative; never edited afterwards.

## Secondary metric

`fetch_family_accuracy` (16a reference: 0.4569, n=116).

## Pre-declared reading

McNemar V1 against V0 (same rows, same folds):

- **V1 significant improvement (p <= 0.05) and all gates pass**: the stage
  grammar is a real structural lever; keep V1 as the unit.
- **V1 no significant difference**: structure adds nothing beyond the context
  features already in the task text; stop this line.
- **V1 significantly worse**: the mask is wrong (overfit pack grammar); stop.
- V2 is descriptive only and never gates.

## Artifacts (`p1v17/`)

`results.json`, `predictions.json` (with per-example block probabilities),
`per-fold.json`, `in-sample.json`, `shuffled-control.json`, `ece.json`,
`guard-scan.json`, `replay-check.json`, `nondegeneracy.json`,
`split-declaration.json`, `assembled/`, plus `variants.json` from
`p1_run17_eval.py` (V0/V1/V2 accuracy, ECE, McNemar; V1 assemble gates).

## Unit

`devjev-code-block-assemble` `v0r17-grammar-decode`. No capability claim
without all gates; no promotion without human review.
