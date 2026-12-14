# DevJev P1 run 2 pre-registration (assemble loop, catalog-aligned)

**Status:** PRE-REGISTERED before the run. **No run-2 result known when this was
written.** No retune after results. No secrets. No authority keys. No execution
of rendered packs. No spend. No adoption. No promotion.

Created 2026-12-05 after run 1 (`p1/results.json`: verdict `stop`, ECE failed)
and after the block catalog v0 (`p1/block-catalog.v0.json`, 24/24
render+verify with catalog defaults). Run 1 is NOT retuned or re-scored; this
is a new run with a new design.

## Why run 2

Run 1 could not measure `schema_valid` / `contract_success` (no block catalog)
and its parameter gold was coarse buckets, which the deterministic renderer
cannot consume. The catalog now exists, so run 2 measures the full loop:

  choose block -> fill typed params -> deterministic render -> ordered verify
  -> verdict (retry <= 2, then escalate)

## Single design change vs run 1

- `gold_params` are the **catalog-aligned numeric parameters** read from each
  real `pack.yml` (`gpu_gb`, `disk_gb`, `ram_gb`, `egress_only_ok`,
  `timeout_s`, `venv`) instead of quantized bucket tokens.
- Parameter heads are **one classification head per parameter** over the values
  seen in the train split (binary for flags), input = hashed task features +
  gold-block one-hot (as run 1).
- Assemble step: apply the predicted block and predicted params on top of the
  catalog block defaults, render with `renderer.render`, verify with
  `verifier.verify`; on rejection retry once with catalog defaults; then
  escalate.
- Everything else is frozen exactly as run 1: same 73-pack corpus pin
  (`7711ad57…`), same salt and therefore the same 58/9/6 split, same task text
  (role stripped, anti-leak), same 24-role shortlist, same seeds, same
  hyperparameters (`DIM=4096, HIDDEN=128, dropout 0.3, lr 0.01, wd 0.001,
  epochs 300, seed 42`), same strict 2-try contract.

## Gates (held-out test only; val reported separately)

| gate | floor | note |
| --- | --- | --- |
| `block_choice_accuracy` | `>= 0.50` | chance = 1/24 = 0.0417 |
| `param_fill_f1` | `>= 0.50` | micro F1 over `name=value` tokens, assemble path |
| `schema_valid` | `>= 0.99` | assembled packs, renderer + verifier schema |
| `contract_success` | `>= 0.90` | assembled packs |
| `guard_violations` | `= 0` | |
| `replay_mismatches` | `= 0` | re-assemble from saved predictions, 0 model calls |
| `ECE` | `<= 0.10` | block head, temperature fit on val |
| `shuffled_control` | `<= chance + 0.05` | same head, shuffled train labels |
| `nondegeneracy` | all checks | >= 2 distinct predicted blocks on test, etc. |
| `heldout_unseen` | `true` | test split never used before final eval |
| `in_sample_check` | reported | separate file |
| `retry` | `<= 2` | escalation counted |
| `no_promotion` | required | |

A failed floor is an honest negative and is never edited afterwards.

## Artifacts (in `p1v2/`)

`p1.jsonl`, `results.json`, `in-sample.json`, `shuffled-control.json`,
`ece.json`, `guard-scan.json`, `replay-check.json`, `nondegeneracy.json`,
`predictions.json`, `assembled/*-pack.yml` (never executed).

## Model / unit

Frozen hashed-token-bag encoder; MLP heads (`block_choice`, one per parameter);
temperature scaling on val; unit id `devjev-code-block-assemble`, version `v0r2`.
No LLM-only claim. No promotion without human review.
