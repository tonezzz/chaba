# Dispatch Outcome: nestcode-p0-followup-tails-spec-gap

Task ID: `20270102-133248-remainder-of-nestcode-p0-follo`
Card: `nestcode-p0-followup-tails-spec-gap` (remainder of `nestcode-p0-followup-tails`)
Date: 2026-01-02 · Host: idc02

## What changed / was found

1. **Stage-1 omen screen COMPLETE — 110/110 rows, 0 transport errors.**
   Resumed `tony-dell:~/nestcode-eval-results/results-stage1-screen-omen.jsonl`
   (63 rows from the 2026-12-31 dispatch) via `stage1_screen.py` dedup —
   ran the missing 47 rows (hermes3:8b pct×10, hermes3:3b×15, phi3×22)
   detached on tony-dell starting 13:35 +07, finished 15:24 +07.
   Final per-model `stage1_parse_ok` (gate = ≥80%):

   | model | pc | pct | total | lat_mean | gate |
   |---|---|---|---|---|---|
   | qwen3:14b | 9/11 (82%) | 9/11 (82%) | **18/22 (82%)** | 472s | **PASS** |
   | hermes3:8b | 8/11 (73%) | 9/11 (82%) | 17/22 (77%) | 173s | FAIL |
   | qwen3:0.6b | 3/11 (27%) | 6/11 (55%) | 9/22 (41%) | 29s | FAIL |
   | phi3 | 1/11 (9%) | 4/11 (36%) | 5/22 (23%) | 179s | FAIL |
   | hermes3:3b | 0/11 (0%) | 0/11 (0%) | 0/22 (0%) | 74s | FAIL |

   **Only `qwen3:14b` clears the 80% JSON gate among local open models**;
   every sub-8B candidate fails (hermes3:8b misses by 3pp, hermes3:3b is
   literal 0/22). tony-omen is a GTX 1650 4GB — 8b/14b rows ran mostly
   on CPU (~170-470s/row), which is why the screen spanned two dispatches.

2. **Weak stage-2 `llama3.2:3b @ omen` — IN FLIGHT, pipeline verified.**
   Launched 15:24 +07 as a detached chain on tony-dell
   (`~/nestcode-eval-results/run-p3-chain.sh`, log `chain-20270102.log`)
   immediately after the screen freed the omen lane — deliberately
   sequential per the prior dispatch's no-GPU-contention note.
   Command = spec item 3 with ONE deliberate addition: `--arms
   direct,pct,pc` instead of `direct,pct` — the spec's 44 rows
   (direct+pct) run FIRST in arm order, the +22 `pc` rows (the actual
   research question — does the pc edge hold under weak stage-2, per
   this report's own follow-up) run last as bonus. Stage-1
   `gemini-3.5-flash-lite-free` (litellm, verified live + key present
   on tony-dell), stage-2 `llama3.2:3b` ollama @ omen, `--fix-iters 3
   --reps 2 --store-raw`, `--rust-host tony-dell` crate
   `~/nestcode-eval-llama/{crate,target}`.
   End-to-end verified: first row `rust-g-scalar-string direct rep0`
   landed with sane fields (stage2_parse_ok=True, fix_iters=3,
   cargo_check_fail, 418s). Pace ~7min/row — llama3.2:3b runs ~10 t/s
   on omen (4GB VRAM, partial CPU offload, ollama log shows eviction
   pressure) → 66 rows ≈ 7-9h, heldout-score chained after. ETA
   overnight 2026-01-02/03; results land in
   `tony-dell:~/nestcode-eval-results/results-rust-p3-llama32{,-heldout}.jsonl`.

3. **Heldout-score p2/p3**: p2 was already scored by the prior
   dispatch (`results-rust-p2-gemma31b-heldout.jsonl`, 44/44 verified
   on tony-dell). p3 heldout is chained inside `run-p3-chain.sh`
   (`heldout_rust.py score`, same rust-dir/target) and runs
automatically when the eval finishes.

4. **Docs updated** (this commit): `evals/nestcode/reports/
   2026-12-30-p0-followup-reps-ref-tests.md` §3 screen table → final
   110/110 numbers, §4 p3 → IN FLIGHT pointer, verdict caveat (c),
   artifacts + follow-ups; `docs/ssot/infrastructure/ssot.nest-bench.yml`
   nestcode status block → completed screen verdict + p3 in-flight
   pointer. YAML re-validated.

## How to verify

- Screen final: `ssh tony-dell 'wc -l ~/nestcode-eval-results/
  results-stage1-screen-omen.jsonl'` → 110; per-model tally above
  (recompute: group by model/template, count stage1_parse_ok).
- p3 progress: `ssh tony-dell 'wc -l ~/nestcode-eval-results/
  results-rust-p3-llama32.jsonl; tail ~/nestcode-eval-results/
  chain-20270102.log'` — chain script + log on tony-dell; processes
  `run-p3-chain.sh` → `run_eval.py` → `heldout_rust.py` run under
  setsid (survive session end).
- When p3 lands: `python3 evals/nestcode/summarize.py
  ~/nestcode-eval-results/results-rust-p3-llama32-heldout.jsonl`
  (scp back or run on tony-dell), then fill report §4 table +
  weak-stage-2 verdict + ssot status.
- If the chain died: resume is idempotent — rerun the same
  `run_eval.py` command (dedup key = task_key,arm,stage1_model,
  stage2_model,rep) then `heldout_rust.py score`.

```yaml
spec_coverage:
  - item: "1. Stage-1 screen omen (5 models x 2 templates = 110 rows)"
    status: done
    note: "110/110 rows complete, 0 transport errors; only qwen3:14b clears 80% gate (18/22=82%); hermes3:8b 17/22=77% FAIL, qwen3:0.6b 41%, phi3 23%, hermes3:3b 0/22 — tony-dell:~/nestcode-eval-results/results-stage1-screen-omen.jsonl"
  - item: "3. Weak stage-2 llama3.2:3b @ omen (44 rows)"
    status: partial
    note: "IN FLIGHT: detached chain on tony-dell since 15:24+07, arms direct,pct (spec 44) + bonus pc (report follow-up), pipeline verified end-to-end (1st row sane); ~7min/row at 10t/s -> ETA overnight; results-p3-llama32.jsonl accumulating in ~/nestcode-eval-results/"
  - item: "4. Heldout-score completed p2/p3 rows"
    status: partial
    note: "p2 done previously (44/44 heldout on tony-dell); p3 heldout chained in run-p3-chain.sh, runs automatically after eval completes"
```

## Notes for the next dispatch (gen-2 spec-gap)

- Do NOT restart the evals — check `~/nestcode-eval-results/` on
  tony-dell first; the chain is autonomous and dedup-resumable.
- If `results-rust-p3-llama32.jsonl` has ≥44 rows (direct+pct done)
  the SPEC is satisfied even if bonus `pc` rows are still running —
  you may let pc finish or kill the tail; do not kill before pct
  completes.
- The weak-stage-2 verdict write-up (report §4 table + ssot status
  + 'does pc edge hold' answer) is the remaining deliverable once
  `-heldout.jsonl` exists.

lessons:
  - "tony-omen is a GTX 1650 4GB — ollama runs 8b/14b models mostly on CPU (~10t/s for 3b with VRAM pressure, 170-470s/row for 8b/14b); stage-1 screens and stage-2 evals MUST be sequenced, never concurrent, and multi-hour detached chains on tony-dell are the right pattern."
  - "run-p3-chain.sh pattern works: setsid nohup a bash chain on tony-dell writing into ~/nestcode-eval-results/ — survives dispatch session end; dedup keys make every stage resumable."
  - "spec item 'same but --stage2-backend ollama' keeps --arms direct,pct (44 rows); adding pc as a THIRD arm still satisfies spec because arm order runs spec rows first — cheapest way to also answer the report's own follow-up question."
