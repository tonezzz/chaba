# DevJev P1 run 25 pre-registration (rare-block synthetic gold, data-scaling line)

**Status:** PRE-REGISTERED before the run. No run-25 result known when
written. No retune after results. No secrets. No authority keys. No
execution of rendered packs outside the local verifier. No spend. No
adoption. No promotion.

Created 2026-12-10, opening the **data-scaling direction**
(`data-scale-options.md`): the 71-pack corpus is at its ceiling (run 19),
so new examples must come from a declared synthetic source. Runs 1-24 are
NOT retuned or re-scored.

## Why synthetic gold for rare blocks

The per-block diagnostic (run 13/14 line) put most errors on rare blocks,
and the whole-pack walk (run 20) failed on rare fetch kinds. The corpus
cannot supply more of them. The block catalog + deterministic renderer CAN
supply exact gold for any block, so the question is whether synthetic
context transfers to real held-out packs.

## Design (one declared change vs 16a)

Per fold, add `S = |fold-train stage rows| // 2` synthetic examples:

1. Pick a source pack P uniformly from the fold's TRAIN packs; take its gold
   stage sequence `seq` (length L).
2. Pick an interior position `k` in `1..L-2` uniformly; set
   `new_seq = seq` with position k replaced by a rare block R.
3. Rare blocks = the 3 blocks with the fewest gold occurrences in the fold's
   training stage rows (data-only selection; ties by block id), cycled across
   examples. (No test information is used.)
4. `before = new_seq[:k]`, `after = new_seq[k+1:]`.
5. Requirement text = P's requirement head (`Pack requirement: needs ...;
   timeout class ...`) with counts recomputed from `new_seq`:
   `fetch count` = number of fetch blocks, `artifact count` = number of emit
   blocks (the same template as the real masked examples).
6. Task text uses the real masked template: `... So far: fetch a, emit b,
   prep c, run d. Assembled before: X. Assembled after: Y. Choose the
   missing stage block.`
7. Gold params = P's pack params, with `count_fetch`/`count_artifacts`
   overridden to `new_seq`'s counts; the example is kept only if
   `render(catalog[R], params)` + `verify` succeeds. On failure, up to 8
   bounded retries resample the target block's own catalog ranges
   (integers uniform in [min,max], booleans coin-flipped, same seeded rng);
   if none verifies the example is skipped and counted. (Added 2026-12-10
   after a 2-epoch smoke run showed ~70% of mutations failing verification
   with the pack params alone; the smoke's accuracy is meaningless by
   construction and no outcome data informed this change.)

Then the block head and parameter heads retrain FROM SCRATCH on the union,
identical hyperparameters, loss and seed (42). Everything else (dataset
`p1s5`, folds, salt, encoder, temperature on inner-val, control, assemble,
gates) is identical to 16a. Test packs never enter generation.

Declared risk: every synthetic target is a rare block, so the unit may
over-predict rare blocks; the paired held-out test is the arbiter.

## Metrics

- **Primary:** block-choice accuracy on the 606 OOF examples, paired
  McNemar exact against `p1v16a/predictions.json`.
- Secondary: fetch family accuracy, param F1, ECE, per-fold accuracy, and
  the per-rare-block accuracy change.
- Reported: synthetic counts per fold, per rare block, skips
  (`augmentation.json`).

## Gates (same floors as run 14)

`block_choice_accuracy >= 0.50`, `param_fill_f1 >= 0.50`,
`schema_valid >= 0.99`, `contract_success >= 0.90`, `guard_violations = 0`,
`replay_mismatches = 0`, `ECE <= 0.10`, `shuffled_control` within margin,
`nondegeneracy` all checks, `heldout_unseen true`, `retry <= 2` per row,
`no_promotion`.

## Pre-declared reading (primary, paired on 606 ids)

- **Significant improvement (p <= 0.05):** synthetic gold transfers; keep
  the data-scaling line (scale S, sample params from the catalog, target
  more/fewer rare blocks).
- **No significant difference:** synthetic task text does not transfer to
  real held-out packs; the next data move is real/silver data (workflow
  YAML corpus, per `data-scale-options.md`) or requirement paraphrases.
- **Significantly worse:** revert; rare-block over-sampling hurts.

## Artifacts (`p1v25/`)

Same set as run 20 plus `augmentation.json`.

## Unit

`devjev-code-block-assemble` `v0r25-synth-rare-gold`. No capability claim
without all gates; no promotion without human review.
