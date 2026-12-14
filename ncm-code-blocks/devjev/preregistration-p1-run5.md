# DevJev P1 run 5 pre-registration (data scale: task-masking augmentation)

**Status:** PRE-REGISTERED before the run. No run-5 result known when written.
No retune after results. No secrets. No authority keys. No execution. No spend.
No adoption. No promotion.

Created 2026-12-05 after run 4 (`p1v4/results.json`: block 0.5479, ECE 0.2950,
verdict `stop`). Runs 1-4 are NOT retuned or re-scored.

## Single change vs run 3 (the reference CV run)

Block-choice head (and its shuffled control) are trained on the inner-train
examples **plus 2 deterministic masked variants per example**: token dropout
20% of the task text, seeded by
`1000*v + sha256(source_pack)[:6] % 1000` for variant `v in {1,2}`.
The parameter heads, folds, nested calibration, assemble step, gates and
artifacts are identical to run 3. Variants never cross folds (they are derived
from inner-train rows only); evaluation stays on unmasked held-fold examples.

## Gates (same as run 3; out-of-fold aggregates)

block_choice_accuracy >= 0.50; param_fill_f1 >= 0.50; schema_valid >= 0.99;
contract_success >= 0.90; guard_violations = 0; replay_mismatches = 0;
ECE <= 0.10; shuffled_control <= chance + 0.05; nondegeneracy; heldout_unseen;
in_sample_check separate; retry <= 2; no_promotion.

A failed floor is an honest negative and is never edited afterwards.

## Artifacts (`p1v5/`)

Same set as run 3.

## Unit

`devjev-code-block-assemble` `v0r5-cv-aug`. No capability claim without all
gates; no promotion without human review.
