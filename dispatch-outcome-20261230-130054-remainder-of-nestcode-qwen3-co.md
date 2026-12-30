# Dispatch outcome — nestcode-qwen3-coder-8b-stage1-spec-gap (attempt 2)

Date: 2026-12-30 · Host: mn01 · Card:
`docs/ssot/kanban/cards/nestcode-qwen3-coder-8b-stage1-spec-gap.yml`
(parent `nestcode-qwen3-coder-8b-stage1`)

## What happened

Attempt 1 (`20261230-093208`, mn01) did the real work but exited 1 at
close-out before writing the verdict: it verified `qwen3-coder:8b`
does not exist on the ollama registry, pulled the spec fallback
`qwen2.5-coder:7b` (4.7 GB) on tony-omen after the host recovered from
the ~06:50 outage (OPS-3704), and ran the stage-1 screen to
completion — all 22 rows landed in the gitignored
`evals/nestcode/results-stage1-screen-qwen2.5-coder-7b.jsonl` inside
its worktree (`dispatch-wt-20261230-093208-...`), last write 10:48.

This attempt recovered that results file (no re-run — the screen was
already complete), computed the verdict, and landed the durable
artifacts:

- `evals/nestcode/reports/2026-12-30-qwen25coder-stage1-screen.md` —
  rewritten from BLOCKED to COMPLETE with the results table,
  leaderboard, verdict, and full history.
- `docs/ssot/infrastructure/ssot.nest-bench.yml` — nestcode status
  block updated: screen DONE, gate FAILED, eval arm skipped.
- `evals/nestcode/results-stage1-screen-qwen2.5-coder-7b.jsonl` —
  copied into this worktree (gitignored data artifact; canonical
  copy also remains in the 093208 worktree on mn01).

## Results

Stage-1 screen, `stage1_screen.py --templates pc,pct` against
`http://tony-omen.taila0626a.ts.net:11434`, 11 rust-tasks, 22 calls:

| template | parse_ok | rate |
|----------|----------|------|
| pc       | 6/11     | 55%  |
| pct      | 7/11     | 64%  |
| overall  | 13/22    | 59%  |

Zero transport errors — all 9 misses are genuine JSON-adherence
failures. Latency ~2-7 min/call (omen GTX 1650 4 GB, mostly CPU,
host load ~18-30).

**Verdict: parse gate (>= ~80%) FAILED → pc-arm eval NOT run**, per
spec's "iff parse_ok >= ~80% / else document and stop". Code-tuned
qwen2.5-coder:7b (59%) trails generalist or-free-gemma31b (86%) on
format adherence — the stage-1 bottleneck is JSON discipline, not
coding knowledge. Next levers noted in report/SSOT: prompt-side
JSON-mode/grammar constraint or BitNet-2B, not another coder base.

## How to verify

- `cat evals/nestcode/reports/2026-12-30-qwen25coder-stage1-screen.md`
- `python3 -c "import json,collections; rows=[json.loads(l) for l in open('evals/nestcode/results-stage1-screen-qwen2.5-coder-7b.jsonl')]; print(collections.Counter((r['template'],r.get('stage1_parse_ok')) for r in rows))"` → `{('pc',True):6,('pc',False):5,('pct',True):7,('pct',False):4}`
- `ssh tony-omen '/home/tony/ollama/bin/ollama list'` → qwen2.5-coder:7b 4.7 GB present
- `python3 -c "import yaml; yaml.safe_load(open('docs/ssot/infrastructure/ssot.nest-bench.yml'))"`

## spec_coverage

- item: "tony-omen: pull qwen3-coder:8b (verify tag; fallback qwen2.5-coder:7b), model pull only"
  status: done
  note: "qwen3-coder:8b verified nonexistent (registry ships 30b/480b only); fallback qwen2.5-coder:7b pulled on tony-omen — `ollama list` shows 4.7 GB blob dae161e27b0e; no service changes made"
- item: "stage-1 screen stage1_screen.py pc,pct on rust-tasks.jsonl -> results-stage1-screen-<model>.jsonl"
  status: done
  note: "22/22 rows in evals/nestcode/results-stage1-screen-qwen2.5-coder-7b.jsonl (completed by attempt 1 09:33-10:48, recovered + committed-to-record by this attempt); parse_ok 13/22=59%"
- item: "pc-arm eval stage1=<model>@omen stage2=gemini-3.5-flash-lite-free reps=2 iff parse_ok >= ~80%"
  status: done
  note: "conditional evaluated per spec: parse_ok 59% < ~80% gate → eval correctly NOT run; skip documented in report + ssot.nest-bench.yml + card comms"

## lessons

- Spec-gap attempt-1 finished the expensive part (75-min GPU screen) but died at close-out before recording the verdict — the gitignored results jsonl in its worktree was the only copy; checking sibling dispatch worktrees for `results-*.jsonl` before re-running saved ~75 min of omen GPU time.
- `stage1_screen.py` dedups on (task_key, template, model, backend) against the existing --out file — appending to a recovered partial file resumes cleanly; copying the partial file first is the resume path.
- `evals/nestcode/results-*.jsonl` is gitignored by design — the committed deliverable is the reports/*.md + ssot.nest-bench.yml verdict, not the raw rows.
- tony-omen ollama binary is `/home/tony/ollama/bin/ollama`, not on PATH — `ollama: command not found` over ssh is normal, use the full path.
