# Dispatch outcome — timer-alert-idc02-ada-ocb-eval (attempt 3)

## Task
Redeploy runner-agent from repository to idc02 via scp and resume timer
investigation for `ada-ocb-eval.service` on idc02.

## What was done
- Ran from idc02 itself (dispatch executor landed on the target host).
- `scp scripts/board/runner-agent.py idc02:~/.local/bin/runner-agent` —
  installed md5 `69d3f5aef10235447d839aa974ca2403`, matches repo copy
  (`scripts/board/runner-agent.py`).
- Investigated `journalctl --user -u ada-ocb-eval.service` and
  `systemctl --user list-timers ada-ocb-eval.timer`.

## Findings — condition now genuinely green
- **First fully-scheduled post-fix run passed.** The 18:20:53 +07 timer
  elapse (the datapoint prior attempts were waiting on) completed at
  18:21:05 with **score=10/10, service_result=success, rc=0,
  mddb 200**. All 10 eval scenarios PASS including previously-failing
  `card-status-real-ref`, `card-context-pack`, `preflight-gates-readonly`.
- History for the day: 06:22 = 6/10 fail, 12:21 = 7/10 fail (pre-fix,
  fixture-archive incident), 13:33 manual = 10/10, **18:20 scheduled =
  10/10**.
- Next timer elapse: Tue 2026-12-15 00:20:11 +07.
- `systemctl --user show` confirms Result=success, ExecMainStatus=0.

## Result
Spec satisfied and the underlying timer condition is resolved on a
scheduled (non-manual) run for the first time. No code changes needed;
this card's re-queue history was a stale-spec artifact — the real defect
was eval fixture rot fixed earlier today.

## How to verify
- `ssh idc02 'md5sum ~/.local/bin/runner-agent'` → 69d3f5ae…
- `ssh idc02 'journalctl --user -u ada-ocb-eval.service --since today'`
  → 18:21 run score=10/10, service_result=success
- `ssh idc02 'systemctl --user list-timers ada-ocb-eval.timer'` → next
  00:20 +07

## Lessons
- Timer-alert cards for this card kept re-queueing a satisfied spec
  (4th dispatch today); check the card's latest comms + journal before
  re-doing the scp — prior attempts had already verified md5 match.
- The 18:20 scheduled run is the first clean scheduled datapoint —
  timer-sentinel should auto-close on next sweep; if it re-opens again
  the sentinel's staleness check itself may need a look.
