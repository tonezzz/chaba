# DevJev P1 run 23 pre-registration (perturbed-prefix augmentation, powered)

**Status:** PRE-REGISTERED before the run. No run-23 result known when
written. No retune after results. No secrets. No authority keys. No
execution of rendered packs outside the local verifier. No spend. No
adoption. No promotion.

Created 2026-12-09 after run 22 (`p1v22/`): self-prefix augmentation from
the unit's own train-pack walk produced only 9 examples (the pass-1 unit is
near-perfect in-sample, 0.998) and was a no-op (0.6914 vs 0.6898, McNemar
p=1.0). Run 22 therefore did not cleanly test the robustness hypothesis.
Runs 1-22 are NOT retuned or re-scored.

## Why run 23

Run 21 showed search cannot recover the walk's early mistakes because the
score gives no signal; run 22 could not test whether training on corrupted
prefixes helps, because its augmentation set was nearly empty. Run 23
supplies the missing states synthetically.

## One declared change vs 16a

Per fold, for every TRAIN stage example with a non-empty gold prefix:

1. Build a corrupted prefix of the same length: each position is replaced,
   independently with probability **0.5**, by a block drawn uniformly from
   all blocks except that position's gold block (`numpy` rng seeded
   `1000 + fold`).
2. If at least one position was replaced, add one augmented example: the
   task text rebuilt with the walk template from the corrupted prefix
   (`So far: fetch a, emit b, ...` + `Already assembled: ...`), labelled
   with the gold next block and that stage's gold params.
3. Retrain the block head and parameter heads FROM SCRATCH on the union of
   fold-train and augmented examples, identical hyperparameters, loss and
   seed (42).

Exactly one perturbed copy per (pack, step). No dedupe. Everything else
(dataset `p1s5`, folds, salt, encoder, temperature on inner-val, control,
assemble, gates) is identical to 16a. Test packs never enter the
augmentation.

## Metrics

- **Primary:** block-choice accuracy on the 606 OOF examples, paired
  McNemar exact against `p1v16a/predictions.json`.
- Secondary: whole-pack walk exact rate (per pack vs `p1v21/walk.json`
  greedy; caveat: different fold-0 head init), fetch family, param F1,
  ECE, per-fold accuracy.
- Reported: augmented counts, perturbed positions and their gold-block
  distribution (`augmentation.json`).

## Gates (same floors as run 14)

`block_choice_accuracy >= 0.50`, `param_fill_f1 >= 0.50`,
`schema_valid >= 0.99`, `contract_success >= 0.90`, `guard_violations = 0`,
`replay_mismatches = 0`, `ECE <= 0.10`, `shuffled_control` within margin,
`nondegeneracy` all checks, `heldout_unseen true`, `retry <= 2` per row,
`no_promotion`.

## Pre-declared reading (primary, paired on 606 ids)

- **Significant improvement (p <= 0.05):** robustness to corrupted prefixes
  is a real lever; keep the line and iterate (perturbation rate, family-
  preserving replacements, more copies).
- **No significant difference:** the robustness line stops for good; the
  remaining plan items are a second DevJev unit or packaging the Colab
  sweep.
- **Significantly worse:** revert; corrupted-prefix training hurts.

The walk exact rate is a secondary read, never selected post hoc.

## Artifacts (`p1v23/`)

Same set as run 20 plus `augmentation.json`.

## Unit

`devjev-code-block-assemble` `v0r23-perturbed-prefix`. No capability claim
without all gates; no promotion without human review.
