# NCM code-block exploration — stable copy

This directory is the surviving workspace for the NCM code-block experiments.
The original chaba checkout (`/home/tony/CascadeProjects/chaba`) was reset
repeatedly by external automation, deleting untracked harnesses, packets and
job records. Live board effects (OPS-1325 comments) and the
`ncm-code-blocks-external-ideas.md` doc survived there; this copy is stable.

## Current state (reconstructed from session record)

| stage | result |
|---|---|
| P0′ offline feasibility | PASS, `watch` — 42 rows, 0 schema errors, provider-free replay |
| P1′ v1 (unique pack names) | FAIL — sequential level generation cascades errors |
| P1′ v2 (block roles) | FAIL — L1 fixed (+0.056), L2/L3 still worse than control |
| P1″ level-parallel toy | PASS, `watch` — L3 F1 0.925 vs identity 0.664 / global 0.615 |
| P2′ Phase A offline proxy | PASS, `watch` — B−A median +1.000 vs a template floor |
| P2′ Phase B v2 (JevTeam + local qwen3:0.6b) | PASS replay, `watch` — 144 rows, A 0/36 (fidelity 0.467), B 36/36, C 36 escalated, D 36/36; median +1.000 |
| stronger-baseline checks | qwen3:4b 11/12 timeouts; llama3.2:3b aborted (host load 43–52, swap full) — **+1.000 remains unvalidated** |

## Standing caveats

- Phase B used the live **JevTeam** lane (`open-jev`, gemma-3-4b on
  `tony-omen:8777`) for Choice, not the hosted TypeSafe API (no key).
  3/12 Choice calls timed out and were recorded as fallbacks.
- B is the P1″ linear denoiser, not a trained NCM; C (full NCM) is blocked.
- No adoption, production route, GPU or paid spend follows from any result.
- Card: OPS-1325 / `ncm-code-blocks-detail-composer` (column `review`).

## Files

- `ncm-code-blocks-external-ideas.md` — sourced Google/GitHub precedents.
- `bestofk.py` — self-contained cheap probe: best-of-k + adaptive depth,
  reading pack.yml from chaba read-only, using local Ollama glue and the
  local denoiser. Packet output in `packet/`.
- `corpus/live.json` — recorded provider outputs (created by `bestofk.py`).

## Best-of-k probe status (2026-11-25) — blocked by host load

`bestofk.py` was started here but aborted after 7 calls: `tony-omen` load
average reached **75.9** and even pinned `qwen3:0.6b` calls took 38–120s,
with 4 of 7 hitting the 120s cap (the same model previously ran in 2–20s).
No packet was produced; the script and this workspace are intact and the
run starts fresh when the host is quiet (`bestofk.py` writes and then
reuses `corpus/live.json`). **No result was claimed at that point.**

### Resumed run (2026-11-25 evening) — partial, n=5

All 36 glue calls completed (34 `ok`, 2 timed out), but 21 returned empty
content under host load, so only **5 of 12 tasks** had parseable glue and
entered the analysis:

| arm | pass rate | fidelity | L1 | L2 | L3 |
|---|---|---|---|---|---|
| A glue k=1 / k=3 | 0.000 | 0.411 | 0.503 | 0.217 | 0.513 |
| B detail k=1 / k=3 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |

- Δ(B−A) = 1.000 at both k=1 and k=3; adaptive L1 accept 5/5.
- Best-of-k changed nothing (all A candidates bad, all B perfect). Adaptive
  depth suggests these tasks need no L2/L3 refinement.
- **Not a validation**: n=5 biased subset, oracle-style selection, and the
  host is saturated again (load 80). Phase B stays `watch`/unvalidated.
- Packet: `packet/results.json`, `packet/report.md`.

## Structure/content split toy (2026-11-25) — completed, local-only

`structure_content.py` (ChainCoder-style, 71 real packs, no provider/GPU):

| model | structure F1 | content F1 |
|---|---|---|
| single-stage (all bits) | 0.7743 | 0.5404 |
| two-stage (outline → details) | **0.8707** | 0.5087 |

Two-stage improves the outline (+0.0964) but slightly hurts detail (−0.0317)
— the predicted structure feeds errors into the content stage, matching the
hcr-core per-level error-compounding warning. Exploratory only: hand-designed
YAML structure, coarse quantized content, linear denoisers; not NCM quality.
Packet: `structure-packet/`.

## Next-detail ordering toy (2026-11-25) — completed, local-only

`next_detail_order.py` (DetailFlow-style, 71 packs, 57 detail tokens, no
provider/GPU/spend). L0 role is given, not generated. Learned order uses
role↔token mutual information as a resolution proxy; fixed order is
L1 needs → L2 kinds → L3 schema → content values.

| order | token-set F1 | first-token hit |
|---|---|---|
| learned (resolution proxy) | 0.6159 | 0.4366 |
| fixed (L1→L2→L3→content) | 0.6106 | 0.7324 |

Overall gain is marginal (+0.0053) and mixed: learned recovers the `timeout`
group (0.4366 vs **0.0000** in fixed, where it is generated last and lost to
cascade) but degrades first-token hit (0.437 vs 0.732) and schema F1
(0.696 vs 0.714). Ordering mainly determines *which late group gets lost*.
Toy model, IG proxy, sequential cascade; not NCM quality. Packet:
`detail-order-packet/`.

## Depth ablation (2026-11-25) — hypothesis NOT supported

`shallow_ablation.py` compares generating all 57 detail tokens in 1, 2 or 4
groups (role given; each group predicted from role + previous groups, gold in
training, predicted at inference):

| depth | token-set F1 |
|---|---|
| 1 group (all parallel) | 0.6600 |
| 2 groups (structure → content) | 0.6538 |
| 4 groups (needs → kinds → schema → content) | **0.6665** |

Differences are tiny (≤0.013) and 4 groups is slightly best on nearly every
per-group F1 — so this toy gives **no evidence** that a shallower hierarchy
reduces error. Possible reason: only 4 levels and early groups are high
precision (need F1 0.756), so the cascade hcr-core observed at depth 3–5 does
not materialise here. Do not use this to justify adding levels either: all
models are toy ridge regressors, not NCM. Packet: `depth-packet/`.

## Alternate-host rerun (2026-11-25) — stronger baseline, gap persists

`alt_hosts_probe.py`: Choice via JevTeam `jevos` on idc02 (all 12 calls
timed out — idc02 load 16, 301 MiB free — recorded as fallbacks), glue via
**qwen2.5:7b-instruct on tony-dell** (load 2.4), 31/36 calls `ok`, 0 empty.
11 of 12 tasks analysable (doc-embeds-ss1 lost all 3 glue calls).

| arm | pass rate | fidelity | L1 | L2 | L3 |
|---|---|---|---|---|---|
| A glue k=1 / k=3 (7b) | 0.000 | 0.520 / 0.532 | 0.584 | 0.372 / 0.392 | 0.604 / 0.622 |
| B detail k=1 / k=3 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |

The stronger baseline improved fidelity (0.467 → 0.520/0.532) but stayed far
below the 0.75 floor; Δ(B−A) is still +1.000 at k=1 and k=3. Best-of-k helped
A slightly (+0.012) without producing any passes. Caveats remain: 11 tasks,
oracle-style selection, B is a denoiser, no real NCM. Packet: `alt-packet/`.

## JevOS supervision + Choice rerun (2026-11-26) — completed

Correction: the `idc02:8777` endpoint used earlier was **open-jev** (gemma-3-4b),
not JevOS. Real JevOS was the ad-hoc `./jev serve` on `idc03:8017` (`jevos-v5`).
Tony approved supervision via Ansible; new playbook
`/home/tony/CascadeProjects/chaba/ansible/playbooks/jevos-service.yml`
(copy in this workspace): check mode 0 failures, converge ok=8 changed=1,
unit active (`MainPID=4168893`), health 200, idempotency recheck changed=0.
12/12 Choice calls then succeeded via supervised `jevos-v5` (confidence
0.591–0.946); the recomputed packet is unchanged (Δ +1.000 at k=1/k3) — the
Choice lane was never the source of the gap. Packet: `jevos-packet/`; job
record `docs/ssot/jobs/nest/2026-11-26-jevos-service-supervision.yml`.

## Real CPU-trained NCM toy (2026-11-26) — Stage 1 gate FAILED

`ncm-trained/`: venv with torch 2.15.0+cpu, copied tracked `ncmthai` trainers
and `ncm-upstream` models, 3000 Sudoku boards, pre-registered gate
reconstruction accuracy >= 0.50. Stage 1 (real VQ-VAE, 14.90M params, 120
updates, 302s) reached CE 1.4422 but reconstruction accuracy only **0.29702**
< 0.50 → **stop**; generator not trained, per the gate. Earlier tracked runs
needed 250+ updates on 12k boards for ~96% reconstruction, but retuning after
a failed gate is not allowed — the verdict stands. First inline eval produced
no stdout and defaulted to 0.0; `eval_recon.py` corrected it to 0.29702 before
the decision, verdict unchanged. Packet: `ncm-trained/packet/`.

### Budget-matched rerun v2 (2026-11-26) — gate PASS

New pre-registration written before training
(`ncm-trained/packet-v2/pre-registration.json`): 250 updates / batch 64 /
12k boards, same tokenizer config, same 0.50 gate, 0.90 recorded as a target
from tracked history. Result: recon CE 2.89 → **0.2829**, accuracy
**0.80343** on 200 boards → gate PASS, verdict `watch`. The 0.90 target was
**not** reached. v1's 0.297 was therefore budget-bound, not an architecture
limit. Stage 2 generator was out of scope and not trained. Packet:
`ncm-trained/packet-v2/`.

### Stage 2 on frozen tokenizer (2026-11-26) — gate PASS, verdict watch

New pre-registration before training (loss decreases + wellformed >= 0.05 on
100 boards). Real level-parallel transformer (3.28M params) on the frozen v2
tokenizer: 200 updates / batch 64, CPU 9271s; loss 2.966 → 0.641, code acc
0.047 → 0.730. Sudoku eval: wellformed 1.000, **valid 0.000, solved 0.000**.
Both gates pass, so verdict `watch` — first end-to-end trained NCM evidence,
but zero valid/solved boards at this budget. First orchestrated launch died
with signal 4; direct faulthandler rerun completed, pre-registration predates
both. Packet: `ncm-trained/packet-stage2/`.

### Trained pipeline on pack tokens (2026-11-26) — Stage 1 PASS, Stage 2 FAIL

`packet-pack/`: 5,400 augmented variants of 71 real packs (81-token vocab),
440 held-out. Gates declared before training. Stage 1 VQ-VAE (5.20M params,
250 updates) recon accuracy **0.83758** ≥ 0.50 → PASS. Stage 2 transformer
(3.59M params, 100 updates, loss 5.037 → 2.485, train code acc 0.007 →
0.752) generated with a given L0 code: produce-token rate **0.000** (floor
0.05), mean token F1 0.018 → gate FAIL, verdict **stop**. Large train/eval
gap; no retune after failure. CPU fixes: vocab_size 12→11 heads, and
`ATEN_CPU_CAPABILITY=default` + `MKL_ENABLE_INSTRUCTIONS=AVX2` for SIGILL.
No paid spend/GPU.

### Realistic-L0 diagnostic (2026-11-26) — PASS, with a caveat

`packet-l0diag/`: new pre-registration; same trained generator, but level-0
conditioning uses tokenizer-encoded held-out pack variants instead of zeros.
Produce-token rate **1.000** (floor 0.05), mean token F1 **0.385** vs 0.018 /
0.000 with zeros → gate PASS. So the Stage 2 failure was mostly a conditioning
mismatch (zero L0 out of range). Caveat: `l0_unique=1` — the VQ-VAE collapsed
all variants to one level-0 code, so L0 carries no block choice information;
Variant B's decision plane is still not represented. No retraining/spend.

### Codebook-utilisation diagnostic (2026-11-26) — collapse confirmed

`packet-util/`: measured 600 train / 200 held-out pack variants through the
trained tokenizer. Levels 0–9 use **1 of 128 codes each** (entropy 0); level
10 uses 2, level 11 uses 3. So the collapse is near-total, not just L0. This
explains the L0 diagnostic (a constant but in-range code worked) and the
train/eval gap. A verification check first appeared to refute collapse because
direct and code-only accuracy both read 0.841 — but **76.8% of positions are
PAD**, and pad-excluded accuracy is only **0.301**, below the 0.50 floor. So the
collapse stands, and the pack-token Stage 1 gate result of 0.83758 is
**invalidated** (pad-inflated). No adoption from the pack-token pipeline.
Variant B needs a tokenizer whose coarse levels encode block identity and a
pad-excluded gate; fixing that requires a NEW pre-registered experiment.

### Sudoku vs pack codebook comparison (2026-11-27) — collapse common

`packet-util-compare/`: same 600-example diagnostic on both trained tokenizers.
Sudoku levels 0–9 use **1 of 128 codes each**, level 10 uses 2, level 11 uses 7;
pack uses 1/1/…/2/3. Collapse is therefore **not pack-specific** — it is in the
training recipe/budget. This weakens the earlier "first end-to-end trained NCM
evidence" claim: both stages ran, but the tokenizer never learned a useful
discrete hierarchy. Sudoku's wellformed 1.000 / valid 0 / solved 0 is consistent
with that. Any next tokenizer run must pre-register codebook usage and
pad-excluded reconstruction as gates.

### Anti-collapse tokenizer v2 (2026-11-27) — both gates FAIL, verdict stop

`packet-pack-v2/`: pre-registered pad-excluded recon >= 0.50 and usage >= 5
mean unique codes / >= 6 multi-code levels. Changes: commitment 0.1,
fine_drop 0.2, learned_l1_sampling off, quant_resi off, 600 updates. Result:
pad-excluded recon **0.000**, mean unique **1.000**, **0 of 12** levels with
more than one code — both gates fail. Overall accuracy 0.768 is pure padding.
Disabling the residual path made collapse worse. Per the rule, no retune;
further tokenizer work needs a genuinely different approach.

### Role-conditioned detail generator (2026-11-27) — both gates PASS

`packet-rolecond/`: new pre-registration (detail F1 >= 0.50, produce rate >=
0.05). Drops the collapsed VQ tokenizer entirely: a supervised MLP conditioned
only on the block role predicts all 81 detail tokens in one pass. Loss 0.410 →
0.124 over 40 epochs; held-out detail F1 **0.6765**, produce rate **0.4545** —
both gates PASS, verdict `watch`. Supports Variant B's composition premise, but
this is NOT NCM (no multiscale tokenizer / nested dropout / transformer) and
does not validate the earlier +1.000. No paid spend/GPU.

### End-to-end Variant B lane (2026-11-27) — gate PASS, verdict watch

`packet-variantb/`: pre-registered advantage floor +0.10 over recorded LLM
glue with zero guard violations. Live JevOS chose blocks on 12/12 tasks;
role-conditioned generator + deterministic compat produced skeletons;
compared with recorded qwen2.5:7b glue. Lane pass rate **0.8333** (mean
fidelity 0.8742) vs glue **0.5000** → advantage **+0.3333**, guard 0 → PASS.
Exploratory, NOT NCM (tokenizer path abandoned), small-model baseline; no
adoption or spend.

### KK-Mac cross-check (2026-11-27) — gate PASS, baseline caveat

`packet-kkmac-crosscheck/`: 12 tasks × 3 reps with qwen3:8b on KK-Mac Studio
(~5s/call, 5–10× faster than tony-dell). Lane 0.8333, glue 0.0000 in all reps,
median advantage +0.8333 → PASS. The glue arm genuinely returns parseable JSON
but usually omits `produce:` tokens, so the compat gate rejects it — this is a
prompt-contract failure, not proof the lane beats a well-prompted LLM. A real
import bug in the first attempt was detected, fixed and re-run before the
result. No adoption or spend.

### Scaled tony-dell run (2026-11-27) — gate PASS, verdict watch

`packet-variantb-scaled/`: 30 real packs × 3 reps, fresh qwen2.5:7b glue per
task/rep, 3,306s (~55 min). Lane 0.6333 in all three reps; glue 0.1333/0.1/0.1;
advantages +0.500/+0.533/+0.533, guard 0 → median +0.5333, PASS. Scaling down
both arms still leaves a stable advantage; harder roles (`probe`, `misc`,
`preview`) hurt the lane. Still not NCM and no adoption/spend.

### Free local GPU NCM run (2026-11-27) — both gates FAIL, verdict stop

`packet-gpu/`: tony-omen GTX 1650 (4 GiB) via the open-jev CUDA torch venv;
400 updates / batch 8 took only **32s**, yet pad-excluded recon **0.20013**
and all 12 codebooks still had **1 code each** — both gates fail. Speed is not
the bottleneck; the tokenizer objective/config is. No paid spend. Three launch
fixes (setsid args, NCM_PY inheritance, absolute data path) were made before
training; pure-Python deps added to the shared venv. Remote work under
`/home/tony/ncm-gpu`, packet copied back here.

### Supervised block-identity tokenizer (2026-11-27) — both gates FAIL

`packet-supervised-tokenizer/`: pre-registered VQVAE + auxiliary soft-assignment
CE from level-0 codes to the 24 pack roles (400 updates, batch 64). Both gates
fail again: pad-excluded recon 0.20013, mean unique codes 1.000, 0/12
multi-code levels. Notably `role_ce` stayed constant at 4.8654 = ln(128) — a
uniform code distribution — so the auxiliary supervision never trained. A
failed formulation, not proof supervised codes are impossible; no retune after
the gate. No paid spend/GPU.

### Hardened composition lane (2026-11-27) — all gates PASS

`packet-composition/`: 36 real packs × 3 reps, strict glue contract (7 keys,
non-empty produces, ≤2 retries), all provider outputs recorded for provider-
free replay. Pre-registered floors: advantage +0.10, coverage 0.90, contract
0.90, zero guard. Result: lane 0.6389 vs glue 0.2222 in every rep, median
advantage **+0.4167**, coverage 0.9907, contract 1.000, guard 0, replay 108
rows / 0 mismatches → all gates PASS, verdict `watch`. A first scoring pass
had a bug (glue tokens passed as dict → glue 0.0); recomputed from recorded
live.json with no new calls, gates unchanged. Not NCM; no adoption/spend.

#### Pack assembly integration

`assemble_one.py` assembles one pack skeleton from a live JevOS choice;
`composition_lane.py` now emits 108 deterministic non-executing pack.yml files
under `packet-composition/packs/`. Schema gate: 69 valid / 39 invalid (empty
artifacts), acceptance 0.6389 = lane pass rate; invalid skeletons are filtered.
Need values are placeholders; no pack code runs. No spend.

### Supervised tokenizer v2 / cosine fix (2026-11-27) — early-stopped

`packet-supervised-tokenizer-v2/`: diagnosed the flat CE as exploded codebook
norms (std 1784) pinning raw-distance softmax; retried with L2-normalized
cosine assignments (tau 0.1) and pre-registered CE gates. CE moved only
4.850 → 4.742 by step 100, above the 4.5 early-stop floor, so training
stopped. Pad-excluded recon 0.312, mean unique 1.167, 0/12 multi-code levels —
all gates fail, verdict stop. No paid spend/GPU.
