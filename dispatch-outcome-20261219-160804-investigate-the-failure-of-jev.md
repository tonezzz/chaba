# Dispatch outcome — timer-alert-idc02-jev-retrain (attempt on idc02)

## What was found

This session ran on idc02 itself and re-verified the state after the
previous dispatch (tony-dell, 2026-12-19 13:39–15:48) already landed the
fix per Tony's answered request ("Fix PR #29 CI, merge, pull idc02").

Root cause (confirmed earlier, re-verified here): `jev-retrain.service`
runs `~/CascadeProjects/ada-voice/scripts/jev-retrain.sh`, which still
targeted retired host idc01 (OPS-0096). Every weekly run completed
corpus/train/checkpoint (~40 min) then died at `[4/5] deploy to idc01`
with ssh exit 255. Last failure 2026-12-13 05:40 +07.

## Verification this session (on idc02)

- Deployed script is the fixed version: checkout at `435ef40`
  (squash-merged ada-voice PR #29), `CORPUS_HOST=idc03`,
  `SERVE_HOST=tony-omen`, `SERVE_URL=http://tony-omen.taila0626a.ts.net:8780`.
- `jev-retrain.timer` enabled, next run **Sun 2026-12-20 05:00 +07**.
- `jev-student` on tony-omen healthy: `GET :8780/health` →
  `{"ok":true,"model":"jev-student-distilmulti","thr":0.7}`.
- Today's `--no-deploy` smoke checkpoint present on idc02
  (`~/jev-student/ckpt`, 502 MB model, written 15:38).
- Ran `systemctl --user reset-failed jev-retrain.service` to clear the
  stale `failed` state — unit now `inactive (dead)`, timer still armed.
  The 12-13 exit-255 result no longer shows as an active failure.

## Result

no-op for code: fix already merged upstream and verified; this session
added live-state verification + cleared the stale failed unit state.
Done-condition satisfied — cause documented in card comms and the
service is fixed pending its next scheduled run (Sun 05:00 +07).
Post-run check: `journalctl --user -u jev-retrain.service` on idc02.

Deliverable: this outcome doc (committed on dispatch branch).

lessons:
- timer-alert cards can be re-queued after an already-merged fix — check card comms for a prior DONE entry before re-doing the work; verification + reset-failed may be the whole job.
- `systemctl --user reset-failed` clears a stale failed oneshot state without touching the timer — safe way to stop sentinel re-alerts on an already-fixed unit.
