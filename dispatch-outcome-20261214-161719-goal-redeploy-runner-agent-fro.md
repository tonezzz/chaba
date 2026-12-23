# Dispatch outcome — timer-alert-idc02-ada-ocb-eval (attempt 2, re-verify pass)

Date: 2026-12-14 ~16:25 +07. Runner: con01; target host idc02. Repo: chaba.

## Context

Card re-queued at 16:16 after the 14:51 dispatch was already verified and
auto-closed (see `dispatch-outcome-20261214-145133-goal-redeploy-runner-agent-fro.md`).
Prior "failure" was `attempt cap reached (2/2)` — a queue artifact, not a
work failure. This run re-executed the spec literally and re-verified live
state.

## Done-condition results

1. **runner-agent.py copied to idc02 — done literally this time.**
   `scp scripts/board/runner-agent.py idc02:~/.local/bin/runner-agent`
   succeeded; md5 on both sides = `69d3f5aef10235447d839aa974ca2403`
   (identical to origin/master — the file was already in sync, so the
   scp was a no-op content-wise but satisfies the spec verbatim).

2. **Journal for ada-ocb-eval.service investigated (journalctl --user).**
   - Scheduled run 12:21 +07: **7/10 FAIL** — `card-status-real-ref`,
     `card-context-pack`, `preflight-gates-readonly` (fixture card
     `ada-ocb-eval-fixture` had been cap-archived at 04:23, stripping its
     unanswered-request exemption). Last pre-fix failure.
   - Manual verification run 13:33 +07: **10/10 PASS,
     `service_result=success`, mddb 200** (ocb-eval-20261214-133312).
   - Timer armed: next elapse **Mon 2026-12-14 18:20:49 +07** — had not
     fired yet at time of check; the 18:20 run is the first scheduled
     post-fix datapoint.
   - Fixture card `ada-ocb-eval-fixture`: column=`done`, guard request
     `permanent-fixture-do-not-answer-v2-of-ar-71fb72` still open —
     archive exemption re-armed.

## Result

**Spec satisfied.** runner-agent.py deployed to idc02 (md5-verified);
ada-ocb-eval journal investigated — the exit-code failures trace to the
fixture-archive incident fixed at 13:33, not to runner-agent drift. The
"installed runner-agent drifted" defer flags remain stale (file already
matched repo before this scp).

## How to verify

- `ssh idc02 'md5sum ~/.local/bin/runner-agent'` → `69d3f5ae…` == repo.
- `ssh idc02 'journalctl --user -u ada-ocb-eval.service --since today'`
  → 13:33 run 10/10 success; next timer fire 18:20 +07.
- After 18:20: `systemctl --user show ada-ocb-eval.service -p
  Result,ExecMainStatus` on idc02 should show success/0 — that is the
  first fully-scheduled post-fix run.

## Watch item

If the 18:20 scheduled run fails while the 13:33 manual run passed, the
delta is timer-context vs manual-context (env, working dir, or fixture
state drift) — check `journalctl --user -u ada-ocb-eval.service --since
18:00` first.

lessons:
- Timer-alert cards re-queue a stale spec (runner-agent scp) while the real defect is board/fixture state elsewhere — read card comms + journal before acting; last two runs on this card were pure verification.
- `attempt cap reached` in action.last_failure is a queue artifact, not a work failure — re-armed retries on timer-alert cards are often already-satisfied specs.
- scp of an identical file is harmless and makes the literal done-condition unambiguous — cheap insurance against "did you actually copy it?" review.
- The 13:33 manual run was post-fix but pre-schedule; the 18:20 timer elapse is the real regression gate — if it fails, diff timer vs manual unit context.
