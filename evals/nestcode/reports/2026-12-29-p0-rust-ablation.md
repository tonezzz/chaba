# NestCode P0 pilot — two-stage pseudocode+tests → Rust (OPS-3522)

Date: 2026-12-29 · Card: `nestcode-pseudocode-rust-eval` · Dispatch:
`20261229-165802-hypothesis-from-gemini-researc` (idc03)

## Question

Does a stage-1 small model emitting pseudocode + unit tests reduce
stage-2 compile-fix cycles vs direct spec→code? (Gemini-research
hypothesis, tightened P0 scope 2026-12-29: zero-infra lanes only,
stage-2 held constant, gate = ≥15–20% fewer fix cycles or higher
first-pass green at ≤ cost/wall-time.)

## Setup

- **Corpus**: `evals/nestcode/rust-tasks.jsonl` — 11 function-level
  spec→code tasks mined from the real `rust/board-scan` ports
  (v1 dispatch corpus has zero `.rs` records — the ports landed as
  direct commits). Tiers: 4 golden / 3 hard / 4 adversarial
  (borrow-checker traps: owned-vs-borrowed returns, recursive `&mut`
  walks, zero-copy lifetimes). Generator: `make_rust_tasks.py`.
- **Harness**: `run_eval.py` extended — arms `direct|pc|pct`,
  `--fix-iters 3` compile-fix loop (stage-2 gets compiler/test tail,
  re-emits full artifact), token + latency capture per row.
  `summarize.py` rolls up per-arm metrics.
- **Verify**: `cargo test` on tony-dell via `--rust-host` (idc03/mn01
  have no toolchain; dell cargo 1.99.1, warm registry, shared
  CARGO_TARGET_DIR). Deps: serde/serde_yaml/serde_json/regex/chrono.
- **Models**:
  - stage-2 (held constant): `gemini-3.5-flash-lite-free` (LiteLLM)
  - stage-1 run A: `llama3.2:3b` (ollama, tony-omen) — "small model"
  - stage-1 run B: `gemini-3.5-flash-lite-free` (LiteLLM) — "strong
    stage-1" ceiling
- **Lane reality**: kk-mac `ollama-qwen38b-kkmac` DOWN (heartbeat stale
  ~18h, admission denied); idc02 `ollama-qwen7b` server-busy; bitnet.cpp
  and Qwen3-Coder-8B deferred per P0. idc02 ollama exposes only embed
  models.

## Results (n=11 per arm, 1 rep, fix-iters=3)

### Run A — stage-1 = llama3.2:3b @ omen

| arm | n | 1st-pass | final | fix_mean | lat_mean | notes |
|-----|---|----------|-------|----------|----------|-------|
| direct | 11 | 7/11 (64%) | 8/11 (73%) | 0.64 | 11s | one row lost to litellm 401 |
| pc | 11 | 7/11 (64%) | 8/11 (73%) | 0.64 | 140s | stage-1 JSON parse failed 9/11 |
| pct | 11 | 7/11 (64%) | 8/11 (73%) | 0.73 | 159s | stage-1 JSON parse failed ~9/11 |

### Run B — stage-1 = gemini-3.5-flash-lite-free (strong stage-1)

| arm | n | 1st-pass | final | fix_mean | lat_mean | tok (in+out) |
|-----|---|----------|-------|----------|----------|--------------|
| pc | 11 | 6/11 (55%) | 9/11 (82%) | 0.82 | 18s | 39k+32k |
| pct | 11 | 6/11 (55%) | 9/11 (82%) | 0.82 | 20s | 39k+31k |

### Run C — stage-1 = hermes3:8b @ omen (best available small
JSON-capable candidate; kk-mac qwen3:8b down, idc02 qwen2.5:7b busy)

pc arm completed 11/11; pct arm cut short (shared omen GPU lane —
prod qwen3:14b competes; rerun in OPS-3636).

| arm | n | 1st-pass | final | fix_mean | lat_mean |
|-----|---|----------|-------|----------|----------|
| pc (hermes3:8b) | 11 | 5/11 (45%) | 8/11 (73%) | 1.18 | 191s |

### Stage-1 format-adherence (the real gate)

| stage-1 model | JSON parse rate | notes |
|---------------|-----------------|-------|
| llama3.2:3b @omen | pc 2/11, pct 0/11 (~8%) | degrades to direct+empty-artifact |
| hermes3:8b @omen | 7/11 (64%) | parses, but pseudocode quality poor — worst fix_mean of all arms |
| gemini-3.5-flash-lite-free | 22/22 (100%) | only stage-1 that reliably emits the contract |

vs direct (run A): 1st 64%, final 73% (80% excl. the 401-error row),
fix_mean 0.64, 11s.

## Findings

1. **Stage-1 JSON reliability is the gate, not the artifact.**
   llama3.2:3b emitted parseable `{pseudocode[,tests]}` JSON on only
   ~2/11 records; gemini-flash-lite-free on 22/22. When stage-1 fails,
   the pipeline degrades to direct-with-empty-pseudocode plus a wasted
   stage-1 call and ~10× latency. Any small-model stage-1 must clear a
   format-adherence bar before the hypothesis is even testable.

2. **With a working stage-1, the intermediate artifact does NOT reduce
   compile-fix cycles — and a weak stage-1 makes it WORSE.** Strong
   stage-1: pc/pct first-pass 55% vs direct 64%, fix_mean 0.82 vs 0.64.
   hermes3:8b stage-1: first-pass 45%, fix_mean 1.18 — the worst arm in
   the pilot. Nowhere near the ≥15–20% improvement the P0 gate requires;
   direction is negative at every stage-1 quality tested.

3. **Per-tier hint**: pct went 4/4 final on adversarial (borrow-checker
   traps) vs direct 3/4 — the generated-tests artifact may help exactly
   where ownership/lifetime errors dominate, but n=4 cannot carry a
   claim. Golden tier: all arms ~saturated.

4. **Task-authoring caveat**: `rust-h-file-id-ref` failed compile on
   ALL arms (model-written tests embed YAML-in-Rust-string escapes that
   break rustc — 20 errors in the test module). It measures test-authoring
   fragility more than spec→impl skill; keep as stress case or soften.

## Verdict vs P0 gate

**P0 does not beat direct baseline** → per the tightened scope, the
deferred infra (bitnet.cpp unit on mn01/idc03, Qwen3-Coder-8B pull,
kk-mac lane repair) stays deferred. The hypothesis is not refuted — it
is untested at the intended operating point (a *code-tuned* small
stage-1 like Qwen3-Coder-8B or BitNet might emit both better JSON and
better pseudocode) — but there is currently no evidence to spend on it.

## Artifacts

- `evals/nestcode/rust-tasks.jsonl` + `make_rust_tasks.py` (committed)
- `evals/nestcode/run_eval.py` — arms/fix-loop/tokens/remote-verify
- `evals/nestcode/summarize.py` — per-arm rollup
- `evals/nestcode/results-rust-p0-{a,b,c}.jsonl` (gitignored,
  regenerable; run C = pc arm only, pct cut for lane courtesy)
- Remote crate: `tony-dell:~/nestcode-eval/{crate,target}`

## Follow-ups

- Stage-1 screen on JSON-capable small models (hermes3:8b, qwen3:14b
  on omen; qwen3-coder if ever pulled) — does ANY ≤8B model emit the
  artifact reliably enough to matter?
- Hidden reference-test suite for rust-tasks (model currently writes
  its own tests — final_ok is self-consistency).
- Reps=3 + second stage-2 (weaker model) before any infra spend.
