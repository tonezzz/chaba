# Dispatch outcome — nestcode-p0-followup-reps-ref-tests (20261230-021630)

## What changed

- `evals/nestcode/run_eval.py` — added `--reps N` (rows carry `rep`,
  dedup key includes it); fixed resume-dedup bug where direct-arm rows
  (`stage1_model=None`) never matched, producing duplicates.
- `evals/nestcode/stage1_screen.py` — NEW stage-1 format screen
  (ollama + litellm backends, pc/pct templates, parse_ok + latency).
- `evals/nestcode/heldout_rust.py` + `evals/nestcode/heldout-rust/` —
  NEW hidden reference-test suite: 11 hand-written `.gold.rs` +
  11 synthesized `heldout_ref` test modules (litellm-synthesized,
  gold-validated); scorer strips model `#[cfg(test)]` and appends the
  held-out module before remote `cargo test` on tony-dell.
- `evals/nestcode/reports/2026-12-30-p0-followup-reps-ref-tests.md` —
  updated report with reps=3 numbers + held-out + screen results.
- `docs/ssot/infrastructure/ssot.nest-bench.yml` — nestcode status
  `pilot-done` → `followup-done` with revised verdict; scorer block
  extended.

## Results

**Reps=3, stage-1=stage-2=gemini-3.5-flash-lite-free** (99 rows,
`results-rust-p1-gemini-reps3.jsonl`, n=33/arm):

| arm | 1st-pass | final | fix_mean | tokens in+out |
|-----|----------|-------|----------|----------------|
| direct | 48% | 76% | 1.06 | 104k+95k |
| pc | **64%** | **82%** | **0.73** | 105k+84k |
| pct | 52% | 76% | 1.03 | 130k+104k |

The pilot's "artifact does not beat direct" was small-n luck — the
pct-adversarial 4/4 did NOT replicate (8/12 vs direct 9/12). The arm
that DOES beat direct is `pc` (pseudocode-only): +16pp first-pass,
−31% fix-iters, fewer total tokens, +4s wall — meets the spec's
≥15-20% gate, triggering the deferred-infra revisit (cards filed).
`pct` (pseudocode+tests) is neutral-to-worse: generated tests are
net-negative; the algorithm artifact is what helps.

**Held-out suite** (`-heldout.jsonl`): self-final 76-82% vs heldout
67-70% — self-grading inflates ~9-12pp. pc still leads heldout
(70%). Suite caught real spec violations self-tests miss
(`rust-h-open-req-issues` opt_labels accepting number/bool items;
2/9 heldout vs 8/9 self). Confirmed `rust-h-file-id-ref` +
`rust-a-id-ref-slices` fail on ALL arms — model writes IDREF regex
inside `r#"..."#` where the pattern's `"#` terminates the raw string
early (genuine impl bug, not test artifact).

**Stage-1 screen**: or-free-gemma31b litellm 19/22 (86%) parse_ok —
small open models CAN clear the JSON gate (vs llama3.2:3b 8%,
hermes3:8b 64%). Omen ollama screen PARTIAL (host load 20-85 during
run; qwen3:14b warmup in flight) — 3 rows so far, all parse=True.

**Weak stage-2** PARTIAL: gemma31b direct-vs-pct 15/44 rows at
snapshot (litellm free-tier congestion); llama3.2:3b @ omen 0 rows
(omen queue). Both nohup'd, still appending; snapshots at
`tony-dell:~/nestcode-eval-results/` + worktree (gitignored).

## Follow-up cards filed

- OPS-3692 `nestcode-p0-followup-tails` — finish omen screen +
  weak stage-2 + heldout scoring + report update (queued).
- OPS-3693 `nestcode-qwen3-coder-8b-stage1` — pull code-tuned ≤8B to
  omen, screen + pc-arm eval (queued).
- SYS-3694 `nestcode-bitnet-cpp-unit` — bitnet.cpp CPU unit via
  ansible on mn01/idc03 (queued; flagged low-priority given JSON-
  emission risk for tiny models).

## How to verify

- Report: `evals/nestcode/reports/2026-12-30-p0-followup-reps-ref-tests.md`
- SSOT: `docs/ssot/infrastructure/ssot.nest-bench.yml` nestcode block
- Raw results (gitignored, snapshot on tony-dell):
  `evals/nestcode/results-rust-p1-gemini-reps3{,-heldout}.jsonl`,
  `tony-dell:~/nestcode-eval-results/`
- Summarize: `python3 evals/nestcode/summarize.py evals/nestcode/results-rust-p1-gemini-reps3.jsonl`
- Heldout scorer: `python3 evals/nestcode/heldout_rust.py --help`

spec_coverage:
  - item: "Reps=3 on 11 rust tasks, arms direct|pc|pct, stage-2 gemini-3.5-flash-lite-free constant"
    status: done
    note: "results-rust-p1-gemini-reps3.jsonl — 99 rows = 11 tasks x 3 reps x 3 arms; summarized in report §1"
  - item: "Stage-1 screen: hermes3:8b and qwen3:14b on tony-omen ollama; record stage1_parse_ok per model"
    status: partial
    note: "tony-omen at load 20-85 (tailnet relay, then recovering); qwen3:14b warmup in flight at close, 3/110 cells done all parse=True; litellm-side screen complete (gemma31b 86%); tails carded OPS-3692"
  - item: "Weaker stage-2 arm: qwen3:14b @ omen (or sub-frontier) direct vs pct"
    status: partial
    note: "qwen3:14b@omen infeasible under host load; substituted or-free-gemma31b (litellm, 15/44 rows) + llama3.2:3b@omen (0 rows, queued behind omen load); tails carded OPS-3692"
  - item: "Hidden reference-test suite for rust-tasks"
    status: done
    note: "heldout_rust.py + heldout-rust/ (11 gold-validated modules) landed; scored all 99 p1 rows — self vs heldout delta measured"
  - item: "If arm >=15-20% better, revisit deferred infra as separate cards"
    status: done
    note: "pc arm met gate (fix -31%, 1st +16pp, fewer tokens, +4s wall); filed OPS-3693 (Qwen3-Coder-8B stage-1) + SYS-3694 (bitnet.cpp unit)"
  - item: "DONE WHEN: results-rust-*.jsonl reps>=3 summarized in report + ssot.nest-bench.yml nestcode status; reference-test mechanism landed or carded"
    status: done
    note: "report 2026-12-30-p0-followup-reps-ref-tests.md + ssot status=followup-done; heldout mechanism landed"

lessons:
  - "run_eval dedup key must include stage1_model=None for direct arm AND rep index — resume after --reps produced 15 silent duplicate direct rows"
  - "tony-omen collapses under load>~15 (tailnet relay-only, ollama warmups take 10-60min); check `ssh tony-omen uptime` before launching omen-dependent evals"
  - "litellm or-free-* tier is bursty: expect 300-500s stalls mid-sweep; nohup + dedup-resume is mandatory, not optional"
  - "model-written #[cfg(test)] inflates rust final_ok ~9-12pp vs hidden reference tests; heldout_rust.py strips model tests before cargo test"
  - "models emit YAML escapes inside Rust string literals (\\n) producing uncompilable test code on escape-heavy tasks — affects all arms equally, not an arm signal"
