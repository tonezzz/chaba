# DevJev P1 run 7 pre-registration (dataset v4: masked stages + richer params)

**Status:** PRE-REGISTERED before the run. No run-7 result known when written.
No retune after results. No secrets. No authority keys. No execution. No spend.
No adoption. No promotion.

Created 2026-12-05 after run 6 (`p1v6/results.json`: block 0.5984, ECE 0.1444,
control gate failed against uniform chance, verdict `stop`). Runs 1-6 are NOT
retuned or re-scored.

## Two declared changes vs run 6

1. **Dataset v4 (`p1s4/`):** next-stage examples plus **masked-stage** examples
   (prefix and suffix shown, the missing middle stage is the gold) = 606
   examples from the same 73 packs; splits 436/90/80 examples (58/9/6 packs,
   same salt and pack folds). `gold_params` add the real substrate counts
   `count_fetch` and `count_artifacts` (8 params total), so param F1 is NOT
   comparable to run 6 and is judged only against this run's floor.
2. **Control gate anchored to the majority baseline:** with 13 imbalanced
   classes a shuffled-label model reaches the majority rate (0.4229 in run 6),
   so the uniform-chance control floor was miscalibrated (a gate-design
   lesson, recorded in run 6; run 6 is not re-scored). Run 7's primary control
   gate is `control_accuracy <= max(uniform_chance, majority_rate) + 0.05`.
   The uniform-chance comparison is still reported for transparency.

Everything else is identical to run 6: same folds (`devjev-p1-cv-20261205`),
nested calibration, encoder/heads/hyperparameters/seeds, assemble step against
the stage catalog, retry rule.

## Gates (out-of-fold aggregates; all must pass)

| gate | floor |
| --- | --- |
| `block_choice_accuracy` | `>= 0.50` (chance 0.0769) |
| `param_fill_f1` | `>= 0.50` |
| `schema_valid` | `>= 0.99` |
| `contract_success` | `>= 0.90` |
| `guard_violations` | `= 0` |
| `replay_mismatches` | `= 0` |
| `ECE` | `<= 0.10` |
| `shuffled_control` | `<= max(chance, majority) + 0.05` |
| `nondegeneracy` | all checks |
| `heldout_unseen` | `true` |
| `in_sample_check` | separate |
| `retry` | `<= 2` |
| `no_promotion` | required |

A failed floor is an honest negative; never edited afterwards.

## Artifacts (`p1v7/`)

Same set as run 3.

## Unit

`devjev-code-block-assemble` `v0r7-stage-v4`. No capability claim without all
gates; no promotion without human review.
