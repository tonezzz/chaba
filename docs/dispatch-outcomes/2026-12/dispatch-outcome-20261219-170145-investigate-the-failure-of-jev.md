# dispatch-outcome-20261219-170145-investigate-the-failure-of-jev

## Result: no-op — fix already landed and verified live (3rd verification today)

Card `timer-alert-idc02-jev-retrain` (`jev-retrain.service` on idc02,
last real failure 2026-12-13 05:00→05:40 +07, originally alerted 11-29
05:20). Tony re-queued it again at 16:52 today; two prior dispatches
(133919, 162339) already diagnosed, fixed, and verified. This session
re-verified live state on idc02 — nothing new to change.

## Root cause (confirmed earlier today, unchanged)

`~/CascadeProjects/ada-voice/scripts/jev-retrain.sh` on idc02 targeted
**retired host idc01** (OPS-0096). Each weekly run burned ~40–113 min of
corpus harvest + CPU training, then died at the deploy step
(scp/ssh to idc01) with exit 255 → `Result=exit-code`,
`ExecMainStatus=255`. The 11-29 journal window is rotated out; the
12-13 run's `~/jev-student/ckpt` timestamp (05:38) plus deploy-target
grep confirmed training completed before the deploy step failed.

Fix: ada-voice PR #29 retargeted the script — `CORPUS_HOST=idc03`,
`SERVE_HOST=tony-omen` (jev-student :8780) — squash-merged as `435ef40`
on 2026-12-19; idc02's checkout pulled.

## Verified this session (2026-12-19 ~17:10 +07, ssh idc02)

- `systemctl --user list-timers jev-retrain.timer`: next elapse
  **Sun 2026-12-20 05:00:00 +07** (~12h out). Timer armed.
- `systemctl --user is-failed jev-retrain.service`: `inactive`;
  `Result=success`; `ActiveState=inactive`. The stale
  `ExecMainStatus=255`/`ExecMainExitTimestamp=2026-12-13 05:40:59 +07`
  is history from the last pre-fix run, not a current failure.
- Deployed script on idc02 is at `435ef40` and contains
  `CORPUS_HOST=idc03`, `SERVE_HOST=tony-omen`,
  `SERVE_URL=http://tony-omen.taila0626a.ts.net:8780`.
- Prior sessions additionally verified: ssh paths idc02→idc03/tony-omen,
  corpus files on idc03, jev-student `/health` ok on tony-omen, and a
  full `--no-deploy` smoke run (1,877 train rows, ~113 min under load).

## Why the card keeps reopening

Timer-sentinel re-alerts on each manual queue while the unit's last
recorded result is still the pre-fix exit-code. It self-clears after
the Sun 2026-12-20 05:00 +07 run succeeds against the new targets.
No code change needed; do not re-diagnose.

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
- `ExecMainStatus=255` on an `inactive`/`Result=success` unit is stale history from the last pre-fix run — check `Result` and `is-failed`, not just ExecMainStatus.
