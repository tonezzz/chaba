# Dispatch outcome — nestcode-pseudocode-rust-eval (OPS-3522)

Date: 2026-12-29 · Executor: devin @ idc03 · Worktree:
`dispatch/20261229-165802-hypothesis-from-gemini-researc`

## What changed

- `evals/nestcode/run_eval.py` — extended the OPS-3566 harness for the
  P0 ablation: arms `direct|pc|pct` (direct spec→code baseline,
  pseudocode-only, pseudocode+tests), `--fix-iters N` compile-fix loop
  (stage-2 gets the cargo/pytest tail and re-emits; counts
  `first_pass_ok`/`fix_iters`/`final_ok`/`stage2_calls`), per-stage token
  + latency capture (`s1_*`/`s2_*`, `tokens_in/out`), per-backend model
  routing (`--stage1-backend`/`--stage2-backend`), and `--rust-host`
  remote cargo verify (rsync crate → ssh `cargo test` with shared
  CARGO_TARGET_DIR; needed because idc03/mn01 have no Rust toolchain —
  tony-dell cargo 1.99.1 with warm registry is the verify host).
- `evals/nestcode/make_rust_tasks.py` + `evals/nestcode/rust-tasks.jsonl`
  — NEW committed Rust corpus: 11 function-level spec→code tasks mined
  from the real `rust/board-scan` ports (the v1 dispatch corpus has zero
  `.rs` records — ports landed as direct commits, not dispatch merges).
  Tiers per spec: 4 golden / 3 hard / 4 adversarial (borrow-checker
  traps). `gold` field = source file:symbol provenance.
- `evals/nestcode/summarize.py` — per-arm metric rollup.
- `evals/nestcode/reports/2026-12-29-p0-rust-ablation.md` — pilot report.
- `evals/nestcode/README.md` — documented arms, rust suite, remote
  verify, known caveats.
- `docs/ssot/infrastructure/ssot.nest-bench.yml` — nestcode domain:
  corpus/scorer/status updated; verdict recorded (`pilot-done`,
  P0 gate FAILED → deferred infra stays deferred).

## Result — P0 hypothesis gate: FAILED (no benefit shown)

Pilot: 11 rust tasks × arms, stage-2 `gemini-3.5-flash-lite-free`
(LiteLLM) held constant, fix-iters=3, remote `cargo test` verify.

| stage-1 | arm | 1st-pass | final | fix_mean | lat_mean |
|---------|-----|----------|-------|----------|----------|
| — (direct) | direct | 7/11 (64%) | 8/11 (73%) | 0.64 | 11s |
| llama3.2:3b @omen | pc | 7/11 (64%) | 8/11 (73%) | 0.64 | 140s |
| llama3.2:3b @omen | pct | 7/11 (64%) | 8/11 (73%) | 0.73 | 159s |
| gemini-3.5-flash-lite-free | pc | 6/11 (55%) | 9/11 (82%) | 0.82 | 18s |
| gemini-3.5-flash-lite-free | pct | 6/11 (55%) | 9/11 (82%) | 0.82 | 20s |
| hermes3:8b @omen | pc | 5/11 (45%) | 8/11 (73%) | 1.18 | 191s |

Stage-1 JSON parse rates: llama3.2:3b ~8% (pc 2/11, pct 0/11),
hermes3:8b 64% (7/11), gemini-3.5-flash-lite-free 100% (22/22).
Run C pct arm cut short for shared-lane courtesy (omen GPU also serves
prod qwen3:14b) — rerun covered by OPS-3636.

Findings:

1. **Stage-1 JSON reliability gates everything.** llama3.2:3b emitted
   parseable `{pseudocode[,tests]}` JSON on only ~2/11 records; when it
   fails the arm silently degrades to direct+empty-pseudocode at ~10×
   latency. Small-model stage-1 must clear a format bar before the
   hypothesis is testable.
2. **No stage-1 configuration beats direct — weak ones are worse.**
   Strong stage-1: pc/pct first-pass 55% vs direct 64%, fix_mean 0.82 vs
   0.64. hermes3:8b stage-1: first-pass 45%, fix_mean 1.18 — worst arm
   in the pilot. Nowhere near the ≥15–20% improvement the P0 gate
   required → per the tightened scope, bitnet.cpp unit + Qwen3-Coder-8B
   pull stay deferred.
3. **Hint, not proof**: pct went 4/4 final on the adversarial
   borrow-checker tier vs direct 3/4 — generated-tests may matter exactly
   where ownership errors dominate; n=4 can't carry it.
4. **Lane reality**: kk-mac `ollama-qwen38b-kkmac` is DOWN (heartbeat
   stale ~18h → LiteLLM admission denied, working as designed); idc02
   `ollama-qwen7b` server-busy; idc02 ollama exposes embed models only.
   The P0-named lanes were largely unavailable — hermes3:8b@omen was
   the only live ≤8B candidate.
5. Task caveat: `rust-h-file-id-ref` fails compile on ALL arms — the
   models' own test code breaks on YAML-in-Rust-string escapes; it
   measures test-authoring fragility (stress case, keep or soften).

## How to verify

```bash
python3 evals/nestcode/run_eval.py --lang rust --arms direct,pc,pct \
    --corpus evals/nestcode/rust-tasks.jsonl --limit 11 \
    --backend litellm --stage1-model gemini-3.5-flash-lite-free \
    --stage2-model gemini-3.5-flash-lite-free \
    --rust-host tony-dell --fix-iters 3
python3 evals/nestcode/summarize.py evals/nestcode/results-rust-*.jsonl
```

Results JSONLs are gitignored (regenerable); the committed report
`evals/nestcode/reports/2026-12-29-p0-rust-ablation.md` carries the
numbers. Remote verify crate: `tony-dell:~/nestcode-eval/`.

## spec_coverage

- item: "Measure whether intermediate artifact reduces stage-2 compile-fix cycles vs direct generation"
  status: done
  note: "P0 pilot run — direct vs pc vs pct, fix-iters metric; verdict: no reduction (report + ssot.nest-bench.yml)"
- item: "Corpus: kanban spec→code pairs + Rust-flavored subset, golden/hard/adversarial split"
  status: partial
  note: "v1 pairs corpus + coding subset pre-existed (OPS-3547/BEN-3570); Rust subset delivered as rust-tasks.jsonl function-level tasks from board-scan ports (dispatch corpus has zero .rs); golden/hard/adversarial tiers applied"
- item: "Stage-1 candidates: Qwen3-Coder 8B, BitNet b1.58 2B, NCM block-denoiser"
  status: not-done
  note: "none deployable on live lanes — kk-mac qwen3:8b heartbeat-stale, idc02 qwen2.5:7b busy, bitnet.cpp/Qwen3-Coder pulls deferred per tightened P0; substituted llama3.2:3b + hermes3:8b @omen + gemini-flash-lite-free"
- item: "Stage-2: same candidates + frontier baseline"
  status: partial
  note: "stage-2 held constant = gemini-3.5-flash-lite-free (free tier); paid_frontier sparingly allowed but skipped — free tier sufficed for the gate question"
- item: "Baseline: direct spec→code with current dispatch executor"
  status: done
  note: "direct arm = stage-2 model spec→code+tests, same verifier+fix loop"
- item: "Metrics: first-pass compile rate, compile-fix iterations, test pass rate, wall-time + token cost"
  status: done
  note: "first_pass_ok/final_ok/fix_iters/stage2_calls/tokens/latency per row; 'test pass rate of generated unit tests' = final_ok (model writes own tests — self-consistency caveat documented)"
- item: "Register 'nestcode' domain in ssot.nest-bench.yml (golden/hard/adversarial suites)"
  status: done
  note: "domain registered 2026-12-28; updated with rust suite + pilot verdict"
- item: "Reuse nest-train-loop.py stage pattern; gate output = board request only"
  status: done
  note: "packet/report pattern followed (evals/nestcode/reports/); gate FAILED so no promotion board-request was owed"
- item: "New model serving via ansible playbooks"
  status: not-done
  note: "no new serving needed — reused live lanes + tony-dell cargo; bitnet.cpp/ollama pulls explicitly deferred by P0 gate outcome"
- item: "Eval jobs as ssot.jobs.yml entries for timers + job-emit health"
  status: not-done
  note: "pilot was a manual bounded run; recurring eval timer is follow-up card scope"

## Follow-ups filed

- `nestcode-p0-followup-reps-ref-tests` (OPS-3636) — reps=3, weaker
  stage-2 arm, hidden reference-test suite for rust-tasks, hermes3:8b
  pct arm + full run-C pct rerun (pc arm done: 45%/73%/1.18, folded
  into report in commit 8f50bb1). Results JSONLs are worktree-local/
  gitignored — rerun ~30min if lost.

## lessons

- idc03/mn01 have NO cargo/rustc — Rust eval verify must remote-exec
  (tony-dell ~/.cargo/bin/cargo works; rsync crate + shared
  CARGO_TARGET_DIR keeps dep builds to once per host).
- llama3.2:3b cannot reliably emit the stage-1 JSON contract (~2/11
  parse rate) — small-model stage-1 needs a format-adherence check
  before any pipeline eval; silent degradation to direct+empty-artifact
  otherwise.
- LiteLLM free aliases occasionally 401/503 mid-run — run_eval retries
  429/5xx but not 401; rare row loss, rerun the record.
- Model-written #[cfg(test)] modules are the fragile part of rust eval
  (YAML-in-string escapes broke file-id-ref on every arm) — consider a
  hidden reference-test suite before trusting final_ok.
- kk-mac ollama lane can be heartbeat-stale for a day+ while LiteLLM
  correctly admission-denies — check `ollama-qwen38b-kkmac` error body
  before assuming model absence.
