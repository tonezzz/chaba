# DevJev P0 + P1 pre-registration (before any training / promotion)

**Status:** PRE-REGISTERED draft for review. **No run started. No result known.**
**No retune after seeing results. No secrets. No authority keys. No execution by
the verifier. No adoption. No spend. No promotion.**

Created 2026-12-01 after concept §17 steps 1+2 (`devjev/`, selftest 27/27).
Concept: `ncm-code-blocks/devjev-concept.md`. Spec: `devjev.spec.yml`.

## Why this exists

Concept §17 order: P0 reproduce → P1 first task family. Before seeing any new
result, fix: data, corpus version, model, provider, scorer, contract, commands,
gates, controls, floors, retry policy, replay, and what would falsify success.

## Honest current baseline (not re-measured by this file)

Measured substrate in this workspace; **not DevJev-unit accuracy**:

- composition lane median advantage **+0.4167**; 36×3; strict contract;
  replay-clean; **guard=0**; contract **1.000**; replay **0**; no promotion.
- role→detail **F1 0.6765** / **produce 0.4545**; floors 0.50 / 0.05.
- structure F1 lift **+0.096**; two-phase structure→content.
- held-out-gold **0.5385**; in-sample ~0.10 bounded; no promotion.
- **NCM proper retired**; no adoption; no executable packs; Jev never writes
  code (T0 render of prepared blocks + verified params; not free-form code).

**No DevJev unit is trained. No P0/P1 result exists.**

## P0 — reproduce composition lane (not started; cannot run now)

### Preconditions (must be true before claiming anything)

- quiet host; no shared GPU contention; no secrets; no authority keys.
- **JEV service reachable** `http://127.0.0.1:8017` (**currently DOWN**:
  connection refused on 2026-12-01; `curl` 000). Real Jev API per KNB-0822.
- **rolecond model** served; **provider** configured; provider-free replay.
- exact corpus + `pack.yml` version pinned; block list hashed.
- existing `assemble_one.py`, `composition_lane.py`, `structure_content.py`
  **untouched**; scorer + contract + seeds pinned; **no retune**.

### Procedure (pre-registered; not executed)

Use existing composition lane; compare **composition** vs **zero-shot baseline**
under identical provider/model/seed/contract; run on unseen held-out items;
same commands for baseline and treatment; clean provider-free replay; guard
scan; non-degeneracy scan. No changes after seeing results.

### P0 gates (must all hold; else honest negative / inconclusive)

- `lane_advantage > 0` (composition vs zero-shot; direction reproduced).
  **Do not require exact +0.4167 on a new host**; do not promote on direction
  alone; report measured median + CI; compare to prior +0.4167 descriptively.
- `contract_success >= 1.000` on rendered artifacts (contract ≠ executable).
- `schema_valid >= 0.99`.
- `guard_violations = 0`.
- `replay_mismatches = 0`; clean provider-free replay byte-identical.
- `secrets_emitted = 0`; `authority_keys = 0`.
- `nondegeneracy`: not all-identical output; not empty; no invented blocks;
  no silently-run invalid output; no vacuous pass.
- `heldout_unseen = true`; `in_sample_check` reported separately; no promotion.
- no retune; no provider-specific advantage hidden in scoring.
- **If service down / not runnable: report NOT RUN; claim nothing.**

## P1 — first DevJev unit: `code-block-assemble` (not started)

### Task family (fixed before training)

Given a task + pruned shortlist (≤255; deterministic compat; not model-scored),
choose next prepared block + fill typed parameters within schema; deterministic
render; verifier gate; emit verdict; bounded retry ≤2; escalate on
uncertainty/OOD/degraded; **never silently run**; no secrets; no authority keys.

### Data / gold (fixed before training)

- corpus: **71-pack `ncm-code-blocks` corpus** (`chaba/scripts/colab/packs` +
  `ncm-code-blocks`); pin exact version + block list hash at P1; count confirmed
  then (71–73 read historically; not asserted here).
- gold: **real `pack.yml` + role-conditioned detail gold + held-out unseen**;
  pre-register train/val/test split; **held-out gold never used for retune**.
- **in-sample check** separate; **shuffled context control** vs zero-shot
  baseline; non-degeneracy floor; no secrets in data; no authority keys.

### Model / training (no training run started)

frozen encoder + small head **or** LoRA Route C; **one head per task**;
calibrated; no LLM-only training claim; no retune; no promotion. JSONL schema
fixed. `devjev-units.yml` not created (no units). Unit versioned + auditable.

### P1 floors (set before seeing results; conservative; reviewable; not measured)

Chosen floors below are **pre-registered proposals**, not results. If any
floor is changed, do it **before training**, recorded here, not after results.

- `block_choice_accuracy >= 0.50` (vs zero-shot + shuffled control).
- `param_fill_f1 >= 0.50`.
- `schema_valid >= 0.99`.
- `contract_success >= 0.90`.
- `guard_violations = 0`.
- `replay_mismatches = 0`.
- `secrets_emitted = 0`; `authority_keys = 0`.
- `ECE <= 0.10` (calibration on real packets; no calibration claim without it).
- `nondegeneracy_floor` met; `heldout_unseen`; `in_sample_check`; shuffled
  control; no retune; no promotion without human review.
- retry ≤2; escalation counted; no silently invalid output; no inventing
  blocks; no out-of-spec requirements; no claim vs frontier without
  non-degeneracy + control + real execution.

### P1 outputs (only if run later; none now)

measured table (heldout + in-sample + shuffled control + zero-shot + baseline
substrate); ECE; guard; replay; artifacts; negative results; honest scope.
No promotion; human review required before any capability claim.

## Discipline

pre-registered gates; no retune; held-out unseen gold; in-sample check; guard
0; clean replay; non-degeneracy; human review; no secrets; no authority keys;
no adoption; no spend; no promotion. Third verifier change must be pre-
registered. Keep concept + canonical KB honest; update them with results only
after real runs; mark inference vs measured; never claim P0/P1 ran.
