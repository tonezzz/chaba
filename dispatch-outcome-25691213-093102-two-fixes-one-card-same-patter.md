# Dispatch outcome — backup-resilience-gap-closure (OPS-2259)

Card: `backup-resilience-gap-closure` — two fixes, one card. Worktree:
`dispatch-wt-25691213-093102-two-fixes-one-card-same-patter`, branch
`dispatch/25691213-093102-two-fixes-one-card-same-patter`, commit
`7639430689c` (rebased onto origin/master @ c0b2246dbed; not pushed,
per dispatch rules).

## FIX 1 — watchdog mutual monitoring

`scripts/ops/backup-heartbeat-watchdog.sh` (tony_dell) previously
surfaced failure only via unit-fail -> job-health-sweep -> card. If the
sweep itself died, a watchdog failure was silent — the last
unmonitored link.

Decision (card gave dispatch the choice): **removed
`backup-heartbeat-watchdog` from `excluded_jobs` and gave it a declared
repo entry** `monitor-backup-heartbeat-watchdog` (kind `monitor`,
`stale_after_h: 2`, `age_probe: none`) in
`docs/ssot/ssot.backup-repos.yml`. Rationale: least churn — the standard
ExecStartPost/ExecStopPost drop-in
(`zz-backup-heartbeat.conf`) then reports ok/fail each run with zero
script-side POST code, and backup-freshness-watch picks it up
automatically once declared. The script DOES exclude its own repo id
from the freshness aggregation so self-beats can't mask pipeline
silence. Residual boundary documented in the script header + jobs.yml
note: a simultaneous board-api + sweep loss still leaves watchdog
failure silent (nothing left to report through).

Files: `ssot.backup-repos.yml` (repo entry, `monitor` added to `kind`
doc, `standby` field doc, excluded_jobs reconciliation),
`backup-heartbeat-watchdog.sh` (header + self-exclusion),
`backup-heartbeat-render.py` (+6: skip `standby` repos when planning
drop-ins — they share the producer's unit and would collide),
`ssot.jobs.yml` watchdog note updated.

## FIX 2 — LAN-host gdrive failover

`scripts/ops/fleet-restic-backup.sh` now fails over per-run:

- Reads `RESTIC_FALLBACK_REPOSITORY` + `RESTIC_FALLBACK_REPO_ID` from
  `restic-fleet.env` (declared via `secrets-config.yml` for tony_omen,
  mn01, tony-macbook — secrets flow, never templated).
- If the primary is unreachable after the existing NET_WAIT preflight,
  or `restic backup` exhausts ATTEMPTS mid-run, switches
  `ACTIVE_REPOSITORY` to the fallback, runs `restic init` if
  uninitialized (idempotent — requirement e), retries the full run.
- Logs `SERVED-BY: primary|fallback (<repo>)`; on a fallback run that
  lands snapshots it POSTs the standby repo's heartbeat via
  `backup-heartbeat-report.sh` BEFORE forget, with `src:
  failover-of-<primary>` so a silent permanent failover is visible.
- Env file is never rewritten — failover is per-run, not sticky; next
  run tries primary again.

`ssot.backup-repos.yml` declares 3 failover repos
(`restic-tony-omen-gdrive-failover`, `restic-mn01-gdrive-failover`,
`restic-tony-macbook-gdrive-failover`) with `standby: true` — a new
field the watcher honors with inverted verdicts: silence is healthy,
a fresh beat inside `stale_after_h` is a "failover-in-use" finding
that clears itself. tony-dell is deliberately absent (it is the sdb
TARGET, not a fleet-restic client); remote VPS hosts unchanged
(gdrive already primary).

`restic-gdrive-mirror.sh` g2s legs now include the three failover repos
so snapshots copy back to sdb when the hub returns, with an
empty-src `restic snapshots` probe SKIP guard (verified: `restic check`
+ `copy` pass on empty-but-init'd repos; only missing repos fail).

## Verification

- Sandbox failover run on tony-dell: dead sftp primary -> gdrive
  failover init -> backup -> forget, rc=0, snapshot confirmed in
  `chaba-restic/tony-dell-failover-test` (test repo deleted after).
- Primary-path regression: local-repo run rc=0, `SERVED-BY: primary`.
- All 3 real failover repos `restic init`'d on gdrive with each host's
  fleet password (from tony-dell's per-host `restic-fleet-<host>.env`).
- `backup-heartbeat-render.py --check`: OK, 25 declared repos.
- `backup-freshness-watch.py --no-alert`: standby repos green on
  silence; monitor repo correctly shows no-heartbeat until the drop-in
  is rendered+installed post-merge.
- `pytest tests/board/test_board_api_backup_heartbeat.py`: 6 passed.
- Post-rebase re-verified: bash -n, py ast, render --check, watcher
  --no-alert, pytest — all clean; upstream's freshness-watch
  data-stale verdict and my standby block coexist in `evaluate()`.

## Deploy notes (post-merge, NOT done by this dispatch)

1. `render-jobs.py --host tony_dell --ids backup-heartbeat-watchdog
   --install` on tony-dell so the monitor drop-in goes live (watcher
   will flag `monitor-backup-heartbeat-watchdog` no-heartbeat until
   then — intended).
2. Ansible secrets-converge for tony_omen/mn01/tony-macbook so
   `RESTIC_FALLBACK_*` lands in their `restic-fleet.env` (until then
   the script simply never fails over — primary path unaffected).
3. `restic-gdrive-mirror.env` on tony-dell needs the failover repos in
   its `RESTIC_GDRIVE_*_REPOS` leg lists (converge via the
   restic-gdrive-mirror role).

## Incidents during dispatch

- Session compaction auto-committed WIP as "Compaction summary"
  (bc51e1f0d57) including a `--staged`-scoped SSOT warnings baseline
  that would have un-accepted ~90 known warnings; amended into
  7639430689c with a full `ssot-optimize.mjs` baseline refresh.
- Rebase onto origin/master: the `jobs-union` merge driver resolved
  `restic-restore-drill@tony_dell` "theirs wins" with my branch's stale
  pre-upstream entry — silently reverting ebbc1cf2176's monthly-cadence
  + file-tier-leg jobs.yml change. Spliced upstream's entry back;
  final diff vs origin/master in ssot.jobs.yml is only the watchdog
  note. Worth a card: the union driver picks a side on same-key drift
  without checking which side actually changed the entry.

lessons:
- devin-dispatch session compaction auto-commits the worktree — check `git log`/`git status` after any compaction before assuming your commit is the HEAD you expect; amend rather than recommit.
- ssot-optimize-gate baseline must be refreshed with a FULL `node scripts/ssot-optimize.mjs` run — a staged-scoped run writes a truncated baseline that un-accepts all known warnings.
- The jobs-union merge driver resolves same-key drift as "theirs wins" even when only one side changed the entry — after any rebase, diff ssot.jobs.yml vs the base for entries you did NOT touch.
- ssot.backup-repos.yml bloat threshold is 350 lines; registry growth needs either comment discipline or an explicit baseline refresh (`reports/SSOT_OPTIMIZATION_WARNINGS.json`).
