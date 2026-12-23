# Dispatch outcome — timer-alert-idc02-ada-ocb-eval (re-queued run, verification pass)

Date: 2026-12-14 ~14:55 +07. Host: tony-macbook (runner); target host idc02. Repo: chaba.

## Context

This card was re-queued at 14:50 after the 13:31 attempt (on idc02) already
completed the spec and auto-merged (`78f65f96`). This run is a verification
pass: confirm the deployed state is still green, then close.

## Done-condition results (re-verified live)

1. **runner-agent.py on idc02 == repo — no scp needed.**
   `md5sum ~/.local/bin/runner-agent` on idc02 =
   `69d3f5aef10235447d839aa974ca2403`, identical to `scripts/board/runner-agent.py`
   in this worktree (== origin/master). The drift-guard "installed runner-agent
   drifted" defer flags remain stale — same finding as the 12-12 and 12-14 13:31
   runs. Delivery path is runner-agent self-update/sync-runner-tools anyway.

2. **Journal investigation — state confirmed healthy post-fix.**
   - Scheduled run 12:21 +07: **7/10 FAIL** (`card-status-real-ref`,
     `card-context-pack`, `preflight-gates-readonly` — all "answer missing
     ada-ocb-eval-fixture / ADA-1837"). This was the last pre-fix failure.
   - Manual verification run 13:33 +07 (post-fix): **10/10 PASS,
     `service_result=success`, mddb 200** (ocb-eval-20261214-133312).
   - Timer armed: next elapse **18:20 +07** (`systemctl --user list-timers`).
   - Fixture card `ada-ocb-eval-fixture`: column=`done`, open guard request
     `permanent-fixture-do-not-answer-v2-of-ar-71fb72` (updated 13:32) —
     archive exemption re-armed.
   - Follow-up card `fixture-archive-guard-durable-flag` exists in backlog
     (durable `archive_exempt` flag instead of unanswered-request exemption).

## What the prior attempt fixed (for the record)

Fixture card `ada-ocb-eval-fixture` (ADA-1837) was cap-archived 12-14 04:23
after Tony answered its archive-guard request on 12-05, silently removing the
unanswered-request exemption the cap-archive sweep honors. Prior attempt
unarchived it to `done` and raised guard request v2; verified by re-running the
unit (10/10). Full detail: `dispatch-outcome-20261214-133108-goal-redeploy-runner-agent-fro.md`.

## Result

**No new changes needed — spec satisfied by prior attempt; this run verified
live state.** Zero code/config commits; only this outcome doc.

## How to verify

- `ssh idc02 'md5sum ~/.local/bin/runner-agent'` → `69d3f5ae…`.
- `ssh idc02 'journalctl --user -u ada-ocb-eval.service --since today'` →
  13:33 run 10/10 success; next timer fire 18:20 +07.
- Board: `ada-ocb-eval-fixture` in `done` with open request
  `permanent-fixture-do-not-answer-v2-of-ar-71fb72`.

lessons:
- Timer-alert cards re-queue a stale spec (runner-agent scp) while the real defect is board state elsewhere — always read the journal AND prior attempt comms before acting; this run was pure verification.
- A re-queued timer-alert after a successful fix still deserves a live re-check (journal + fixture guard) — cheap, and catches regressions between attempts.
