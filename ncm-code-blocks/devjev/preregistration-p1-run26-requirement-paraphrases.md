# DevJev P1 run 26 pre-registration (requirement paraphrases, data-scaling line)

**Status:** PRE-REGISTERED before the run. No run-26 result known when
written. No retune after results. No secrets. No authority keys. No
execution of rendered packs outside the local verifier. No spend. No
adoption. No promotion.

Created 2026-12-10, continuing the **data-scaling direction**
(`data-scale-options.md`) after run 25 (rare-block synthetic gold) was
significantly worse. Runs 1-25 are NOT retuned or re-scored.

## Why paraphrases

Every pack contributes exactly one requirement sentence, so the unit has
seen 71 requirement phrasings in total. The hashed bag-of-words featurizer
makes wording itself a feature, so the cheapest untested assumption left is
whether the unit generalizes across *phrasing* rather than memorizing the
one sentence per pack. This changes only the text surface: gold block,
gold params, folds, and the held-out text stay exactly as in 16a.

## Design (one declared change vs 16a)

Per fold, for every fold-TRAIN example (stage and mask rows), rewrite the
requirement head of the task text into 3 declared surface variants and add
them with the SAME gold block and gold params:

1. Parse the head facts: need keys (ordered list), timeout class, fetch
   count, artifact count. Rows whose head does not match the template are
   skipped and counted (all 606 rows match today).
2. Variants (deterministic, seeded `rng = default_rng(5000 + fold)`;
   need keys are shuffled per variant from that rng):
   - **v1** canonical opener, shuffled need order:
     `Pack requirement: needs <keys>; timeout class <tc>; fetch count <nf>; artifact count <na>`
   - **v2** facts first, alternate wording:
     `Requirements: <na> artifact(s), <nf> fetch stage(s); timeout <tc>; needs <keys>`
   - **v3** terse key/value:
     `Pack needs <keys>; timeout: <tc>; fetches: <nf>; emits: <na>`
   The rest of the task text (`. So far: ... Assembled before: ...
   Assembled after: ... Choose the missing stage block.`) is copied
   unchanged.
3. Heads retrain FROM SCRATCH on the union, identical hyperparameters, loss
   and seed (42). Everything else (dataset `p1s5`, folds, salt, encoder,
   temperature on inner-val, control, assemble, gates) is identical to 16a.
   Test packs never enter generation; held-out text is never paraphrased.

Declared risk: paraphrases triple the training set with near-identical rows;
the hashed features may dilute the exact held-out phrasing instead of
generalizing. The paired held-out test is the arbiter.

## Metrics

- **Primary:** block-choice accuracy on the 606 OOF examples, paired
  McNemar exact against `p1v16a/predictions.json`.
- Secondary: fetch family accuracy, param F1, ECE, per-fold accuracy.
- Reported: paraphrase counts per fold (`augmentation.json`).

## Gates (same floors as run 14)

`block_choice_accuracy >= 0.50`, `param_fill_f1 >= 0.50`,
`schema_valid >= 0.99`, `contract_success >= 0.90`, `guard_violations = 0`,
`replay_mismatches = 0`, `ECE <= 0.10`, `shuffled_control` within margin,
`nondegeneracy` all checks, `heldout_unseen true`, `retry <= 2` per row,
`no_promotion`.

## Pre-declared reading (primary, paired on 606 ids)

- **Significant improvement (p <= 0.05):** the text side is a real
  bottleneck; paraphrase augmentation transfers. Next: scale variants and
  consider silver workflow-YAML data.
- **No significant difference:** phrasing does not transfer; the text side
  is not the bottleneck. Next move is the encoder (frozen pretrained
  embeddings) or stopping the line.
- **Significantly worse:** revert; paraphrase dilution hurts with hashed
  features.

## Artifacts (`p1v26/`)

Same set as run 20 plus `augmentation.json`.

## Unit

`devjev-code-block-assemble` `v0r26-req-paraphrase`. No capability claim
without all gates; no promotion without human review.
