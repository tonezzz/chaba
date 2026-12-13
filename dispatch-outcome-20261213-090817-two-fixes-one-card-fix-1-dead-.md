# Dispatch outcome — backup-alerting-blind-spots (two fixes, one card)

Card: `backup-alerting-blind-spots` (OPS-2251). Branch:
`dispatch/20261213-090817-two-fixes-one-card-fix-1-dead-`, commit
`fc675b1eb3d` (7 files, +323/-6). Not pushed — dispatcher merges.

## FIX 1 — dead-man watchdog (LIVE on tony-dell)

- New `scripts/ops/backup-heartbeat-watchdog.sh` (bash + curl + python3,
  no new deps): GET `$BOARD_API/backup-heartbeat` (default idc03 tailnet),
  exit 1 when (a) unreachable/non-2xx/non-JSON/no-repos-map, (b) freshest
  heartbeat of any kind > `WATCHDOG_FRESH_H` (26h) — checked first so
  "nobody reported" and "everyone failing" stay distinct, (c) zero
  fresh-ok repos in 26h while beats arrive.
- Declared `backup-heartbeat-watchdog` in `ssot.jobs.yml` (tony_dell,
  every 30min, timeout 2m, emit_run) + `excluded_jobs` in
  `ssot.backup-repos.yml` (monitor, never POSTs).
- Installed live: script scp'd to
  `tony-dell:~/CascadeProjects/chaba/scripts/ops/` (md5-verified
  identical to branch — repo-sync lands the tracked copy post-merge),
  render-jobs shipped to /tmp and `--host tony_dell --ids
  backup-heartbeat-watchdog --install` run on-host. Timer enabled;
  manual `systemctl --user start` → Result=success, journal shows
  "ok — 20 repos, 19 fresh-ok, freshest 0.5h ago", job-emit posted to
  job-runs.jsonl + MDDB. Next timer fire verified in list-timers.
- Fail path verified: deployed script rc=1 vs `BOARD_API=http://127.0.0.1:9`;
  all mock-server cases (unreachable, http500, non-JSON, empty repos,
  all-stale, all-fail) rc=1 with distinct messages; healthy rc=0.
  Alert path: failed oneshot → tony-dell job-health-sweep (hourly :23)
  → job-auto-health card — independent of idc03 as specced.

## FIX 2 — mirror skip-leg blindness

- `scripts/ops/restic-gdrive-mirror.sh`: ssh sync legs now FAIL (not
  SKIP+exit-0) on absent remote source; `local` legs keep SKIP;
  `RESTIC_GDRIVE_OPTIONAL_LEGS` (space/comma-sep) downgrades absent to
  SKIP. `--preflight` now reports per-leg `source=` state
  (dir-present/ABSENT/HOST-UNREACHABLE/declared) and exits 1 on absent
  non-optional ssh sources — it always claimed "source reachability"
  but never checked sync legs.
- Verified on tony-dell with /tmp copy + env overrides only (live
  mirror untouched): bogus ssh leg → DIAGNOSIS + rc=1 (was rc=0 SKIP);
  optional → SKIP rc=0; bogus local → SKIP rc=0; preflight bogus →
  ABSENT rc=1; real default legs all dir-present. Caught+fixed a real
  bug during verification: `${RESTIC_GDRIVE_OPTIONAL_LEGS//,/ }` under
  `set -u` crashed when unset (first "pass" was accidental) — now
  `${...:-}` normalized first.
- Goes live via merge + chaba-repo-sync (unit execs the repo-checkout
  script; ansible owns only unit+env) — next 06:45 run uses new logic.

## Per-leg heartbeats — evaluated, not implemented

Cost: ~4 `mirror-leg-*` repos + per-leg report calls (~20 lines), but
skipped/optional legs would need ok-posts or `enabled:false` to avoid
no-heartbeat false-positives — and unit journal + job-health already
surface per-leg DIAGNOSIS + whole-mirror ok:false. Marginal gain doesn't
justify the registry surface now; revisit if leg-level trending becomes
needed. Documented in the trail doc.

## Files

- `scripts/ops/backup-heartbeat-watchdog.sh` (new)
- `scripts/ops/restic-gdrive-mirror.sh` (FIX 2)
- `docs/ssot/infrastructure/ssot.jobs.yml` (+job)
- `docs/ssot/ssot.backup-repos.yml` (+excluded_jobs)
- `systemd/generated/tony_dell/backup-heartbeat-watchdog.{service,timer}`
- `docs/ssot/jobs/infrastructure/2026-12-13-backup-alerting-blind-spots.yml` (trail doc)

## Verify

- `ssh tony-dell 'systemctl --user list-timers backup-heartbeat-watchdog.timer'`
- `ssh tony-dell 'journalctl --user -u backup-heartbeat-watchdog.service -n 20'`
- Mirror: next 06:45 run; `tail ~/var/log/restic-gdrive-mirror.log` —
  absent ssh source now shows DIAGNOSIS + `done failed=N`.

## Notes / pre-existing issues

- `tests/ops/test_render_jobs.py::GeneratedTree` fails on this branch
  for UNRELATED committed drift (mn01/idc03/tony_omen dispatch-wt-clean
  units differ; tony_omen missing ada-tg-webhook-watch +
  devin-dispatch-tg-watch units; idc02 gdrive-backup.service differs).
  None touch tony_dell/this card — flagged in trail doc for a
  render-drift sweep.
- Card comms posted with full summary.

lessons:
- `set -u` + `${VAR//,/ }` on an unset env var crashes bash mid-function — always `${VAR:-}` first; a coincidental rc=1 masked it in the first test run, so verify the DIAGNOSIS/log line not just the exit code.
- render-jobs `--install` writes to the RUNNING host's ~/.config/systemd/user — for remote installs ship scripts/render-jobs.py + ssot.jobs.yml to /tmp preserving repo layout and run `--host <key> --ids <csv> --install` over ssh (confirmed working).
- A job's exec path `%h/CascadeProjects/chaba/...` requires the script present in the exec checkout before merge — scp byte-identical copy is safe (git-safe-pull untracked-collision asides it, upstream identical file lands).
- backup-heartbeat-watchdog check ordering matters: freshest-stale must be evaluated before zero-fresh-ok or the "nobody reported" vs "fleet failing" diagnostics collapse into one.
