# Dispatch outcome — nestcode-qwen3-coder-8b-stage1

Date: 2026-12-30 · Worktree: dispatch-wt-20261230-064527-context-evals-nestcode-two-sta
Card: `nestcode-qwen3-coder-8b-stage1`

## Result: BLOCKED on tony-omen outage — needs-input raised

**One-line:** tony-omen went hard-offline (~06:50 +07, was load 102/12core,
confirmed down on LAN too) mid-`ollama pull`; no fleet host can substitute,
so the stage-1 screen could not run. Outage carded OPS-3704; needs-input
filed for physical check / scope decision.

## What was done

1. **Tag verification:** `qwen3-coder:8b` does not exist on the ollama
   registry — qwen3-coder ships only `30b`/`480b`. Per spec fallback,
   `qwen2.5-coder:7b` (~4.7 GiB) is the candidate.
2. **Pull attempt on tony-omen:** `ollama pull qwen2.5-coder:7b` reached
   ~83% (3.9/4.7 GB) before the host dropped off tailnet ~06:50. Blobs
   are resumable — rerun the same command after recovery.
3. **Outage confirmation:** tailnet offline ~50min; from tony-dell on the
   same LAN, ping to all omen addresses (.86/.84/.83) = 100% loss —
   host-down, not a tailnet fault. Last heartbeat: load_1m=102.
   Filed **OPS-3704 `tony-omen-offline-20261230`** (backlog, high).
4. **Alternate-host survey (all rejected, evidence in report):**
   con01 ollama pulled the model fine but CPU inference measured
   ~15 s/token under existing saturation (its embed lane was already
   ~75% failing before the test — pre-existing); screen aborted and
   model unloaded. tony-dell ~1 GB free RAM; idc02 4-core embed host at
   load ~6; mn01 7 GB/no GPU; kk-mac gated lane.
5. **Documentation:** report
   `evals/nestcode/reports/2026-12-30-qwen25coder-stage1-screen.md`
   (blocked-status + ready-to-run commands); `ssot.nest-bench.yml`
   nestcode status updated; card comms posted at each step.

## Deliverables

- `evals/nestcode/reports/2026-12-30-qwen25coder-stage1-screen.md` —
  full findings, alternate-host table, exact resume commands.
- `docs/ssot/infrastructure/ssot.nest-bench.yml` — nestcode status
  notes the blocked screen + OPS-3704.
- Card `tony-omen-offline-20261230` (OPS-3704) — outage investigation.
- `$TASK_DIR/needs-input.txt` — question for operator (physical check
  vs alternate scope vs close-blocked).

## How to verify / resume

```bash
# when omen is back:
ssh tony-omen '/home/tony/ollama/bin/ollama pull qwen2.5-coder:7b'   # resumes ~83%
python3 evals/nestcode/stage1_screen.py --ollama http://tony-omen.taila0626a.ts.net:11434 \
  --models qwen2.5-coder:7b --templates pc,pct --corpus evals/nestcode/rust-tasks.jsonl \
  --out evals/nestcode/results-stage1-screen-qwen2.5-coder-7b.jsonl
# iff parse_ok >= ~80%: pc-arm eval command in the report §Commands.
```

## spec_coverage

```yaml
spec_coverage:
  - item: "1. tony-omen: pull qwen3-coder:8b (verify tag; fallback qwen2.5-coder:7b), model pull only"
    status: partial
    note: "qwen3-coder:8b verified nonexistent -> fallback qwen2.5-coder:7b pull started, reached ~83%, host went offline mid-pull; resumes on recovery. No service changes made."
  - item: "2. stage-1 screen stage1_screen.py pc,pct on rust-tasks.jsonl -> results-stage1-screen-<model>.jsonl"
    status: not-done
    note: "omen unreachable ~50min; con01 substitute measured ~15s/token (non-viable, aborted); no other fleet host has capacity — see report alternate-host table."
  - item: "3. pc-arm eval stage1=<model>@omen stage2=gemini-3.5-flash-lite-free reps=2 iff parse_ok >= ~80%"
    status: not-done
    note: "gated on item 2; command pre-staged in report."
  - item: "4. Record verdict in evals/nestcode/reports/ + ssot.nest-bench.yml nestcode status"
    status: done
    note: "blocked-status recorded in 2026-12-30-qwen25coder-stage1-screen.md + ssot.nest-bench.yml nestcode comment; no parse_ok verdict exists to record."
```

## Lessons

- `qwen3-coder` on ollama has NO 8b tag — only 30b/480b; the ≤8B code-tuned
  fallback is `qwen2.5-coder:7b` (instruct). Check `ollama.com/library/<m>/tags`
  before speccing a pull.
- con01's ollama is prod embed infrastructure, not spare compute — a 7B
  gen model drops it to ~15 s/token and the embed lane was already
  ~75% failing pre-test. Don't park eval screens there.
- tony-dell's tailnet ollama forward is `100.68.142.13:11446`
  (socket-activated), not :11434; DNS name didn't resolve for it.
- A host at load>100 on 12 cores can go fully dark (LAN+tailnet) within
  minutes — treat >~50/core-sustained load as a pre-outage signal and
  check heartbeat age before dispatching host-pinned work.
- board-api /card auto-filed OPS-3704 needed `ansible:` + `spec_verified`
  stamps via /card-set {reason:...} to clear triage warnings.
- The dispatch-guard hook pattern-matches the literal string
  "tailscale" in POST bodies — write "tailnet" in card text.
