# DevJev P1 run 15 pre-registration (stronger regularization + temperature calibration)

**Status:** PRE-REGISTERED before the run. No run-15 result known when written.
No retune after results. No secrets. No authority keys. No execution. No spend.
No adoption. No promotion.

Created 2026-12-06 after run 14 (`p1v14/results.json`: block choice 0.6848,
significant vs run 9; **ECE 0.1020 fails the 0.10 gate by 0.002**; in-sample
0.9989 vs OOF 0.6848). Runs 1-14 are NOT retuned or re-scored.

## Why run 15

Run 14's two measured weaknesses:

1. **Heavy overfit**: in-sample accuracy 0.9989 vs OOF 0.6848 at n=606.
2. **Calibration just over the gate**: ECE 0.1020 (floor 0.10), with high
   per-fold variance (0.0885-0.2452).

Regularization targets the first; a lower-variance calibration method targets
the second.

## Declared changes vs run 14 (exactly two, pre-registered together)

**A. Stronger regularization** (one change; two standard knobs moved together
as a single step, not a search):

| knob | run 14 | run 15 |
| --- | --- | --- |
| `DROPOUT` | 0.3 | 0.5 |
| `WD` (AdamW weight decay) | 1e-3 | 1e-2 |

**B. Calibration method**: isotonic regression fit on inner-val
(max-prob -> correctness) becomes **temperature scaling**: a single `T` fit on
inner-val logits by NLL using the existing `t1.temperature_fit` grid
(0.5-3.0, step 0.05). The predicted block (`argmax`) is unchanged; only the
confidence used for ECE changes. Per-fold `T` is reported.

Everything else is identical to run 14: dataset `p1s5` (same 606 examples,
gold and pack splits), hashed encoder, head architecture, epochs, lr, seeds,
folds and salt `devjev-p1-cv-20261205`, parameter heads, control, assemble step
and every gate. ECE is the corrected top-1 measurement.

## Why both together

Proposed as one step and approved by the user ("pre-register and run it").
Attribution is pre-declared: per-fold `T` and per-fold ECE are reported, and
McNemar against run 14 isolates any accuracy change. If gates pass, a run 16
ablation (A only vs B only) is required before attributing the result to a
specific change; run 15 makes no per-change claim.

## Gates (out-of-fold aggregates; all must pass)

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
| `in_sample_check` | reported separately |
| `retry` | `<= 2` per row |
| `no_promotion` | required |

A failed floor is an honest negative; never edited afterwards.

## Secondary metrics (declared, NOT gates)

- `fetch_family_accuracy` (run 14 reference: 0.4483, n=116).
- `in_sample_accuracy_mean_fold` (expected to DROP under stronger
  regularization; that is the point, not a failure).

## Pre-declared reading

McNemar against run 14's saved predictions (same folds and gold):

- **significant block-accuracy DROP** (p <= 0.05): the regularization step was
  too strong; the regularization line stops.
- **ECE passes and accuracy within noise**: all gates pass -> `watch`. Run 16
  ablation (A only vs B only) before attributing.
- **ECE still fails**: the temperature-calibration line stops; report
  classwise ECE to locate the residual miscalibration.
- **significant IMPROVEMENT**: stronger regularization helped generalization;
  still no promotion without human review.

## Artifacts (`p1v15/`)

Same set as run 14 (`results.json`, `predictions.json`, `per-fold.json`,
`in-sample.json`, `shuffled-control.json`, `ece.json`, `guard-scan.json`,
`replay-check.json`, `nondegeneracy.json`, `split-declaration.json`,
`assembled/`).

## Unit

`devjev-code-block-assemble` `v0r15-reg-temp`. No capability claim without all
gates; no promotion without human review.
