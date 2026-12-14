# DevJev P1 run 22 pre-registration (self-prefix augmentation)

**Status:** PRE-REGISTERED before the run. No run-22 result known when
written. No retune after results. No secrets. No authority keys. No
execution of rendered packs outside the local verifier. No spend. No
adoption. No promotion.

Created 2026-12-09 after run 21 (`p1v21/walk.json`): beam widths 3 and 5
reproduced greedy exactly (41 both, 32 neither, 0 either way, McNemar
p=1.0), so the block head's sequence score cannot discriminate prefixes and
search is not the lever. Runs 1-21 are NOT retuned or re-scored.

## Why run 22

Every unit so far is trained on GOLD prefixes but evaluated walking on its
OWN prefixes (run 20: exact 0.5616, failures drift after an early mistake).
Run 21 showed search cannot fix that because the score gives no signal.
The remaining hypothesis from that reading: make the model robust to its
own prefixes by training on them.

## One declared change vs 16a

Per fold, after training the pass-1 block head on the fold's training ids:

1. Walk every TRAIN pack of the fold with the pass-1 unit's top-1 choices
   (no verifier retry -- the point is the unit's raw errors), rebuilding the
   task text from the walked prefix exactly as the run-20 walk does
   (`So far: fetch a, emit b, ...` + `Already assembled: ...`).
2. Keep every state where the walked prefix differs from gold, labelled
   with the gold next block and that stage's gold params.

Then retrain the block head and the parameter heads FROM SCRATCH on the
union of the fold-train examples and the augmented examples, identical
hyperparameters, loss and seed (42). Everything else (dataset `p1s5`,
folds, salt, encoder, temperature calibration on inner-val, control,
assemble, gates) is identical to 16a.

Leakage rule: augmented examples come only from the fold's TRAIN packs,
produced by a model trained only on them; test packs never enter.

Declared details: no dedupe of augmented examples; the in-sample check keeps
its original definition (accuracy on the original fold-train features).

## Metrics

- **Primary:** block-choice accuracy on the 606 OOF examples, paired
  McNemar exact against `p1v16a/predictions.json`.
- Secondary: whole-pack walk exact rate (paired per pack against run 21's
  greedy rows in `p1v21/walk.json`; caveat: different fold-0 head init),
  fetch family accuracy, param F1, ECE, per-fold accuracy.
- Reported: augmented counts per fold and their gold-block distribution
  (`augmentation.json`).

## Gates (same floors as run 14)

`block_choice_accuracy >= 0.50`, `param_fill_f1 >= 0.50`,
`schema_valid >= 0.99`, `contract_success >= 0.90`, `guard_violations = 0`,
`replay_mismatches = 0`, `ECE <= 0.10`, `shuffled_control` within margin,
`nondegeneracy` all checks, `heldout_unseen true`, `retry <= 2` per row,
`no_promotion`.

## Pre-declared reading (primary, paired on 606 ids)

- **Significant improvement (p <= 0.05):** robustness to own prefixes is a
  real lever; keep the line and iterate (more walk passes, dedupe, cap).
- **No significant difference:** the robustness line stops; remaining plan
  items are a second DevJev unit or packaging the Colab sweep.
- **Significantly worse:** revert; augmentation hurts.

The walk exact rate is a secondary read, never selected post hoc.

## Artifacts (`p1v22/`)

Same set as run 20 plus `augmentation.json`.

## Unit

`devjev-code-block-assemble` `v0r22-self-prefix`. No capability claim
without all gates; no promotion without human review.
