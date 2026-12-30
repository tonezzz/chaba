# Dispatch outcome — nestcode-p0-followup-reps-ref-tests-spec-gap (20261230-123447)

Attempt 2 (attempt 1 on tony-omen died in ~4s — executor crash, same
signature as the tails card's failed attempt; infra, not workload).
Ran on con01.

## What changed

- `evals/nestcode/reports/2026-12-30-p0-specgap-omen-screen-weak-stage2.md`
  — NEW supplement report: qwen3:14b omen screen results, hermes3:8b
  infra-blocker postmortem, weak stage-2 host survey, resume mechanism.
- `evals/nestcode/omen_resume.sh` — committed copy of the armed
  opportunistic runner (deployed: `con01:~/nestcode-omen-resume.sh`,
  sandbox `con01:~/nestcode-eval-run/`).
- `docs/ssot/infrastructure/ssot.nest-bench.yml` — nestcode status
  comment extended with spec-gap results (appended after Reports:,
  clear of the unmerged tails-branch hunks).

## Results

**Item 1 — stage-1 screen (omen ollama):**
- `qwen3:14b` COMPLETE 22/22 cells: pc 9/11 + pct 9/11
  `stage1_parse_ok` (82%/82%). Failures are genuine unparseable
  JSON on `rust-g-parse-ts`, `rust-h-file-id-ref` (both templates),
  `rust-a-id-ref-slices` (pct) — the IDREF-regex tasks fail the
  format gate AND impl level. 82% puts qwen3:14b in the
  or-free-gemma31b band (86%) — a 14B open model clears the JSON
  gate about as well as a 31B one.
- `hermes3:8b` PARTIAL: only the 3 pre-existing pc rows are real
  (all parse_ok). All 19 remaining cells (pc×8 + pct×11) were
  attempted ~16:00-16:50 but omen ollama's pending queue was
  saturated by OTHER tenants (journal: /api/embed retry-flood +
  a stuck qwen3:14b generation at ~1.1 t/s). Every cell exhausted
  its 4 retries in ~201s → recorded parse_ok=False. **These were
  infra failures, not parse failures** — dropped via error-field
  audit; results file now holds 25 truthful rows and is mirrored
  clean to `tony-dell:~/nestcode-eval-results/`.

**Item 2 — weaker stage-2 arm:** 0/44 rows — host-blocked for the
entire post-screen window. Probed and rejected every alternate:
tony-dell ollama saturated, con01/idc02/idc03 gated or prod-embed,
mn01 no ollama + ~0GB free, litellm `ollama-*` generative routes
admission-gated to omen or saturated, `cf-*` free neurons exhausted,
`or-free-nemotron-nano` ~505s/call. Chose `llama3.2:3b @ omen`
(spec's "another sub-frontier model" clause; ~3x faster than
qwen3:14b; also tails-card OPS-3692 item-3 — same dedup keys into
`results-rust-p3-llama32.jsonl`). qwen3:14b stage-2 remains the
un-run first choice (~10min/gen on omen CPU).

**Auto-resume armed:** `con01:~/nestcode-omen-resume.sh` (setsid,
PID 1681253) probes omen every 5min (6h cap/leg), then runs leg-1
hermes3:8b screen completion and leg-2 llama3.2:3b stage-2
(direct,pct × reps=2, stage-1 gemini-3.5-flash-lite-free, fix-iters
3, cargo verify on tony-dell). Up to 3 congestion-retry passes per
leg; infra-error rows are dropped between passes so dedup-resume
retries them instead of counting them as failures. A 10-min rsync
loop mirrors both results files to `tony-dell:~/nestcode-eval-results/`.
Everything runs from `con01:~/nestcode-eval-run/` (a stable copy of
evals/nestcode) so worktree GC cannot kill it.

Context datapoint already landed by tails dispatch (unmerged
branch 04458c1, results on tony-dell): `or-free-gemma31b` weak
stage-2 — pct +9pp self-final but −4pp held-out (~13pp self-grade
inflation); artifact edge did NOT survive hidden tests at
mid-tier weakness.

## How to verify

- Report: `evals/nestcode/reports/2026-12-30-p0-specgap-omen-screen-weak-stage2.md`
- Screen rows: `tony-dell:~/nestcode-eval-results/results-stage1-screen-omen.jsonl` (25 rows)
- Runner state: `con01:~/nestcode-omen-resume.log`, `con01:~/nestcode-eval-run/`
- qwen3:14b parse rates recomputed from the jsonl: pc 9/11, pct 9/11.

spec_coverage:
  - item: "Stage-1 screen: hermes3:8b and qwen3:14b on tony-omen ollama; record stage1_parse_ok per model"
    status: partial
    note: "qwen3:14b COMPLETE 22/22 cells (pc 9/11, pct 9/11 parse_ok — evals/nestcode/reports/2026-12-30-p0-specgap-omen-screen-weak-stage2.md §1); hermes3:8b only 3/22 real cells — 19 cells died on omen 503-saturation, dropped as infra rows, auto-resume armed on con01"
  - item: "Weaker stage-2 arm: qwen3:14b @ omen (or sub-frontier) direct vs pct"
    status: partial
    note: "0/44 rows — omen ollama saturated by other tenants entire window; every alternate host/lane probed and rejected (report §2); llama3.2:3b @ omen substitute armed in resume script leg-2 -> results-rust-p3-llama32.jsonl (dedup-compatible with tails OPS-3692)"

lessons:
  - "stage1_screen/run_eval record HTTP-503-exhausted cells as parse_ok=False/stage2_error rows — audit the 'error'/'stage1_error'/'stage2_error' fields and drop infra rows before counting parse rates, or a congestion window fabricates fake failures"
  - "tony-omen ollama has NO admission control on direct :11434 — the litellm 'llm-admission denied: load_high' gate only covers litellm-routed traffic; other tenants (embed retry-floods, stuck generations) can saturate the pending queue for hours"
  - "omen RAM (~9-11GB avail) serializes eval models: qwen3:14b ~9.5GB + hermes3:8b ~5.5GB + llama3.2:3b ~2.5GB cannot co-reside — run screen and stage-2 legs sequentially, never parallel"
  - "gen-N spec-gap cards: check ALL live sibling cards (nestcode-p0-followup-tails OPS-3692 owned the same two items) — share result filenames/dedup keys so whichever runner lands first completes the arm for both"
  - "nohup'd eval runners die with their worktree — copy evals/nestcode to a stable dir (~/nestcode-eval-run) and absolute-path everything before arming multi-hour resumes"
