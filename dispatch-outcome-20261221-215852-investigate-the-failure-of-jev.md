# dispatch-outcome — timer-alert-idc02-jev-retrain (attempt 6)

## Result

Root cause identified and documented on the card. The original
2026-11-29 05:20 failure was the deployed `jev-retrain.sh` targeting retired
`idc01`; that was fixed by ada-voice PR #29 (`435ef40`) and pulled to idc02.
The first post-fix scheduled run on 2026-12-20 05:00 +07 then failed for a new,
narrower reason: a post-deploy health-check race.

On 2026-12-20, `jev-retrain.service` completed corpus merge, training,
checkpoint pull, checkpoint deploy to `tony-omen`, and `jev-student` restart.
The script's remote deploy command ran `systemctl --user restart jev-student &&
sleep 12 && curl -s $SERVE_URL/health`. `jev-student` restarted at 06:47:59
+07, Uvicorn finished startup at 06:48:14 +07, but the single curl ran around
06:48:11 +07, got connection-refused (curl exit 7), and ssh propagated exit 7.
The oneshot therefore recorded `Result=exit-code`, `ExecMainStatus=7` even
though the deployed model service is healthy.

No host or service state was changed. The durable fix is queued as
`OPS-2951` / `fix-jev-retrain-post-deploy-health-check-715d1d` for ada-voice:
replace the fixed 12s sleep + single curl with bounded `/health` readiness
retries, then pull idc02's ada-voice checkout after merge.

## Evidence

- `hostname` on the dispatch runner: `idc02`.
- `systemctl --user show jev-retrain.service` on idc02:
  `ActiveState=failed`, `Result=exit-code`, `ExecMainStatus=7`,
  start `2026-12-20 05:00:01 +07`, exit `2026-12-20 06:48:11 +07`.
- `journalctl --user -u jev-retrain.service --since '2026-12-20 05:00' --until '2026-12-20 08:00'` on idc02:
  `[1/5] harvest corpus from idc03` → `train corpus: 1877 rows` →
  `[3/5] pull checkpoint back` → `[4/5] deploy to tony-omen` at 06:47:38 +07 →
  exit status 7 at 06:48:11 +07; `[5/5] bench` never ran.
- `journalctl --user -u jev-student.service` on `tony-omen`:
  restart requested 06:47:58 +07, service started 06:47:59 +07,
  `Uvicorn running on http://100.75.102.88:8780` / startup complete 06:48:14 +07.
- `curl http://tony-omen.taila0626a.ts.net:8780/health` from `tony-omen`
  now returns HTTP 200 `{"ok":true,"model":"jev-student-distilmulti","thr":0.3}`;
  `systemctl --user status jev-student.service` is `active (running)` since
  2026-12-20 06:47:59 +07.
- CMS `ada-cms-pages/timer-timeline-idc02` via
  `scripts/ada/cms-report-note.py timer-timeline-idc02 --read` shows
  `jev-retrain | enabled | 12-20 06:48 | exit-code | 7` and still lists
  `jev-retrain` under currently failed services.
- `git -C ~/CascadeProjects/ada-voice show 435ef40^:scripts/jev-retrain.sh`
  confirms the pre-fix script used `IDC01=idc01` for corpus/deploy/bench;
  current checkout `dddeebc` still has `sleep 12 && curl -s $SERVE_URL/health`.
- `/tmp/jev-retrain-20261129-050000/ckpt.tgz` exists on idc02 (480M,
  2026-11-29 05:18), corroborating the original failure after checkpoint pull
  at the retired-idc01 deploy step. The 11-29 journal window itself is rotated
  out (`journalctl --user --list-boots` starts 2026-12-18).

## Files changed

- `docs/ssot/jobs/infrastructure/2026-12-19-jev-retrain-idc01-target-still-blocking.yml`
  — status updated to `first-run-failed-health-check-race`; added the
  2026-12-20 first-run evidence, diagnosis, and OPS-2951 follow-up.
- `docs/ssot/infrastructure/ssot.audit.hosts.yml`
  — replaced the stale "owner decision / retired idc01" known-failure note
  with the current exit-7 health-check race and the queued fix.
- `dispatch-outcome-20261221-215852-investigate-the-failure-of-jev.md`
  — this outcome.

## Board actions

- Posted the diagnosis to `timer-alert-idc02-jev-retrain` comms.
- Created and queued `OPS-2951` (`fix-jev-retrain-post-deploy-health-check-715d1d`)
  for the ada-voice script fix; stamped `spec_verified=2026-12-21`.

## How to verify

```bash
ssh idc02 'systemctl --user show jev-retrain.service \
  -p ActiveState,Result,ExecMainStatus,ExecMainStartTimestamp,ExecMainExitTimestamp; \
  journalctl --user -u jev-retrain.service --since "2026-12-20 05:00" \
  --until "2026-12-20 08:00" --no-pager | tail -80'

ssh tony-omen 'systemctl --user status jev-student.service --no-pager; \
  curl -sS -m 5 http://tony-omen.taila0626a.ts.net:8780/health'

python3 scripts/ada/cms-report-note.py timer-timeline-idc02 --read | grep jev-retrain
```

Expected now: `jev-retrain.service` remains failed with exit 7 from the
2026-12-20 run, `jev-student.service` is active and `/health` returns 200, and
the CMS leaf shows the same `12-20 06:48 | exit-code | 7` row until OPS-2951
lands and the next Sunday run succeeds.

spec_coverage:
  - item: "Investigate the failure of jev-retrain.service on idc02 which exited with an error code on 2026-11-29 at 05:20"
    status: done
    note: "Original cause confirmed via prior journal archive, /tmp checkpoint artifact, and git history: deployed script targeted retired idc01; current recurrence diagnosed from retained 2026-12-20 journal."
  - item: "Access the host idc02 and run journalctl --user -u jev-retrain.service"
    status: done
    note: "Ran on idc02; the 2026-11-29 window is rotated out, but the 2026-12-20 run journal was captured and analyzed."
  - item: "Cross-reference the timeline using CMS timer-timeline-idc02"
    status: done
    note: "Live CMS read shows jev-retrain last run 2026-12-20 06:48, result exit-code, exit 7."
  - item: "Done-condition: failure cause identified and documented in card comments, or service fixed and verified running"
    status: done
    note: "Diagnosis posted to card comms; service fix is follow-up OPS-2951 because the remaining defect is in ada-voice, not this chaba worktree."

lessons:
- `jev-retrain.sh` must poll `/health` readiness instead of `sleep 12 && curl` once; tony-omen Uvicorn needed ~15s after restart.
- curl exit 7 inside the remote ssh command propagates as the service's exit status, so `ExecMainStatus=7` can mean "health endpoint not up yet", not a deploy failure.
- tony-omen binds jev-student to the tailscale IP only; `curl 127.0.0.1:8780` refuses, use `http://tony-omen.taila0626a.ts.net:8780`.
- idc02's user journal only retains the current boot; for rotated timer failures use `/tmp/<job>-*` artifacts, CMS timer-timeline, systemd state, and git history of the executed script.
- board-api `/card` needs `"from":"devin"` for OPS-2688 auto-arm; an explicit action without `from` can create an unarmed backlog card (queue it with `/action do=queue`).
