# NestCode stage-1 screen — qwen2.5-coder:7b (code-tuned ≤8B candidate)

Date: 2026-12-30 · Card: `nestcode-qwen3-coder-8b-stage1` (+ spec-gap
`nestcode-qwen3-coder-8b-stage1-spec-gap`) ·
Dispatches: `20261230-064527-context-evals-nestcode-two-sta` (con01,
initial attempt — blocked), `20261230-093208` + `20261230-130054`
(mn01, completion + verdict)
Follow-up to: `2026-12-30-p0-followup-reps-ref-tests.md`

## Status: COMPLETE — screen ran, parse gate FAILED, eval arm not run

### Spec deviation: model tag

`qwen3-coder:8b` does **not exist** on the ollama registry — the
qwen3-coder library only ships `30b` (30B-A3B MoE) and `480b`
(480B-A35B) tags. Per the card's own fallback, the candidate is
**`qwen2.5-coder:7b`** (Qwen2.5-Coder-7B-Instruct, 4.7 GiB Q4_K_M),
verified present on ollama.com and now pulled on tony-omen
(`ollama list`: `qwen2.5-coder:7b  dae161e27b0e  4.7 GB`).

### Screen results (11 rust-tasks x {pc,pct} = 22 calls)

Endpoint: `http://tony-omen.taila0626a.ts.net:11434`,
`stage1_screen.py --templates pc,pct`, num_predict=1024.
Artifact: `evals/nestcode/results-stage1-screen-qwen2.5-coder-7b.jsonl`
(gitignored data file; canonical copy in dispatch worktree
`dispatch-wt-20261230-093208-remainder-of-nestcode-qwen3-co`).

| template | parse_ok | rate | latency mean/med/max (s) | has_pseudocode | n_tests (parsed) |
|----------|----------|------|--------------------------|----------------|------------------|
| pc       | 6/11     | 55%  | 200 / 154 / 467          | 6/6            | 0 (pc emits none by design) |
| pct      | 7/11     | 64%  | 168 / 127 / 426          | 7/7            | ~5.9 avg         |
| **all**  | **13/22**| **59%** | ~184 / ~140 / 467     | 13/13          | —                |

- Zero transport errors — all 9 misses are genuine JSON-adherence
  failures (model emits array-style pseudocode / prose that
  `extract_json` cannot parse), same failure class as llama3.2:3b.
- Every parsed row had non-empty pseudocode; pct rows averaged ~6
  generated tests.
- Throughput on omen (GTX 1650 4 GB, mostly CPU + partial offload,
  host load ~18-30 during the run): ~2-7 min/call, 22 calls ≈ 75 min.

### Verdict vs gate

Gate for the pc-arm eval: **stage1 parse_ok >= ~80%**. Best template
here is pct at 64%; overall 59%. **Gate FAILED — the pc-arm eval
(stage-1=qwen2.5-coder:7b@omen, stage-2=gemini-3.5-flash-lite-free,
reps=2) was NOT run**, per spec ("eval run iff parse gate passed,
else document and stop").

### Screen leaderboard (rust-tasks.jsonl, parse_ok)

| model | backend | parse_ok | notes |
|-------|---------|----------|-------|
| gemini-3.5-flash-lite-free | litellm | 22/22 (100%) | hosted frontier-lite |
| or-free-gemma31b | litellm | 19/22 (86%) | clears gate |
| hermes3:8b | ollama/omen | ~64% (pc only, partial) | below gate |
| **qwen2.5-coder:7b** | **ollama/omen** | **13/22 (59%)** | **code-tuning did NOT fix JSON adherence** |
| llama3.2:3b | ollama/omen | ~2/11 (8-18%) | floor |

Code-specialization (qwen2.5-coder) underperforms the generalist
or-free-gemma31b on *format adherence* — the stage-1 bottleneck is
instruction-following/JSON discipline, not coding knowledge. The
≤8B-local stage-1 path remains unproven; next candidates per
ssot.nest-bench.yml: BitNet-2B (ternary, different failure profile)
or a prompt-side fix (JSON-mode / grammar constraint) rather than
another base model.

### History (for the record)

1. **~06:47** — parent dispatch `20261230-064527` started
   `ollama pull qwen2.5-coder:7b` on tony-omen (after verifying
   `qwen3-coder:8b` nonexistent), reached ~83%, then **tony-omen went
   off the tailnet ~06:50** (host-down, not tailnet fault — 100%
   packet loss to all addresses; last heartbeat load_1m=102).
   Outage carded OPS-3704; this report first committed as BLOCKED.
2. **~09:11** — tony-omen rebooted (back on tailnet, load ~30
   settling). Spec-gap card `nestcode-qwen3-coder-8b-stage1-spec-gap`
   claimed by dispatch `20261230-093208` (mn01).
3. **09:33-10:48** — attempt 1 re-pulled qwen2.5-coder:7b (4.7 GB,
   prior 83% blob lost in the crash) and ran the screen to completion:
   22/22 rows in `results-stage1-screen-qwen2.5-coder-7b.jsonl`.
   Session exited 1 at close-out before writing the verdict; the
   gitignored results file survived in its worktree.
4. **13:05** — attempt 2 (`20261230-130054`, this dispatch) recovered
   the results file, computed the verdict (gate failed), and updated
   this report + `ssot.nest-bench.yml`. No re-run needed — the screen
   was already complete.

### Commands (for reproduction)

```bash
# 1. model pull (done — qwen2.5-coder:7b on tony-omen)
ssh tony-omen '/home/tony/ollama/bin/ollama pull qwen2.5-coder:7b'

# 2. stage-1 screen — 11 tasks x {pc,pct} = 22 calls (~75 min on omen)
python3 evals/nestcode/stage1_screen.py \
  --ollama http://tony-omen.taila0626a.ts.net:11434 \
  --models qwen2.5-coder:7b --templates pc,pct \
  --corpus evals/nestcode/rust-tasks.jsonl \
  --out evals/nestcode/results-stage1-screen-qwen2.5-coder-7b.jsonl

# 3. pc-arm eval — SKIPPED, parse gate failed (59% < ~80%)
#    command shape preserved in git history / card comms if a future
#    model clears the gate:
#    python3 evals/nestcode/run_eval.py --lang rust --arms pc ...
```

### Notes for the record

- Screen baseline for comparison (parent report): llama3.2:3b ~8%,
  hermes3:8b 64% (pc only), or-free-gemma31b 86%,
  gemini-3.5-flash-lite-free 100%. qwen2.5-coder:7b lands at 59% —
  below hermes3:8b and far below the 80% gate.
- `or-free-north-code` (cohere/north-mini-code:free via litellm) is a
  code-specialized free hosted model — still NOT a substitute for the
  local ≤8B question.
- tony-omen disk note: `/home` hit 100% (26 MB free) during this
  window — card `disk-auto-tony-omen-home` (review) already tracks
  it; the screen itself is network-in/RAM-bound and completed fine.
