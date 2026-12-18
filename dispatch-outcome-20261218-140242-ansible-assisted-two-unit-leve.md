# Dispatch outcome — tony-dell-timer-unit-repairs (SYS-0069)

Date: 2026-12-18 · Runner: tony-macbook · Branch: `dispatch/20261218-140242-ansible-assisted-two-unit-leve` · Commit: `eeebf09`

## What the card asked

Two unit-level repairs on tony-dell, codified so they don't regress:
(1) `log-shipper.timer` + `log-shipper-severe.timer` flagged
`timer-no-next-elapse`; (2) `tmp-reaper.service` exit-code rc=1
consec=6. Verify: next-elapse in `systemctl list-timers`, tmp-reaper
exits 0, job-runs.jsonl records success on next sweep.

## What was actually wrong

**Item 1 — detector false positive, units never broken.** All five
related timers (`log-shipper`, `log-shipper-severe`, `-mha` twins,
`tmp-reaper`) are enabled + `active (waiting)` with real
`NextElapseUSecRealtime` values; installed units are identical to the
committed `systemd/generated/tony_dell/` manifests (zero
drift for these units in `jobs-render-drift --hosts tony_dell`).
The `job-auto-health-tony-dell` comms show the signature of a probe
flake: a *rotating* subset of healthy jobs flagged
`timer-no-next-elapse` each sweep (ops-percussion, queue-mgr,
cms-h3-publish, nest-queue-health, tony-dell-monitor, devin-watchdog,
log-shipper, …), every one `RECOVERED` the next sweep with
`consec-fail=0` and full success counts — coinciding with tony-dell
overload + the mddb-ops crash-loop during the idc03 disk-full
incident. Root cause in `scripts/ops/job-health-sweep.py`:
`timer_problems()` ignored the rc of `systemctl --user show <timer>
-p NextElapse*`; under load the call hits `CTL_TIMEOUT=15s`
(`sh()` → rc=127), the empty parse was read as "no next elapse", and
`is-enabled`/`is-active` had the same judge-the-error-text hole.

**Item 2 — real bug, two rc=1 vectors.** `journalctl --user -u
tmp-reaper.service` shows every 6h run failing on
`/tmp/snap-private-tmp` — snapd's root-owned `drwx------` private
tmp. `PROTECTED_PREFIXES` covered `snap.*` but not the dashed name,
so the generic tier tried to delete it → EACCES → rc=1 forever.
Live verification then exposed a second vector: a candidate
(`/tmp/tmpoab32rfm`) vanished between `iterdir()` and `unlink()`
(concurrent job scratch churn) → `FileNotFoundError` → `rm-failed`
→ rc=1.

## Changes (commit `eeebf09` on the dispatch branch)

- `scripts/ops/tmp-reaper.py` — added `snap-private-tmp` to
  `PROTECTED_PREFIXES` (+ docstring); `safe_delete()` catches
  `FileNotFoundError` → `(True, "already-gone")`.
- `scripts/ops/job-health-sweep.py` — `timer_problems()` now returns
  `(probs, info, probe_err)`; rc==127 or rc!=0+empty-stdout on any
  systemctl probe, or a failed/empty `show`, yields `probe_err`
  routed to the existing `sweep:probes` pseudo-verdict ("sweep blind
  for them") instead of a per-job flag. Genuine active-but-elapsed
  timers (rc=0, empty elapses) still flag `timer-no-next-elapse`.
- `tests/ops/test_job_health_sweep.py` — updated for the 3-tuple +
  5 new probe-failure cases; `tests/ops/test_tmp_reaper.py` — new
  (tier classification + safe_delete already-gone/outside-root).
  **46 tests pass.**
- `docs/ssot/jobs/infrastructure/2026-12-18-tony-dell-timer-unit-
  repairs.yml` — full trail doc.

## Verification

- On tony-dell (live): `systemctl --user list-timers` shows next
  elapse for `log-shipper.timer` (hourly), `log-shipper-severe.timer`,
  `tmp-reaper.timer` (18:20 ICT); all `enabled`/`active`.
- Fixed `tmp-reaper.py` copied to `tony-dell:/tmp/jhs-verify-20261218/`
  and run for real against live `/tmp` with `TMP_REAPER_REPORT_DIR`
  override → `failed=0`, **RC=0** (snap-private-tmp no longer a
  candidate).
- Fixed `job-health-sweep.py` `timer_problems()` run live on
  tony-dell → `probs=[]`, real elapse values, `perr=""` for all 5
  units.
- Ansible layer checked: `jobs-render-drift.py --hosts tony_dell` →
  no drift for any of the five units; `jobs-units-converge.yml`
  (jobs_units group) already owns install/enable/next-elapse-verify.
  **No playbook change was needed — the defects were in repo scripts,
  delivered by `chaba-repo-sync.timer` (git), not in units.**

## Post-merge propagation (expected, not yet landed)

Scripts are git-tracked: after merge-sweep lands `eeebf09` on
origin/master, tony-dell's exec checkout `~/CascadeProjects/chaba`
pulls within the hour; the next `tmp-reaper.timer` fire (18:20 ICT)
then runs the fixed script → `job-runs.jsonl` records rc=0 → the
hourly `job-health-sweep` clears `consecutive-failures:6`. The sweep
fix propagates the same way to every jobs host.

## Out-of-scope observation

`jobs-render-drift --hosts tony_dell` also reports 28 *disabled*
orphan rendered units (jobs moved off tony-dell; files inert,
`jobs_units_prune=true` is the opt-in cleanup) + `set-factor-paper`
content drift (self-heals via converge-check auto-apply). Tracked by
the daily drift gate; noted on the card.

## How to verify

1. `ssh tony-dell 'systemctl --user list-timers log-shipper.timer
   log-shipper-severe.timer tmp-reaper.timer'` → NEXT column populated.
2. After merge + repo-sync: `journalctl --user -u tmp-reaper.service
   --since today | tail` → `status=0/SUCCESS`; `job-runs.jsonl` last
   tmp-reaper line `"rc": 0`.
3. `python3 -m unittest tests.ops.test_job_health_sweep
   tests.ops.test_tmp_reaper` → 46 tests OK.

lessons:
- timer-no-next-elapse flagging a ROTATING subset of jobs with
  consec-fail=0 and full success counts = systemctl probe flake under
  load, not unit death — check job-auto-health-<host> comms for the
  recover-next-sweep pattern before touching units.
- job-health-sweep systemctl probes: rc==127 (sh timeout) or
  rc!=0 + empty stdout means "no answer", never a state verdict.
- `/tmp/snap-private-tmp` is snapd infra (root 0700) — belongs in
  PROTECTED_PREFIXES next to `snap.*`; any permanently-undeletable
  top-level /tmp entry fails tmp-reaper rc=1 forever by design.
- tmp-reaper candidates can vanish mid-scan (concurrent job
  scratch); FileNotFoundError on delete is `already-gone`, not
  `failed`.
- These jobs are USER units (`~/.config/systemd/user`) — probe with
  `systemctl --user` + `XDG_RUNTIME_DIR`; plain systemctl sees
  nothing.
