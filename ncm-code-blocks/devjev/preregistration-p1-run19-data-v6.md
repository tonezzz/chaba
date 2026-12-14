# DevJev P1 run 19 pre-registration (dataset v6: masked-all boundary examples)

**Status:** PRE-REGISTERED before the run. No run-19 result known when
written. No retune after results. No secrets. No authority keys. No
execution. No spend. No adoption. No promotion.

Created 2026-12-07 after run 18 closed the grammar line (`p1v18/results.json`:
nested masked decode 0.698, not significant vs plain argmax, ECE 0.2321
fails). Runs 1-18 are NOT retuned or re-scored.

## Why run 19

The per-block diagnostic (run 12) put most errors on rare blocks, and the
stage dataset only had INTERIOR masked examples, so first/last stages -- where
the rarest blocks live (fetch-final, emit-final, fetch-shots, fetch-embeds) --
were under-represented as gold. The pack corpus is capped at 71 packs, so the
only data lever left is more examples per pack.

## One declared change vs run 16a

**Dataset v6 (`p1s6`)** instead of `p1s5`: `--masked --masked-all` masks every
stage position, including first and last (task text shows
`Assembled before: nothing` / `Assembled after: nothing` where empty).

Verified before this pre-registration:

- same pack set per split (train/val/test) as `p1s5` (two train packs with
  only boundary stages now contribute examples; no pack changed split);
- 766 examples vs 606; the 606 shared ids have byte-identical task text,
  gold block and gold params;
- +160 new masked examples: new gold counts include emit-out 50, run 49,
  prep 26, fetch-out 22, fetch-embeds 7.

Everything else is identical to 16a: hashed encoder, heads,
hyperparameters, seeds, folds, salt, parameter heads, control, assemble and
gates.

**Reporting fix (not a model change):** per-fold temperature is captured
inside the fold loop (runs 15-17 misreported the last fold's T).

## Gates (same floors as run 14)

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
| `retry` | `<= 2` per row |
| `no_promotion` | required |

## Secondary metrics

- `fetch_family_accuracy` (16a reference: 0.4569, n=116).
- Paired McNemar on the **606 shared ids** against `p1v16a/predictions.json`.

## Pre-declared reading

- **Significant improvement on the shared ids (p <= 0.05)**: the boundary data
  helped; keep v6 and continue the data line (pairs/paraphrases next).
- **No significant difference**: the corpus is at its ceiling from this
  source; stop the data line and move to the assembly loop.
- **Significantly worse**: v6 hurts; revert to v5 and stop.

## Artifacts (`p1v19/`)

Same set as run 16a.

## Unit

`devjev-code-block-assemble` `v0r19-data-v6`. No capability claim without
all gates; no promotion without human review.
