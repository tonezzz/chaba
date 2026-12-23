# dispatch-outcome-25691219-162339-investigate-the-failure-of-jev

## Result: no-op — fix already landed and verified live on idc02

Card `timer-alert-idc02-jev-retrain` (timer-alert for `jev-retrain.service`
on idc02, last failed run 2026-12-13 05:40 +07, originally alerted 11-29
05:20). Tony re-queued it 3x today (12:23 reopen, 16:03, 16:23); two prior
dispatches already diagnosed and fixed it. This session re-verified state
on idc02 — nothing new to change.

## Root cause (confirmed, documented on card earlier today)

`~/CascadeProjects/ada-voice/scripts/jev-retrain.sh` on idc02 still
targeted **retired host idc01** (OPS-0096). The script ran ~40 min of CPU
training, then died at the deploy step (`scp`/`ssh` to idc01) with
exit 255 — hence `Result=exit-code`, `ExecMainStatus=255`.

Fix: ada-voice PR #29 retargeted the script — `CORPUS_HOST=idc03`,
`SERVE_HOST=tony-omen` (jev-student :8780) — squash-merged as `435ef40`
on 2026-12-19; idc02's ada-voice checkout pulled.

## Verified this session (2026-12-19 ~16:30 +07)

- `systemctl --user status jev-retrain.service` on idc02: `inactive
  (dead)`, `Main PID code=exited status=255` is the stale 12-13 run;
  `is-failed` = `inactive` (reset-failed already cleared it).
- `systemctl --user list-timers jev-retrain.timer`: next elapse
  **Sun 2026-12-20 05:00:00 +07** (~12h out). Timer armed.
- Deployed script at
  `~/CascadeProjects/ada-voice/scripts/jev-retrain.sh` on idc02 is at
  `435ef40` and contains `CORPUS_HOST=idc03`, `SERVE_HOST=tony-omen`,
  `SERVE_URL=http://tony-omen.taila0626a.ts.net:8780`; comment header
  explicitly notes idc01 retired (OPS-0096).
- Prior session also verified: all ssh paths idc02→idc03/tony-omen,
  corpus files present on idc03, jev-student health on tony-omen, and a
  full `--no-deploy` smoke run on idc02 (corpus merge 1877 rows, ~113 min
  train under load).

## Why the card keeps reopening

The service stays `inactive (dead)` with a stale `status=255` Main PID
between weekly runs — timer-sentinel re-alerts on each queue because the
last recorded result is still exit-code. It will self-clear after the
Sun 05:00 run succeeds. No code change needed.

## Verification for reviewer

```
ssh idc02 'systemctl --user list-timers jev-retrain.timer; \
  systemctl --user is-failed jev-retrain.service; \
  grep -nE "CORPUS_HOST|SERVE_HOST" ~/CascadeProjects/ada-voice/scripts/jev-retrain.sh'
```

Expected: timer next = 2026-12-20 05:00 +07, is-failed=inactive,
CORPUS_HOST=idc03 / SERVE_HOST=tony-omen.

lessons:
- jev-retrain.service alerts recur until the next Sunday 05:00 run clears the stale exit-code state — verify `systemctl --user list-timers` + script version before re-doing diagnosis.
- `is-failed` returns `inactive` after `reset-failed`; the dead unit's Main PID still shows the old status=255 — that's history, not current failure.
