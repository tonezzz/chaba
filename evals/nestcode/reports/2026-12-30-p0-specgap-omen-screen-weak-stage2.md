# NestCode spec-gap supplement — omen stage-1 screen + weak stage-2

Date: 2026-12-30 · Card: `nestcode-p0-followup-reps-ref-tests-spec-gap`
Dispatch: `20261230-123447-remainder-of-nestcode-p0-follo` (con01)
Spec-gap remainder of: `2026-12-30-p0-followup-reps-ref-tests.md`
(parent dispatch `20261230-021630`, card `nestcode-p0-followup-reps-ref-tests`).

This file covers ONLY the two items the parent dispatch declared
partial/not-done. Everything else (reps=3 gemini sweep, held-out
suite, gemma31b weak stage-2, infra-revisit cards) is in the parent
report and the `nestcode-p0-followup-tails` card (OPS-3692).

## 1. Stage-1 screen — omen ollama

`stage1_screen.py --ollama http://tony-omen.taila0626a.ts.net:11434
--models qwen3:14b,hermes3:8b --templates pc,pct` over the 11-task
rust corpus → `results-stage1-screen-omen.jsonl` (gitignored;
mirrored to `tony-dell:~/nestcode-eval-results/`).

**qwen3:14b — COMPLETE 22/22 cells** (dispatch window 12:39-16:44
+07, omen load1 ~13-25/12 cores, shared with other tenants):

| template | stage1_parse_ok | latency mean (min-max) |
|----------|-----------------|------------------------|
| pc  | **9/11 (82%)** | 570s (169-1469s) |
| pct | **9/11 (82%)** | 374s (166-702s)  |

Genuine parse failures (unparseable/truncated JSON, NOT infra):
`rust-g-parse-ts` (pc), `rust-h-file-id-ref` (pc+pct),
`rust-a-id-ref-slices` (pct). The two IDREF-regex tasks fail the
format gate on BOTH templates — same tasks that are uniformly
broken at impl level (see parent report §2), now shown to ALSO
break stage-1 JSON adherence for qwen3:14b.

vs litellm-side screen: or-free-gemma31b 19/22 (86%),
gemini-3.5-flash-lite-free 100%, llama3.2:3b ~8%, hermes3:8b 64%
(pc-only, pilot). **qwen3:14b at 82% is in the gemma31b band — a
14B open model clears the JSON gate about as well as a 31B one.**

**hermes3:8b — PARTIAL, infra-blocked.** Only the 3 pre-existing
pc rows (parent dispatch, all parse_ok, ~430s/cell) are real
data. All 19 remaining cells (pc×8 + pct×11) were attempted
~16:00-16:44 but omen ollama's pending queue was saturated by
other tenants (embed-flood 503s + a stuck qwen3:14b generation at
~1.1 t/s); every cell exhausted its 4 retries in ~201s and was
recorded parse_ok=False — **infra failures, not parse failures**.
Those 19 rows were dropped from the results file (error-field
audit) and an opportunistic resume runner
(`~/nestcode-omen-resume.sh` on con01, probes every 5min, up to
6h/leg, cleans infra rows between passes, mirrors to tony-dell)
is armed to finish them when the lane frees. hermes3:8b pc-only
prior: 64% (pilot, n=11) — the pct-template rate is the open
question.

## 2. Weaker stage-2 arm

Spec item: "qwen3:14b @ omen (or another sub-frontier model) direct
vs pct". qwen3:14b @ omen stage-2 was infeasible in the parent window
(omen load/core ~20, ~7min/stage-1 cell); this run uses
**llama3.2:3b @ omen** — explicitly allowed by the spec's
"(or another sub-frontier model)" clause, ~3x faster per generation,
and it is ALSO tails-card item 3 (`results-rust-p3-llama32.jsonl`,
same dedup keys — rows are interchangeable with OPS-3692's arm).

Command (run_eval.py):

```
python3 evals/nestcode/run_eval.py --lang rust --arms direct,pct \
  --corpus evals/nestcode/rust-tasks.jsonl --limit 11 \
  --stage1-backend litellm --stage1-model gemini-3.5-flash-lite-free \
  --stage2-backend ollama --stage2-model llama3.2:3b \
  --ollama http://tony-omen.taila0626a.ts.net:11434 \
  --rust-host tony-dell --rust-dir "~/nestcode-eval-p4llama/crate" \
  --rust-target "~/nestcode-eval-p4llama/target" \
  --fix-iters 3 --reps 2 --store-raw \
  --out evals/nestcode/results-rust-p3-llama32.jsonl
```

(TBD — filled as rows land.)

**Status at dispatch close: 0/44 rows — host-blocked.** tony-omen
ollama's pending queue stayed saturated by other tenants for the
entire post-screen window (direct probes for hermes3:8b AND
llama3.2:3b both returned "maximum pending requests exceeded";
ollama journal showed an /api/embed retry-flood from the litellm
host plus a stuck qwen3:14b generation at ~1.1 t/s). Alternate
hosts were probed and rejected: tony-dell ollama is itself
saturated ("maximum pending requests exceeded"), con01/idc02/idc03
ollama lanes are prod-embed or weak-host gated, mn01 has no
ollama and ~0GB free, litellm `ollama-*` generative routes are
either admission-gated to omen (`load_high`) or saturated,
`cf-*` free allocation is exhausted, `or-free-nemotron-nano`
works but ran ~505s/call in the parent window (reasoning model).

The same `~/nestcode-omen-resume.sh` runner continues into leg 2
immediately after the screen leg: it probes llama3.2:3b, then runs
the command above (up to 3 congestion-retry passes, infra rows
dropped between passes). Results land in
`results-rust-p3-llama32.jsonl` → mirrored to
`tony-dell:~/nestcode-eval-results/` — dedup-compatible with
tails-card OPS-3692 item 3, so whichever runner gets there first
completes the shared arm.

For context, the ALREADY-COMPLETED weak-stage-2 datapoint (tails
dispatch 20261230-041504, commit 04458c1 on its unmerged branch,
results mirrored on tony-dell): `or-free-gemma31b` direct,pct
× reps=2 — pct +9pp self-final (77% vs 68%) but **−4pp held-out**
(64% vs 68%): ~13pp of pct's weak-stage-2 gain is self-grade
inflation. The artifact edge did NOT survive hidden tests at
mid-tier stage-2 weakness; llama3.2:3b tests the extreme end of
the weakness ladder.

## Context / caveats

- tony-omen is a shared fleet lane: litellm `ollama-*` routes are
  admission-gated (`llm-admission denied: load_high` while this ran),
  so all omen eval traffic in this dispatch went DIRECT to
  `:11434`, serially — RAM (~9-11GB free vs qwen3:14b ~9.5GB +
  hermes3:8b ~5.5GB resident) forbids overlapping the screen with a
  stage-2 model.
- tony-dell ollama is also saturated ("maximum pending requests
  exceeded") — not a viable alternate stage-2 host; con01/idc02/idc03
  ollama lanes are embed-prod or weak-host gated.
- Held-out scoring (`heldout_rust.py score`) applied to completed
  p3 rows where time permits — the gemma31b arm showed ~13pp of
  pct's weak-stage-2 gain was self-grade inflation, so self-final
  alone overstates pct.
