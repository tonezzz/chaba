# DevJev P1 run 24 pre-registration (second unit: candidate scorer)

**Status:** PRE-REGISTERED before the run. No run-24 result known when
written. No retune after results. No secrets. No authority keys. No
execution of rendered packs outside the local verifier. No spend. No
adoption. No promotion.

Created 2026-12-10. This trains the SECOND registered DevJev unit
(`devjev-candidate-score`, task family `prefix-candidate-ranking`), after
the assemble unit's line closed (runs 19-23: data expansion, self-prefix
and perturbed-prefix augmentation all non-significant; best honest unit
16a, block 0.6898, ECE 0.0718). Runs 1-23 are NOT retuned or re-scored.

## Why a scorer

Run 21: beam search over the assembly walk reproduced greedy exactly
(0/0 packs changed, McNemar p=1.0) -- the choice head's sequence score
cannot tell a right prefix from a wrong one. A dedicated binary scorer,
trained on correct and incorrect candidate stages, is a different worker
with a different loss; if IT can discriminate, a bounded repair loop
becomes possible.

## Unit definition

- id: `devjev-candidate-score`
- task family: `prefix-candidate-ranking`
- input: requirement text + walked/gold prefix + candidate block
  (hashed token bag of the walk template plus the candidate's one-hot)
- output: P(candidate is the correct next stage)
- head: binary MLP (same `BlockHead`, 2 outputs), cross-entropy
- calibration: temperature on inner-val, grid 0.5-3.0 (same as the
  assemble unit)

## Data (same corpus, same folds)

- `p1s5` stage rows only (`:stage`), grouped 5-fold by pack with the same
  salt as every P1 run.
- Training pairs per fold, from TRAIN packs only: for each stage position
  with a gold prefix, one positive (candidate = gold block, label 1) and
  two negatives (label 0): one uniformly random wrong block, and one
  same-family wrong block when one exists (else another uniform).
- The requirement/prefix text is built with the same walk template as
  runs 20-23.

## Evaluation (held-out packs only)

- **Gold-prefix regime:** every stage position of every held-out pack,
  scoring all blocks.
  - **Primary: mean per-position AUC** (rank of the gold block among all
    blocks), bootstrap 95% CI over positions (1000 resamples, seed 42).
  - Top-1 accuracy (scorer argmax == gold), paired per position against
    the choice head's OOF prediction (McNemar exact).
  - Binary ECE over all (position, block) pairs (outcome = block is gold),
    calibrated temperature.
- **Walked-prefix regime (secondary):** walk each held-out pack with the
  choice head; at positions where the chooser errs, does the scorer rank
  the gold block top-1 / top-3 (repair potential)?
- Shuffled-label control: same pairs, labels permuted, same seed; AUC of
  the control scorer.

## Gates

| gate | floor |
| --- | --- |
| `auc` | `>= 0.55` |
| `top1_accuracy` | `>= 0.50` |
| `ece` | `<= 0.10` |
| `shuffled_control_auc` | `<= 0.55` |
| `guard_violations` | `= 0` |
| `replay_mismatches` | `= 0` |
| `nondegeneracy` | all checks |
| `no_promotion` | required |

## Pre-declared reading

- **AUC CI lower bound > 0.5 and top-1 > choice head (McNemar p <= 0.05):**
  the scorer is a usable repair signal; next step is a bounded repair loop
  driven by it.
- **AUC > 0.5 but top-1 not better:** signal exists but is weak; report
  and stop the repair idea unless the user wants a deeper scorer.
- **AUC ~ 0.5 (CI includes 0.5):** the prefix state carries no
  discriminable signal even for a dedicated scorer; the repair loop is
  dead and the remaining plan item is packaging.

## Artifacts (`p1v24/`)

`results.json`, `per-position.jsonl` (scores for replay), `replay-check.json`,
`shuffled-control.json`, `augmentation`-free (no augmentation in this unit).

## Unit

`devjev-candidate-score` `v0r24`. Registered in `devjev-units.yml`. No
capability claim without all gates; no promotion without human review.
