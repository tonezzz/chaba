# Dispatch Outcome: nestcode-p0-followup-tails

Task ID: `20261231-190141-follow-up-to-card-nestcode-p0-`
Card: `nestcode-p0-followup-tails`
Date: 2026-12-31

## What changed / was found

1. **Recovered and verified complete `or-free-gemma31b` weak-stage-2 + held-out results** from `tony-dell:~/nestcode-eval-results/` (`results-rust-p2-gemma31b.jsonl` and `results-rust-p2-gemma31b-heldout.jsonl`, both 44/44 rows, 0 missing `heldout_ok`):
   - `direct` (n=22, reps=2): 1st-pass 9/22 (41%), self-final 15/22 (68%), **held-out 15/22 (68%)**, fix_mean 1.27 (28 total), lat_mean 82s.
   - `pct` (n=22, reps=2, stage-1 `gemini-3.5-flash-lite-free`): 1st-pass 10/22 (45%), self-final 17/22 (77%), **held-out 14/22 (64%)**, fix_mean 1.14 (25 total), lat_mean 82s.
   - **Verdict**: On `or-free-gemma31b`, `pct` repeats P1's self-consistency inflation (+9pp self-final, −11% fix_total) without beating `direct` on held-out reference tests (−4pp: 64% vs 68%). Probed `or-free-gemma31b` on LiteLLM for a `pc` arm check and confirmed it is now retired (`HTTP Error 400: Bad Request`, absent from `/v1/models`), so `pc` directly on a weaker stage-2 remains untested.
2. **Extended `tony-omen` stage-1 format-adherence screen** (`evals/nestcode/results-stage1-screen-omen.jsonl`, backed up to `tony-dell:~/nestcode-eval-results/results-stage1-screen-omen.jsonl`): grew from 34 to **63/110 rows** with 0 transport errors before hitting our pre-timeout safety cutoff (load average on `tony-omen` was 12.1–18.3, above the spec's `< ~10` gate, dropping to 5.86 only at 19:18):
   - `qwen3:14b`: **22/22 complete** — `pc` 9/11 (82%), `pct` 9/11 (82%), total **18/22 (82%)** — **CLEARS** the 80% gate.
   - `qwen3:0.6b`: **22/22 complete** — `pc` 3/11 (27%), `pct` 6/11 (55%), total **9/22 (41%)** — **FAILS** the 80% gate.
   - `hermes3:8b`: **12/22** — `pc` 8/11 (73%), `pct` 1/1 (100%, 10 remaining).
   - `hermes3:3b`: **7/22** — `pc` 0/7 (0%, 4 `pc` + 11 `pct` remaining).
   - `phi3`: **0/22** (not reached before 19:24 cutoff).
3. **`llama3.2:3b @ omen` weak stage-2 (`results-rust-p3-llama32.jsonl`)**: Not run — `tony-omen` load stayed 12.1–18.3 until 19:18 and the 30-min dispatch budget was spent advancing the stage-1 screen without GPU contention.
4. **Updated docs**: [evals/nestcode/reports/2026-12-30-p0-followup-reps-ref-tests.md](evals/nestcode/reports/2026-12-30-p0-followup-reps-ref-tests.md) and [docs/ssot/infrastructure/ssot.nest-bench.yml](docs/ssot/infrastructure/ssot.nest-bench.yml).

## How to verify

- Inspect backed-up JSONLs on `tony-dell:~/nestcode-eval-results/` (`results-stage1-screen-omen.jsonl` = 63 rows, `results-rust-p2-gemma31b{,-heldout}.jsonl` = 44 rows each).
- Validate YAML & report diff: `python3 -c "import yaml; yaml.safe_load(open('docs/ssot/infrastructure/ssot.nest-bench.yml'))"` and `python3 evals/nestcode/summarize.py evals/nestcode/results-rust-p2-gemma31b-heldout.jsonl`.
- Resume remaining 47 omen screen rows (when `tony-omen` load < ~10) with the spec's `stage1_screen.py` command, then run `llama3.2:3b` (`--arms direct,pc,pct`) + `heldout_rust.py score`.

```yaml
spec_coverage:
  - item: "1. Stage-1 screen omen (5 models x 2 templates = 110 rows)"
    status: partial
    note: "63/110 rows completed & synced to tony-dell (qwen3:14b 18/22=82% PASS, qwen3:0.6b 9/22=41% FAIL, hermes3:8b 9/12, hermes3:3b 0/7, phi3 0/22); blocked from full 110/110 by tony-omen load 12.1-18.3 (>10 gate) and 30m dispatch cap"
  - item: "2. Weak stage-2 gemma31b (direct,pct x 11 tasks x reps=2 = 44 rows)"
    status: done
    note: "44/44 complete recovered from tony-dell:~/nestcode-eval-results/results-rust-p2-gemma31b.jsonl; or-free-gemma31b now retired on LiteLLM (HTTP 400)"
  - item: "3. Weak stage-2 llama3.2:3b @ omen (44 rows)"
    status: not-done
    note: "Blocked by tony-omen load 12.1-18.3 (>10 gate) and 30m dispatch cap consumed by stage-1 screen"
  - item: "4. Heldout-score completed p2/p3 rows"
    status: partial
    note: "p2-gemma31b 44/44 heldout-scored (direct 15/22=68% vs pct 14/22=64%); p3 not yet run"
  - item: "5. Update report + ssot.nest-bench.yml nestcode status with weak-stage-2 verdict"
    status: done
    note: "Updated evals/nestcode/reports/2026-12-30-p0-followup-reps-ref-tests.md and docs/ssot/infrastructure/ssot.nest-bench.yml"

lessons:
  - "tony-dell:~/nestcode-eval-results/ preserves gitignored eval JSONLs across worktree teardowns — always check and sync back there before dispatch exit."
  - "or-free-gemma31b was retired from LiteLLM by 2026-12-31 (HTTP 400, absent from /v1/models); avoid launching full sweeps without checking /v1/models first."
  - "Run fastest stage-1 models first on shared/loaded ollama hosts and enforce a hard checkpoint 6-7m before the 30m dispatch timeout so partial progress + docs still commit cleanly."
```
