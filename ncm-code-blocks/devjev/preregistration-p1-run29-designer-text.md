# DevJev P1 run 29 pre-registration (designer-doc text augmentation)

**Status:** PRE-REGISTERED before the run. No run-29 result known when
written. No retune after results. No secrets. No authority keys. No spend.
No adoption. No promotion.

Created 2026-12-14. Reopens the text-augmentation line (closed by run 26 and
run 27) with the user's explicit say-so, using the newly built designer
corpus. Runs 1-28 are NOT retuned or re-scored.

## Why designer text

Runs 26 (terse paraphrases) and 27 (general English encoder) both failed.
The designer corpus is different from both: it is rich, domain-specific
prose written from the pack's own facts, including the parameter values
that the terse requirement head omits. If any text surface carries more
signal than the machine line, it is this one.

## Design (one declared change vs 16a)

Per fold, for every fold-TRAIN example (stage and mask rows), add ONE
variant whose requirement head is replaced by that pack's designer
paragraph (from `designer-corpus.jsonl`, built only from the pack's own
facts):

`<designer paragraph> So far: ... . Already assembled / Assembled
before: ... . Choose the ... block.`

The rest of the task text is copied unchanged; gold block and params are
unchanged. The designer paragraph of a pack is used only when that pack is
in the fold's TRAIN set. Heads retrain FROM SCRATCH on the union, identical
hyperparameters, loss and seed (42). Held-out text is never rewritten.

Declared risk: same family as run 26 (dilution of exact tokens); the
paragraph also injects parameter numbers that may act as noise.

## Metrics

- **Primary:** block-choice accuracy on the 606 OOF examples, paired
  McNemar exact against `p1v16a/predictions.json`.
- Secondary: fetch family accuracy, param F1, ECE, per-fold accuracy.

## Gates (same floors as run 14)

`block_choice_accuracy >= 0.50`, `param_fill_f1 >= 0.50`,
`schema_valid >= 0.99`, `contract_success >= 0.90`, `guard_violations = 0`,
`replay_mismatches = 0`, `ECE <= 0.10`, `shuffled_control` within margin,
`nondegeneracy` all checks, `heldout_unseen true`, `retry <= 2` per row,
`no_promotion`.

## Pre-declared reading (primary, paired on 606 ids)

- **Significant improvement (p <= 0.05):** designer prose transfers; keep
  the corpus and scale it.
- **No significant difference:** the text line is definitively closed;
  the designer corpus stays an artifact only.
- **Significantly worse:** revert.

## Artifacts (`p1v29/`)

Same set as run 20 plus `augmentation.json`.

## Unit

`devjev-code-block-assemble` `v0r29-designer-text`. No capability claim
without all gates; no promotion without human review.
