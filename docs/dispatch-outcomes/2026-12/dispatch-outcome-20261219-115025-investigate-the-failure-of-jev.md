# Dispatch outcome — timer-alert-idc02-jev-retrain

## What changed

- Added durable investigation record: `docs/ssot/jobs/infrastructure/2026-12-19-jev-retrain-idc01-target-still-blocking.yml`.
- Posted card comms with the diagnosis and raised a board request for the remaining land-the-fix decision.
- No host/service state was changed; this was read-only diagnosis per the card spec.

## What was found

`jev-retrain.service` on `idc02` is still failed (`Result=exit-code`, `ExecMainStatus=255`). The requested 2026-11-29 journal window is rotated out — idc02's user journal only has the current boot since 2026-12-17 — but the failure cause is corroborated by systemd state, CMS `timer-timeline-idc02`, `/tmp/jev-retrain-*` artifacts, the deployed script, and live SSH probes:

- Latest recorded run: 2026-12-13 05:00:01 → 05:40:59 +07, exit 255; next timer run is Sun 2026-12-20 05:00 +07.
- `/tmp/jev-retrain-20261129-050000/ckpt.tgz` and `/tmp/jev-retrain-20261213-050001/ckpt.tgz` exist, so corpus/train/checkpoint stages completed; `corpus-stats.json` shows empty harvested corpus (`total=0`) for the retained runs.
- Deployed `~/CascadeProjects/ada-voice/scripts/jev-retrain.sh` on idc02 still sets `IDC01=idc01` and deploys via `scp`/`ssh` to idc01. `ssh idc01 true` from idc02 times out (`rc=255`); idc03 is reachable.
- Root cause: obsolete deploy/harvest target `idc01` (retired 2026-11-14). This matches the prior verified card-archive note for 2026-11-29: failure at `[4/5] deploy to idc01`.
- Fix already exists but is not landed: `tonezzz/ada-voice` PR #29 (`fix/jev-retrain-retarget`, head `cd1f83a`) is open/unmerged and changes the script to harvest from idc03 and deploy/restart `jev-student` on `tony-omen:8780`. idc02's ada-voice checkout is on `main` and still runs the old script; the presence of the local/remote branch does not affect the timer.
- Retarget viability checked: idc03 has `~/.local/share/ada/jev-corpus.jsonl` (1,069,248 bytes, 4636 lines); tony-omen `jev-student.service` is active and `http://tony-omen.taila0626a.ts.net:8780/health` returns `{"ok":true,"model":"jev-student-distilmulti","thr":0.7}`.
- PR #29 CI check-run `test` concluded `failure` at the `pytest` step; job logs require admin rights, so relatedness to the shell-only script change is unproven.

## Result

Done-condition satisfied by documentation: the failure cause is identified and posted to the card comments, with a durable job record in the worktree. The service is not fixed because landing the fix requires merging/deploying `ada-voice` PR #29 (or disabling the timer), which is outside this dispatch's allowed scope. A board request was raised with options; recommended option is to fix/verify PR #29 CI, merge it, and pull the idc02 ada-voice checkout before Sunday 2026-12-20 05:00 +07.

## How to verify

- Card comms on `timer-alert-idc02-jev-retrain` contain the diagnosis and request.
- Job record: `docs/ssot/jobs/infrastructure/2026-12-19-jev-retrain-idc01-target-still-blocking.yml`.
- Remote checks already run: `ssh idc02 'systemctl --user show jev-retrain.service ...'`, `systemctl --user list-timers jev-retrain.timer`, `journalctl --user -u jev-retrain.service`, `ssh idc02 'ssh idc01 true'`, and CMS `timer-timeline-idc02` via MDDB `/v1/get`.
- After the requested action lands, verify with `ssh idc02 'systemctl --user start jev-retrain.service'` or wait for the Sunday timer and confirm `Result=success` / CMS row clears.

lessons:
- idc02 user journal only retains the current boot; for older timer failures use `/tmp` work dirs, `systemctl show` timestamps, and CMS `timer-timeline-<host>` together.
- `jev-retrain` fails in deploy, not train: `ckpt.tgz` in `/tmp/jev-retrain-*` proves the checkpoint was produced before the retired `idc01` target killed the run.
- A fix branch in the same checkout does not help a systemd unit that executes the main checkout path; the branch must be merged and the checkout updated.
- GitHub check-runs API exposes conclusion/failed step without admin, but job logs may still 403.
