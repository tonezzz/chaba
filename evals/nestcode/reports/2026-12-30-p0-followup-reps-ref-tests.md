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

`or-free-gemma31b` via litellm (complete, n=22):

| template | parse_ok |
|----------|----------|
| pc | 10/11 (91%) |
| pct | 9/11 (82%) |
| **total** | **19/22 (86%)** |

Failures: `rust-h-file-id-ref` (both templates — the regex-escape
task again) and `rust-g-scalar-string` pct once. Per-tier pct:
golden 3/4, hard 2/3, adversarial 4/4.

vs pilot: llama3.2:3b ~8%, hermes3:8b 64% (pc only),
gemini-3.5-flash-lite-free 100%. **A small open model CAN clear the
format gate** — gemma31b's 86% is far above the ~8-64% band that
made run A degenerate. The gate is model-quality-dependent, not
structurally impossible for ≤8B-class models.

omen ollama screen (qwen3:14b prioritized, then hermes3:8b,
hermes3:3b, phi3, qwen3:0.6b): PARTIAL — omen was at load ~85 when
the session started (tailnet relay-only, TCP timeouts; recovered to
~27 by 03:15). hermes3:8b pc: 3/3 parse=True at ~380-490s/call under
load. qwen3:14b warmup still in flight at report time — see
results-stage1-screen-omen.jsonl (gitignored, regenerable).

### 4. Weaker stage-2 arms

- `or-free-gemma31b` stage-2 (direct,pct × reps=2, stage-1 gemini):
  `results-rust-p2-gemma31b.jsonl` — PENDING at report time
  (litellm free-tier congestion; ~14/22 rows).
- `llama3.2:3b @ omen` stage-2 (direct,pct × reps=2):
  `results-rust-p3-llama32.jsonl` — PENDING (omen queue; warmup
  completed, rows pending at report time).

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
(c) weak-stage-2 arms pending — if pc's edge shrinks or grows there,
it changes the infra calculus; (d) n=33 still modest for tier-level
claims (adversarial n=12).

## Artifacts

- `evals/nestcode/run_eval.py` — `--reps`, dedup fix
- `evals/nestcode/stage1_screen.py` — stage-1 parse-rate screener
- `evals/nestcode/heldout_rust.py` + `evals/nestcode/heldout-rust/`
  — gold-validated held-out Rust test suite + scorer
- `evals/nestcode/results-rust-p1-gemini-reps3{,-heldout}.jsonl`
- `evals/nestcode/results-stage1-screen-{omen,litellm}.jsonl`
- `evals/nestcode/results-rust-p{2,3}-*.jsonl` (pending tails)
- Remote crates on tony-dell: `~/nestcode-eval{,-gemma,-llama,-ho,-gold}`

## Follow-ups

- Finish omen stage-1 screen (qwen3:14b, hermes3:8b/3b, phi3,
  qwen3:0.6b) when the lane recovers.
- Finish weak stage-2 arms (gemma31b pct tail, llama3.2:3b) — dedup
  keys make resume trivial: rerun same command, it appends missing
  (task,arm,rep) rows.
- If pc's edge holds under a WEAK stage-2, the infra revisit
  (bitnet.cpp unit, Qwen3-Coder-8B) is better motivated than the
  pilot suggested — but note pc needs a stage-1 that emits JSON, so
  the infra target is a code-tuned SMALL stage-1, not stage-2.
