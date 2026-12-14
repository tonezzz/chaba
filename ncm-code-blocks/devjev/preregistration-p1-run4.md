# DevJev P1 run 4 pre-registration (calibration: label smoothing)

**Status:** PRE-REGISTERED before the run. No run-4 result known when written.
No retune after results. No secrets. No authority keys. No execution. No spend.
No adoption. No promotion.

Created 2026-12-05 after run 3 (`p1v3/results.json`: block 0.5342, param F1
0.7945, schema/contract 1.0, guard 0, replay 0, ECE 0.2592 FAIL, verdict
`stop`). Runs 1-3 are NOT retuned or re-scored.

## Single change vs run 3

`nn.CrossEntropyLoss(label_smoothing=0.1)` for the block-choice head and the
shuffled-control head. Everything else is identical to run 3: same folds
(salt `devjev-p1-cv-20261205`), same nested calibration (temperature on
inner-val), same encoder/heads/hyperparameters/seeds, same assemble step,
same gates and artifacts.

## Gates (same as run 3; out-of-fold aggregates)

block_choice_accuracy >= 0.50; param_fill_f1 >= 0.50; schema_valid >= 0.99;
contract_success >= 0.90; guard_violations = 0; replay_mismatches = 0;
ECE <= 0.10; shuffled_control <= chance + 0.05; nondegeneracy; heldout_unseen;
in_sample_check separate; retry <= 2; no_promotion.

A failed floor is an honest negative and is never edited afterwards.

## Artifacts (`p1v4/`)

Same set as run 3 (`results.json`, `per-fold.json`, `predictions.json`,
`in-sample.json`, `shuffled-control.json`, `ece.json`, `guard-scan.json`,
`replay-check.json`, `nondegeneracy.json`, `split-declaration.json`,
`assembled/*-pack.yml`; never executed).

## Unit

`devjev-code-block-assemble` `v0r4-cv-ls`. No capability claim without all
gates; no promotion without human review.
