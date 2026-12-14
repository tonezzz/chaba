# DevJev P1 run 6 pre-registration (stage-level task, dataset v3)

**Status:** PRE-REGISTERED before the run. No run-6 result known when written.
No retune after results. No secrets. No authority keys. No execution. No spend.
No adoption. No promotion.

Created 2026-12-05 after run 5 (`p1v5/results.json`: block 0.5479, ECE 0.2345,
verdict `stop`). Runs 1-5 are NOT retuned or re-scored.

## Why run 6

73 pack-level examples is the measured ceiling of the role task. Dataset v3
decomposes each real pack into its ordered stages (fetch items, artifact items,
prep, run) and asks for the **next stage** given the prefix: 376 examples
(5.2x) with exact gold and no new labels.

## Data (pinned)

- `p1s/p1.jsonl`: 376 examples, 13 stage blocks, from the same 73-pack corpus
  (content sha in `p1s/split-declaration.json`).
- Split by pack with the same salt `devjev-p1-20261205` as runs 1-5, so packs
  and folds are directly comparable. Splits: 58/9/6 packs = 276/54/46 examples.
- Anti-leak: the pack name and role never appear in the task text; only need
  keys, timeout class and the assembled prefix do.
- `gold_params` are the pack's catalog-aligned resource parameters (same six
  as run 2), repeated per stage.

## Unit and evaluation (identical machinery to run 3)

Grouped 5-fold CV by pack (`sha256(pack + salt) % 5`), inner-val =
`(fold+1) % 5`, temperature fit on inner-val, same encoder/heads/
hyperparameters/seeds (`DIM=4096, HIDDEN=128, dropout 0.3, lr 0.01, wd 0.001,
epochs 300, seed 42`), same assemble step against `p1s/block-catalog.json`,
one retry with catalog defaults, then escalate.

## Gates (out-of-fold aggregates; all must pass)

| gate | floor | note |
| --- | --- | --- |
| `block_choice_accuracy` | `>= 0.50` | chance = 1/13 = 0.0769 |
| `param_fill_f1` | `>= 0.50` | micro over `name=value` |
| `schema_valid` | `>= 0.99` | |
| `contract_success` | `>= 0.90` | |
| `guard_violations` | `= 0` | |
| `replay_mismatches` | `= 0` | 0 model calls |
| `ECE` | `<= 0.10` | |
| `shuffled_control` | `<= chance + 0.05` | |
| `nondegeneracy` | all checks | |
| `heldout_unseen` | `true` | |
| `in_sample_check` | separate | |
| `retry` | `<= 2` | |
| `no_promotion` | required | |

A failed floor is an honest negative; never edited afterwards.

## Artifacts (`p1v6/`)

Same set as run 3.

## Unit

`devjev-code-block-assemble` `v0r6-stage`. No capability claim without all
gates; no promotion without human review.
