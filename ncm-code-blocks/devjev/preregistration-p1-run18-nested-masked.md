# DevJev P1 run 18 pre-registration (nested masked decode + masked calibration)

**Status:** PRE-REGISTERED before the run. No run-18 result known when
written. No retune after results. No secrets. No authority keys. No
execution. No spend. No adoption. No promotion.

Created 2026-12-07 after run 17 (`p1v17/variants.json`: V1 grammar decode
0.8201 vs V0 0.6848, McNemar 89 vs 7; ECE gate uncertified; per_fold
`temperature` misreported). Runs 1-17 are NOT retuned or re-scored.

## Why run 18 (two honest defects in run 17)

1. **Grammar leakage risk.** Run 17's mask was built from the dataset's
   `split == train` examples, but the 5 CV folds are hash-assigned
   independently of that split: most test-fold packs are also in the
   train split (e.g. fold 1: 15 of 18 packs). A test pack's own gold
   stages could therefore contribute to the mask that predicts it.
2. **Uncertified confidence.** The masked confidence was uncalibrated
   (ECE ~0.096 recovered, borderline), and the per-fold `temperature` field
   was written after the fold loop (every fold showed the last fold's T).

## One coherent declared change vs run 17: nested masked decode

- **Mask per fold:** the grammar (exact-prefix support, bigram backoff) is
  built inside each fold from that fold's TRAINING packs only (`it`); it
  never sees inner-val or test packs.
- **Masked calibration:** a temperature `T'` is fit on inner-val by NLL of
  the gold block under the masked distribution (grid 0.5-3.0), then applied
  to the test fold's masked probabilities.
- **Reporting fix:** per-fold `T'` is captured inside the loop.

Everything else is identical to 16a: dataset `p1s5`, encoder, heads,
hyperparameters, seeds, folds, salt, parameter heads, control, assemble and
gates.

## Gates (same floors as run 14; applied to the nested masked decode)

| gate | floor |
| --- | --- |
| `block_choice_accuracy` | `>= 0.50` (chance 0.0769, majority 0.4554) |
| `param_fill_f1` | `>= 0.50` |
| `schema_valid` | `>= 0.99` |
| `contract_success` | `>= 0.90` |
| `guard_violations` | `= 0` |
| `replay_mismatches` | `= 0` |
| `ECE` (top-1, calibrated masked confidence) | `<= 0.10` |
| `shuffled_control` | `<= max(chance, majority) + 0.05` |
| `nondegeneracy` | all checks |
| `heldout_unseen` | `true` |
| `in_sample_check` | separate |
| `retry` | `<= 2` per row |
| `no_promotion` | required |

## Secondary metric

`fetch_family_accuracy` (run 17 V1 reference: 0.5517, n=116 -- likely
optimistic under leakage).

## Pre-declared reading

- **Accuracy drops materially vs run 17's 0.8201**: the run 17 grammar
  gain was partly leakage; the honest grammar gain is run 18's number, and
  both are reported. The grammar prior is kept only if it still beats V0
  (0.6848) significantly by McNemar.
- **ECE passes**: the nested masked unit passes all gates -> `watch`.
- **ECE fails**: masked confidence is still miscalibrated; report
  classwise ECE and stop the calibration line.

No retune. A failed floor is an honest negative.

## Artifacts (`p1v18/`)

Same set as run 16a plus per-fold calibrated temperature.

## Unit

`devjev-code-block-assemble` `v0r18-nested-masked`. No capability claim
without all gates; no promotion without human review.
