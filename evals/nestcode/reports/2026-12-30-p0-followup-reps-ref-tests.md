# NestCode P0 follow-up — reps=3, stage-1 screen, weak stage-2, held-out tests

Date: 2026-12-30 · Card: `nestcode-p0-followup-reps-ref-tests` ·
Dispatch: `20261230-021630-follow-up-to-nestcode-pseudoco` (mn01)
Follow-up to: `2026-12-29-p0-rust-ablation.md` (OPS-3522 P0 pilot)

## Question

The n=11 single-rep pilot could not separate signal from luck (pct
adversarial went 4/4 vs direct 3/4). This follow-up: (1) reps=3 on the
same 11 rust tasks to tighten the noise, (2) stage-1 format-adherence
screen across small models, (3) a weaker stage-2 arm (artifact may
matter MORE when stage-2 is weaker), (4) a hidden reference-test suite
so `final_ok` stops being self-consistency, (5) infra revisit iff an
arm beats direct by the P0 gate.

## Setup deltas vs pilot

- `run_eval.py --reps N` (new): repeats each (record, arm) N times;
  rows carry `rep`, dedup key includes it. Fixed a latent dedup bug —
  direct-arm rows store `stage1_model: null`, so resumed runs never
  matched them (produced 15 duplicate direct rows once; deduped).
- Stage-1 screen: `stage1_screen.py` (new) — stage-1 templates only,
  no stage-2; records `stage1_parse_ok` + latency per
  (model, template, task). Ollama AND litellm backends.
- Held-out suite: `heldout_rust.py` (new) + `heldout-rust/` —
  per-task `#[cfg(test)] mod heldout_ref` synthesized by
  gemini-3.5-flash-lite-free, **validated against hand-written gold
  lib.rs** (`*.gold.rs`, adapted from rust/board-scan ports to the
  spec'd signatures), then scored by stripping the model's own
  `#[cfg(test)]` module and appending the held-out one before
  `cargo test` on tony-dell.
- Weak stage-2 candidates probed: `or-free-gemma31b` (litellm,
  ~seconds/call when the free tier is uncongested), `llama3.2:3b`
  (omen ollama). `qwen3:14b @ omen` is the spec's first choice but
  omen was at load/core ~20 (tailnet relay-only, then recovering);
  nemotron-nano took 505s/call; cf-*/ollama-* litellm legs 400/503.

## Results

### 1. Reps=3, stage-1 = stage-2 = gemini-3.5-flash-lite-free
(`results-rust-p1-gemini-reps3.jsonl`, n=33/arm, fix-iters=3)

| arm | 1st-pass | final | fix_mean | fix_total | lat_mean | tokens (in+out) |
|-----|----------|-------|----------|-----------|----------|------------------|
| direct | 16/33 (48%) | 25/33 (76%) | 1.06 | 35 | 14s | 104k+95k |
| pc     | 21/33 (64%) | 27/33 (82%) | 0.73 | 24 | 18s | 105k+84k |
| pct    | 17/33 (52%) | 25/33 (76%) | 1.03 | 34 | 17s | 130k+104k |

Per-tier (1st-pass / final / fix_mean):

| tier | direct | pc | pct |
|------|--------|----|-----|
| golden (n=12) | 8/12, 11/12, 0.50 | **12/12, 12/12, 0.00** | 11/12, 11/12, 0.25 |
| hard (n=9) | 4/9, 5/9, 1.56 | 1/9, 6/9, 1.56 | 3/9, 6/9, 1.33 |
| adversarial (n=12) | 4/12, 9/12, 1.25 | **8/12, 9/12, 0.83** | 3/12, 8/12, 1.58 |

**The n=11 pct-adversarial 4/4 hint did NOT replicate** — pct
adversarial is now 8/12 final vs direct 9/12; it was luck. What DID
replicate and grow: **pc (pseudocode-only) beats direct on every
aggregate** — +16pp first-pass, +6pp final, −31% fix-iters, and FEWER
total tokens (stage-1 overhead is repaid by fewer stage-2 fix calls).
Wall-time +4s/cell avg. pct (pseudocode+tests) is neutral-to-worse
than pc everywhere — the generated-tests artifact is net-negative vs
pseudocode alone at this stage-2 strength.

### 2. Held-out reference tests (`results-rust-p1-gemini-reps3-heldout.jsonl`)

Self-consistency (`cargo test` on model-written tests) vs hidden
reference suite (model tests stripped, `heldout_ref` appended):

| arm | self final | heldout | delta |
|-----|-----------|---------|-------|
| direct | 25/33 (76%) | 22/33 (67%) | −9pp |
| pc | 27/33 (82%) | 23/33 (70%) | −12pp |
| pct | 25/33 (76%) | 22/33 (67%) | −9pp |

pc still leads on hidden tests (70% vs 67%). The suite earns its
keep: 12 rows self-passed but held-out-failed, concentrated on
`rust-h-open-req-issues` (2/9 heldout vs 8/9 self — models emit
`opt_labels` that accepts number/bool items the spec says to skip;
self-tests never probe that) and `rust-h-queue-block-reason`
(coercion edge). Two tasks are uniformly broken on ALL arms —
`rust-h-file-id-ref` and `rust-a-id-ref-slices` (0/9 heldout AND
self): models write the IDREF regex as `r#"..."#` but the pattern
contains `"#`, terminating the raw string early — a genuine,
repeatable spec→impl failure the held-out suite confirms is NOT a
test-authoring artifact. `rust-g-scalar-string` runs the other way
(heldout 9/9 vs self 7/9 — model self-tests were over-strict).

### 3. Stage-1 format-adherence screen

`or-free-gemma31b` via litellm (`results-stage1-screen-litellm.jsonl`, complete, n=22):

| template | parse_ok |
|----------|----------|
| pc | 10/11 (91%) |
| pct | 9/11 (82%) |
| **total** | **19/22 (86%)** |

Failures: `rust-h-file-id-ref` (both templates — the regex-escape
task again) and `rust-g-scalar-string` pct once. Per-tier pct:
golden 3/4, hard 2/3, adversarial 4/4.

omen ollama screen (`results-stage1-screen-omen.jsonl`, updated
2026-12-31 under card `nestcode-p0-followup-tails`, 63/110 rows, 0
transport errors):

| model | pc | pct | total | lat_mean (pc / pct) | gate (>=80%) |
|---|---|---|---|---|---|
| `qwen3:14b` | 9/11 (82%) | 9/11 (82%) | **18/22 (82%)** | 570s / 374s | **PASS** |
| `hermes3:8b` | 8/11 (73%) | 1/1 (100%, 10 pending) | 9/12 (75% partial) | 201s / 210s | pending |
| `qwen3:0.6b` | 3/11 (27%) | 6/11 (55%) | **9/22 (41%)** | 37s / 21s | **FAIL** |
| `hermes3:3b` | 0/7 (0%, 4 pending) | 0/0 (11 pending) | 0/7 (0% partial) | 86s / - | failing |
| `phi3` | 0/0 | 0/0 | 0/22 (not reached) | - | pending |

vs pilot / sibling screens: llama3.2:3b ~8%, qwen3:0.6b 41%,
qwen2.5-coder:7b 59%, hermes3:8b 73% (pc), qwen3:14b 82%,
or-free-gemma31b 86%, gemini-3.5-flash-lite-free 100%. **Local open
models CAN clear the 80% JSON gate** (`qwen3:14b` 18/22 = 82%), while
sub-4B models (`llama3.2:3b`, `qwen3:0.6b`, `hermes3:3b` 0/7 so far)
fail format adherence decisively. Remaining omen rows (47/110:
`hermes3:8b` pct 10, `hermes3:3b` 15, `phi3` 22) hit the 30m dispatch
cap while `tony-omen` load averaged 12.1–18.3 (> ~10 spec gate, shared
with `bge-m3` / `lesson_qc`).

### 4. Weaker stage-2 arms

- `or-free-gemma31b` stage-2 (`results-rust-p2-gemma31b{,-heldout}.jsonl`,
  **COMPLETE 44/44**, direct vs pct × reps=2, stage-1
  `gemini-3.5-flash-lite-free`):

| arm | n | 1st-pass | self final | **held-out** | fix_mean | fix_total | lat_mean | tokens (in+out) |
|---|---|---|---|---|---|---|---|---|
| direct | 22 | 9/22 (41%) | 15/22 (68%) | **15/22 (68%)** | 1.27 | 28 | 82s | 76.7k+72.5k |
| pct | 22 | 10/22 (45%) | 17/22 (77%) | **14/22 (64%)** | 1.14 | 25 | 82s | 89.8k+67.5k |

  Per-tier (1st-pass / self final / held-out / fix_mean):
  - `direct`: golden 3/8 / 6/8 / **8/8** / 1.12; hard 4/6 / 4/6 / 1/6 / 1.00; adversarial 2/8 / 5/8 / **6/8** / 1.62
  - `pct`: golden 4/8 / 7/8 / 7/8 / 0.88; hard 2/6 / 4/6 / **2/6** / 1.50; adversarial 4/8 / 6/8 / 5/8 / 1.12

  **Finding**: Just like in P1, `pct` (pseudocode+tests) raises
  self-consistency (+9pp self-final, −11% fix_total) **but loses on
  hidden reference tests (64% vs 68% held-out)** — 4 self-passed rows
  failed held-out vs 1 self-failed passing (direct: 3 vs 3). `pc` was
  not in the P2 spec and cannot be added retroactively because
  `or-free-gemma31b` was retired from LiteLLM by 2026-12-31 (`HTTP 400`,
  absent from `/v1/models`). Thus whether **`pc` specifically** holds its
  edge on a weaker stage-2 remains directly untested on `gemma31b`.
- `llama3.2:3b @ omen` stage-2 (`results-rust-p3-llama32.jsonl`):
  **NOT RUN** — blocked by `tony-omen` load 12.1–18.3 (> ~10 gate) and
  30m dispatch cap spent on stage-1 screen (`stage1_screen.py` must
  not contend with `run_eval.py` on the single omen GPU).

## Verdict vs P0 gate — REVISED

The pilot's "P0 does not beat direct" was a **small-n artifact**.
At n=33/arm the pseudocode-only arm (`pc`) beats direct by the gate's
own margin: −31% fix-iters (≥15-20% required), +16pp first-pass,
≤ tokens, +4s wall. The tests-carrying arm (`pct`) does NOT beat pc —
the intermediate artifact that helps is the ALGORITHM, not the
tests. Per spec item 5 this triggers the deferred-infra revisit as a
separate card (filed: see card comms).

Caveats before infra spend: (a) stage-1=stage-2=same model — the pc
gain may partly be self-decomposition; (b) wall-time +28% per cell;
(c) weak-stage-2 verdict is **inconclusive for `pc`** — `or-free-gemma31b`
`pct` (44/44 complete + held-out) failed to beat `direct` on held-out
(64% vs 68% despite 77% vs 68% self-pass), `or-free-gemma31b` is now
retired from LiteLLM (HTTP 400), and `llama3.2:3b @ omen` remains
unrun (`tony-omen` load >10); testing `pc` directly on a live weak
stage-2 (`cf-gemma4-26b` or `llama3.2:3b` @ omen when idle) is needed
before claiming weak-stage-2 lift; (d) n=33 still modest for tier-level
claims (adversarial n=12).

## Artifacts

- `evals/nestcode/run_eval.py` — `--reps`, dedup fix
- `evals/nestcode/stage1_screen.py` — stage-1 parse-rate screener
- `evals/nestcode/heldout_rust.py` + `evals/nestcode/heldout-rust/`
  — gold-validated held-out Rust test suite + scorer
- `evals/nestcode/results-rust-p1-gemini-reps3{,-heldout}.jsonl` (99 rows)
- `evals/nestcode/results-rust-p2-gemma31b{,-heldout}.jsonl` (44 rows, complete)
- `evals/nestcode/results-stage1-screen-litellm.jsonl` (22 rows, complete)
- `evals/nestcode/results-stage1-screen-omen.jsonl` (63/110 rows; qwen3:14b & qwen3:0.6b complete, hermes3:8b/3b partial, phi3 pending)
- `evals/nestcode/results-rust-p3-llama32.jsonl` (pending)
- Remote crates & backed-up JSONLs on tony-dell: `~/nestcode-eval{,-gemma,-llama,-ho,-gold}`, `~/nestcode-eval-results/`

## Follow-ups

- Finish remaining 47/110 omen stage-1 screen rows (`hermes3:8b` pct 10,
  `hermes3:3b` 15, `phi3` 22) when `tony-omen` load < ~10.
- Run weak stage-2 `direct,pc,pct` (include `pc`, not just `pct`) on a
  live weak model (`llama3.2:3b` @ omen when idle, and/or `cf-gemma4-26b`
  via LiteLLM since `or-free-gemma31b` is retired), then `heldout_rust.py
  score`.
- If `pc`'s edge holds under a WEAK stage-2, the infra revisit
  (bitnet.cpp unit, Qwen3-Coder-8B) is better motivated than the
  pilot suggested — note `pc` needs a JSON-emitting stage-1 (`qwen3:14b`
  cleared 82%, while sub-4B models failed).
