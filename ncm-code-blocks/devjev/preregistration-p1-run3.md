# DevJev P1 run 3 pre-registration (grouped 5-fold CV + nested calibration)

**Status:** PRE-REGISTERED before the run. **No run-3 result known when this was
written.** No retune after results. No secrets. No authority keys. No execution
of rendered packs. No spend. No adoption. No promotion.

Created 2026-12-05 after run 2 (`p1v2/results.json`: schema 1.0, contract 1.0,
guard 0, replay 0, ECE 0.5608 FAIL, verdict `stop`). Runs 1 and 2 are NOT
retuned or re-scored; this is a new measurement design.

## Why run 3

The 6-pack single test split makes every metric swing by 1/6 and the ECE is
dominated by fitting a temperature on 9 val examples. Run 3 measures the same
unit with a stable, fully held-out scheme: every pack is predicted exactly
once, and calibration is fit without touching the held fold.

## Design (single change: evaluation scheme)

- **Grouped 5-fold CV by pack:** fold = `sha256(pack + "devjev-p1-cv-20261205")[:2]
  % 5`; a pack is never split across folds.
- For each fold `f`: held-out = fold `f`; inner-val = fold `(f+1) % 5`;
  inner-train = the remaining 3 folds.
- Train the frozen-config unit on inner-train (same encoder, heads, seeds and
  hyperparameters as run 2: `DIM=4096, HIDDEN=128, dropout 0.3, lr 0.01,
  wd 0.001, epochs 300, seed 42`).
- Fit temperature on inner-val logits, apply it to the held fold.
- Predict the held fold: block choice + every parameter head.
- Assemble each held example (predicted block + params -> catalog defaults ->
  `renderer.render` -> `verifier.verify`, one retry with catalog defaults,
  then escalate).
- Aggregate all 73 out-of-fold predictions. Report per-fold values, mean and
  standard deviation; no fold is dropped.

## Gates (out-of-fold aggregates; all must pass)

| gate | floor |
| --- | --- |
| `block_choice_accuracy` | `>= 0.50` (chance 1/24 = 0.0417) |
| `param_fill_f1` | `>= 0.50` (micro over `name=value`) |
| `schema_valid` | `>= 0.99` |
| `contract_success` | `>= 0.90` |
| `guard_violations` | `= 0` |
| `replay_mismatches` | `= 0` (rebuild from saved predictions, 0 model calls) |
| `ECE` | `<= 0.10` (out-of-fold calibrated confidence, 10 bins) |
| `shuffled_control` | `<= chance + 0.05` |
| `nondegeneracy` | >= 2 distinct predicted blocks, >= 2 assembled packs, params not identical |
| `heldout_unseen` | `true` (per fold; inner-val never trained on) |
| `in_sample_check` | reported separately (inner-train accuracy per fold) |
| `retry` | `<= 2` per example |
| `no_promotion` | required |

A failed floor is an honest negative; it is never edited afterwards.

## Artifacts (`p1v3/`)

`results.json`, `per-fold.json`, `predictions.json`, `in-sample.json`,
`shuffled-control.json`, `ece.json`, `guard-scan.json`, `replay-check.json`,
`nondegeneracy.json`, `split-declaration.json` (fold lists + hashes),
`assembled/*-pack.yml` (never executed).

## Unit

Same unit `devjev-code-block-assemble`, version `v0r3-cv`; frozen encoder +
MLP heads; temperature per fold. No LLM-only claim. No promotion without
human review.
