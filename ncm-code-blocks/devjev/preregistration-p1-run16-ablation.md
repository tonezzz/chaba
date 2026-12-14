# DevJev P1 run 16 pre-registration (ablation: temperature only vs regularization only)

**Status:** PRE-REGISTERED before either arm runs. No run-16 result known when
written. No retune after results. No secrets. No authority keys. No execution.
No spend. No adoption. No promotion.

Created 2026-12-06 after run 15 (`p1v15/results.json`: all gates pass, block
0.6865, ECE 0.0839, McNemar vs run 14 p=0.8145 -> no accuracy change), which
changed two things at once. Run 15's pre-registration requires this ablation
before attributing its result to a specific change. Runs 1-15 are NOT retuned
or re-scored.

## Arms (each differs from run 14 by exactly ONE change)

| arm | change vs run 14 | calibration | regularization |
| --- | --- | --- | --- |
| **16a** | B only | temperature scaling on inner-val | dropout 0.3, WD 1e-3 |
| **16b** | A only | isotonic on inner-val | dropout 0.5, WD 1e-2 |

Everything else is identical to run 14 in both arms: dataset `p1s5`, hashed
encoder, head architecture, epochs, lr, seeds, folds and salt
`devjev-p1-cv-20261205`, parameter heads, control, assemble step and every
gate. ECE is the corrected top-1 measurement. Both arms are the same code as
run 14 with exactly their one declared edit (asserted patch).

## Nondeterminism note

Fold 0's head init depends on process-global RNG state and is not seeded (see
run 9 notes); folds 1-4 are bitwise reproducible. Each arm has its own fold-0
init, and the reference run 14 artifact `p1v14/` was regenerated (acc 0.6898,
ECE 0.1104; original record 0.6848, 0.1020). McNemar comparisons therefore
carry fold-0 noise; per-arm per-fold numbers are reported.

## Gates (same as run 14; out-of-fold aggregates, all must pass)

| gate | floor |
| --- | --- |
| `block_choice_accuracy` | `>= 0.50` (chance 0.0769, majority 0.4554) |
| `param_fill_f1` | `>= 0.50` |
| `schema_valid` | `>= 0.99` |
| `contract_success` | `>= 0.90` |
| `guard_violations` | `= 0` |
| `replay_mismatches` | `= 0` |
| `ECE` (top-1) | `<= 0.10` |
| `shuffled_control` | `<= max(chance, majority) + 0.05` |
| `nondegeneracy` | all checks |
| `heldout_unseen` | `true` |
| `in_sample_check` | separate |
| `retry` | `<= 2` per row |
| `no_promotion` | required |

A failed floor is an honest negative; never edited afterwards.

## Secondary metric

`fetch_family_accuracy` (run 14 regenerated reference: 0.4569, n=116).

## Pre-declared reading

- **16a reproduces the ECE pass** (<= 0.10) with accuracy within noise vs run
  14: the calibration fix was B alone; the regularization change is dropped
  and the recipe simplifies to run 14 + temperature.
- **16a fails ECE**: run 15's pass depended on the A+B combination (or fold
  noise); keep run 15 as the unit and record the interaction.
- **16b changes accuracy significantly** (McNemar p <= 0.05): regularization
  mattered for accuracy; the sign decides which direction.
- **16b also fixes ECE**: regularization was the real cause, not calibration.
- **Neither arm alone reproduces run 15's ECE pass**: interaction; A+B stays
  the recorded unit and no single-change attribution is made.
- All arms are descriptive comparisons; none is a promotion.

## Artifacts (`p1v16a/`, `p1v16b/`)

Same set as run 14 per arm.

## Units

`devjev-code-block-assemble` `v0r16a-temp-only` and `v0r16b-reg-only`. No
capability claim without all gates; no promotion without human review.
