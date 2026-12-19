# dispatch-outcome — timer-alert-idc02-jev-retrain (attempt 5)

## Result: no-op verification — root cause confirmed, fix already landed

The 2026-11-29 05:20 `jev-retrain.service` failure was caused by the deployed
`~/CascadeProjects/ada-voice/scripts/jev-retrain.sh` still targeting retired
host `idc01` (OPS-0096). The run completed corpus merge, training, and
checkpoint pull, then died at `[4/5] deploy to idc01` when `scp`/`ssh` to
idc01 returned 255.

This session re-verified the live state on `idc02`; no service or host change
was needed. I updated the two stale job records so they no longer say the
retarget is still blocked/open.

## Evidence checked this session

- `ssh idc02 'journalctl --user -u jev-retrain.service ...'`:
  no entries for 2026-11-29 or latest run — the user journal only retains the
  current boot (`journalctl --user --list-boots` starts 2026-12-17 06:06 +07).
- `systemctl --user show jev-retrain.service` on idc02:
  `ActiveState=inactive`, `SubState=dead`, `is-failed=inactive`,
  `Result=success`; `ExecMainStatus=255` is stale history from the last real
  run at 2026-12-13 05:40 +07.
- `systemctl --user list-timers jev-retrain.timer` on idc02:
  active/waiting, next run **Sun 2026-12-20 05:00:00 +07**.
- CMS `ada-cms-pages/timer-timeline-idc02` fetched live via MDDB `/v1/get`:
  still shows the stale `jev-retrain | enabled | 12-13 05:40 | success | 255`
  row; this is the state timer-sentinel keeps re-alerting on until the next
  scheduled run.
- `/tmp/jev-retrain-20261129-050000/` on idc02 still exists: `ckpt.tgz`
  (480M, mtime 2026-11-29 05:18), matching a failure immediately after
  checkpoint pull at the deploy step.
- `git show 435ef40^:scripts/jev-retrain.sh` on idc02's ada-voice checkout
  shows the pre-fix script used `IDC01=idc01` for corpus harvest, deploy, and
  bench. Current checkout is `435ef40` and uses `CORPUS_HOST=idc03`,
  `SERVE_HOST=tony-omen`, `SERVE_URL=http://tony-omen.taila0626a.ts.net:8780`.
- `ssh idc02 'ssh -o BatchMode=yes -o ConnectTimeout=5 idc01 true'` still
  returns `ssh: connect to host idc01 port 22: Connection timed out`, rc=255.
- `curl http://tony-omen.taila0626a.ts.net:8780/health` returns
  `{"ok":true,"model":"jev-student-distilmulti","thr":0.7}`.

## Files changed

- `docs/ssot/jobs/infrastructure/2026-12-19-jev-retrain-idc01-target-still-blocking.yml`
  — status changed from `blocked` to `implemented-awaiting-first-run`; added
  the 2026-12-19 resolution/verification block and removed the stale open
  decision.
- `docs/ssot/jobs/infrastructure/2026-11-30-jev-retrain-retired-target.yml`
  — status changed from `blocked` to `resolved`; recorded the retarget
  resolution and pointer to the newer job record.
- This outcome file.

## Verification

Card comments already contain the diagnosis; this run adds the live re-check.
To verify locally:

```bash
ssh idc02 'systemctl --user list-timers jev-retrain.timer; \
  systemctl --user is-failed jev-retrain.service; \
  grep -nE "CORPUS_HOST|SERVE_HOST|SERVE_URL" \
    ~/CascadeProjects/ada-voice/scripts/jev-retrain.sh'
```

Expected: next timer `2026-12-20 05:00 +07`, `is-failed=inactive`, and the
script pinned to `idc03` / `tony-omen:8780`.

## Remaining watch item

The first post-fix proof is the scheduled Sunday run. If timer-sentinel keeps
re-firing before then, that is the stale-failed-rerun producer issue already
carded as OPS-2711, not a new jev-retrain failure.

lessons:
- idc02's user journal only retains the current boot; for old timer failures use `/tmp/<job>-*` artifacts, CMS timer-timeline, and git history of the executed script.
- `ExecMainStatus=255` can remain visible in `systemctl show` as stale history after `reset-failed`; check `is-failed`, `Result`, and the last-run timestamp before calling a unit currently failed.
- CMS `timer-timeline-idc02` is MDDB collection `ada-cms-pages`, key `timer-timeline-idc02`, readable via `POST http://100.102.134.91:11027/v1/get`.
- This card has repeatedly re-dispatched on the same verified-fixed state; the durable fix for that loop is OPS-2711, not another jev-retrain investigation.
