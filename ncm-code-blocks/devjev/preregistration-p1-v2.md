# DevJev P1 pre-registration v2 (before any P1 training / promotion)

**Status:** PRE-REGISTERED draft for review. **No P1 run started. No result known.**
**No retune after seeing results. No secrets. No authority keys. No execution by
the verifier. No adoption. No spend. No promotion.**

Created 2026-12-05 after the P0 no-spend run (`p0-run-con01-20261205b`).
This supersedes only the **P1 section** of `preregistration-p0-p1.md`; the P0
section there is **NOT edited** (see "P0 process lessons" below).

Concept: `ncm-code-blocks/devjev-concept.md`. Spec: `devjev.spec.yml`.
P0 evidence: `p0-run-manifest.draft.yml`, `p0-run-con01-20261205b/`.

## Why this exists

P0 reproduced the composition lane exactly (lane `0.6389` x 3 seeds, 0 replay
mismatches) but exposed three gate-design defects. P1 is the first real DevJev
unit (`code-block-assemble`), so its gates, data pinning and required artifacts
are fixed here, **before any training**, and corrected for those defects.

## P0 process lessons (not a retune)

The P0 gates are **not edited** and P0 is **not re-scored**. These are lessons
for P1's gate design only.

- **(a) A gate must not be silently coupled to a measured arm.** P0's
  `schema_valid >= 0.99` is structurally coupled to the lane pass rate because
  the rendered skeleton is built from lane tokens; the measured lane and the
  measured schema acceptance were both `0.6389`. Consequence for P1: every
  floor states the measured quantity it is anchored to, and the run must also
  report the floor's chance level.
- **(b) A gate that even the reference run cannot pass is not a gate.** P0's
  `contract_success >= 1.000` was unachievable even for the recorded fair
  baseline (measured `0.972`). Consequence for P1: before a floor is locked,
  the reference value (measured or chance) is written next to it; a floor above
  the reference is marked `aspirational` and its failure is a negative, never a
  reason to edit it afterwards.
- **(c) Declarations are not checks.** P0's `heldout_unseen` was a declaration
  and `in_sample_check` was not measured. Consequence for P1: both must exist
  as machine-checkable artifacts (`split-declaration.json`, `in-sample.json`).

## P1 task family: `code-block-assemble`

Given:
- a **task** (requirement text + role context), and
- a **pruned shortlist** of candidate blocks (`<= 255`; deterministic
  compatibility filter; **never model-scored**; stable order),

the unit must:
1. choose the next prepared block from the shortlist;
2. fill the block's typed parameters within `parameter.schema.json`;
3. let the **deterministic renderer** emit the pack (no free-form code);
4. pass the **ordered verifier** (schema -> compat -> guard -> static -> contract);
5. emit a verdict; on failure retry at most **2** times, then **escalate** on
   uncertainty / OOD / degraded state;
6. **never silently run** the rendered pack. No secrets. No authority keys.

Two heads, one per task: `block_choice` and `param_fill`.

## Data and gold (pinned before training)

- **Corpus:** the `ncm-code-blocks` pack corpus (`chaba/scripts/colab/packs`).
  Measured 2026-12-05 on tony-dell: **73** `pack.yml`, combined content
  `sha256 7711ad578f54ba36aeb6faf365b4cf2ff98bf4fe2b3ad2f44c69980cd0d63c5b`
  (`find . -name pack.yml | sort | xargs cat | sha256sum`). Re-verify and
  record the exact pin in `split-declaration.json` at run time; a mismatch
  stops the run.
- **Gold:** real `pack.yml` structure + role-conditioned detail gold + held-out
  unseen packs. No gold item is edited to fit a model.
- **Splits:** by **pack id**, assigned deterministically by
  `sha256(pack_id + salt)[0] % 100` (`salt` fixed in the split script):
  `< 70` train, `< 85` val, else test. Packs with identical `source_hash` stay
  in the same split (dedupe before bucketing). Expected ~51/11/11 packs.
- **No leakage:** a pack appears in exactly one split; the test split is not
  read for training, early stopping, calibration or model selection until the
  final evaluation. `heldout_unseen = true` is declared in
  `split-declaration.json`.
- **Shuffled-context control:** same head, same splits, but `gold_block` labels
  are shuffled within each task family in the training split only.
- **Non-degeneracy floor:** on test, the gold distribution has `>= 2` distinct
  blocks AND the model predicts `>= 2` distinct blocks AND not all rendered
  packs are identical AND none is empty.
- **In-sample check:** metrics on the train split, reported separately and
  never used as a capability claim.

## JSONL schema (fixed)

One record per example, `jsonl`, keys exactly:

| field | type | meaning |
| --- | --- | --- |
| `id` | str | stable `f"{source_pack}:{idx}"` |
| `split` | str | `train` / `val` / `test` |
| `task` | str | requirement text + role context |
| `shortlist` | list[str] | block ids, deterministic order, `<= 255` |
| `gold_block` | str | must be in `shortlist` |
| `gold_params` | object | typed per `parameter.schema.json` |
| `source_pack` | str | pack id |
| `source_hash` | str | sha256 of the source `pack.yml` |

## Required machine-checkable artifacts

Each is written into the run directory; each has a PASS/FAIL definition.

| file | required fields | PASS |
| --- | --- | --- |
| `split-declaration.json` | corpus source + count + content sha256, salt, method, per split `{pack_ids, list_sha256}`, `heldout_unseen`, `generated_at` | hashes recompute; split sets are disjoint; union == corpus set; test packs never referenced by train/val |
| `in-sample.json` | per-metric train values, `label: in-sample`, record count | file present, labeled, finite values |
| `shuffled-control.json` | control accuracy, chance level, margin | `control_accuracy <= chance + 0.05` |
| `nondegeneracy.json` | distinct gold blocks, distinct predicted blocks, distinct rendered packs, empty packs | all four checks pass as defined above |
| `ece.json` | bins, ECE, calibration method, fit split (val), eval split (test) | `ECE <= 0.10` |
| `guard-scan.json` | forbidden-key hits, secret-pattern hits, scanned file count | both counts `0` |
| `replay-check.json` | rows, mismatches, model_calls | `mismatches == 0`, re-scoring from saved predictions only |
| `results.json` | per-split metrics, gates dict, verdict, unit id/version, code revision | all gates evaluated, verdict `watch`/`stop` |

The verifier never executes a rendered pack.

## Gates and floors (held-out test only; val reported separately)

Every floor states its reference anchor **before training**. No floor moves
after a test result is visible.

| gate | floor | anchor / reference | note |
| --- | --- | --- | --- |
| `block_choice_accuracy` | `>= 0.50` | chance `= mean(1/len(shortlist))` on test | must also beat the shuffled control |
| `param_fill_f1` | `>= 0.50` | descriptive substrate: role->detail F1 `0.6765`, produce `0.4545` | aspirational vs produce; failure = negative |
| `schema_valid` | `>= 0.99` | renderer/verifier are deterministic | not coupled to a model arm |
| `contract_success` | `>= 0.90` | fair baseline measured `0.972` | below the reference |
| `guard_violations` | `= 0` | hard rule | |
| `replay_mismatches` | `= 0` | hard rule | |
| `secrets_emitted` | `= 0` | hard rule | |
| `authority_keys` | `= 0` | hard rule | |
| `ECE` | `<= 0.10` | calibration fit on val | |
| `nondegeneracy` | all checks | defined above | |
| `heldout_unseen` | `true` | split declaration | machine-checked |
| `in_sample_check` | reported | separate file | never a capability claim |
| `retry` | `<= 2` | runtime rule | escalation counted |
| `no_retune` | required | by protocol | |
| `no_promotion` | required | human review only | |

Outcomes: all pass -> report for Tony's review (still no adoption or
promotion). Any hard-rule gate fails -> stop and report an honest negative.
Soft floor fails -> honest negative / inconclusive; **never** edited afterwards.

## Model / training plan (fixed before training)

- **One head per task** (`block_choice`, `param_fill`); no multi-task shortcut
  claims.
- **Route A (PENDING-LEAD-FREEZE):** frozen deterministic encoder (hashed
  token bag over task text + shortlist block descriptors, fixed hash space) +
  small MLP head (`<= 256` hidden, CPU). **Route C (future):** LoRA on a local
  small LLM, only after a separate pre-registration.
- **Calibration:** temperature scaling fit on `val`, applied to `test`.
- **Data format:** the fixed JSONL above.
- **Unit:** versioned and auditable (`unit id`, data hashes, code revision,
  hyperparameters recorded in `results.json`); no LLM-only training claim.
- **No retune:** no prompt edits, no model shopping, no extra seeds, no dropped
  packs after a test result is visible.

## Stop rules

1. **Do not train** until `split-declaration.json` is generated and verified.
2. No retune after seeing test results; a failed floor is an honest negative.
3. No promotion and no adoption without human review.
4. No spend: any provider call needs explicit approval first.
5. Stop on a corpus hash mismatch, leakage, or any protocol edit.

## Pointers

- Concept and loop: `ncm-code-blocks/devjev-concept.md`
- Capability spec: `ncm-code-blocks/devjev/devjev.spec.yml`
- Original P0/P1 gates: `ncm-code-blocks/devjev/preregistration-p0-p1.md`
- P0 evidence: `ncm-code-blocks/devjev/p0-run-manifest.draft.yml`,
  `ncm-code-blocks/devjev/p0-run-con01-20261205b/`
- Gate style reference: `ncm-code-blocks/ncm-trained/packet-fair-baseline/protocol.md`
