# Dispatch outcome — backup-freshness-heartbeat (PUSH MODEL)

## What changed

Push-model backup freshness heartbeat, built end-to-end in this worktree
(no commits, no push, no deploy — build-only per dispatch rules):

- **board-api** (`scripts/board/board-api.py`): new `POST /backup-heartbeat`
  `{repo, ok?, age_h?, host?, unit?, src?}` + `GET /backup-heartbeat`.
  Latest-per-repo state stored off-repo at
  `~/.local/state/board-api-backup-hb/heartbeats.json` under its own flock
  `/tmp/board-api-backup-hb.lock` (mirrors the `/ready` pattern) — heartbeat
  writes never take the card flock or re-render. Repo slug validated,
  500-repo cap, `at` = server receipt time.
- **Declared set** (`docs/ssot/ssot.backup-repos.yml`, new): 19 expected
  repos across sdb/mddb/secrets/vault/gdrive tiers + per-repo
  unit/host/age_glob/restic metadata; 3 non-producer jobs explicitly excluded.
- **Producer leg**: `scripts/backup-heartbeat-render.py` renders per-host
  `zz-backup-heartbeat.conf` systemd drop-ins (ExecStartPost success+age,
  ExecStopPost failure guarded by `$SERVICE_RESULT`);
  `scripts/ops/backup-heartbeat-report.sh` is the curl helper (success via
  `--glob`/`--restic` age detection, `--fail` leg) targeting board-api.
- **Watcher** (`scripts/ops/backup-freshness-watch.py` + ssot.jobs.yml entry
  `backup-freshness-watch`, idc03, every 30min, rendered units committed
  under `systemd/generated/idc03/`): flags stale >26h, no-heartbeat (dead
  producer), reported-failure, and undeclared-heartbeat-repo; alerts via
  board-api /comment on `backup-auto-freshness` + /inbox; exit 1 when
  board-api unreachable.
- **Ansible** (`ansible/playbooks/backup-heartbeat-converge.yml`, new):
  read-only `--check` preflight by default; `-e backup_heartbeat_apply=true`
  gates apply; ensures drop-ins on all declared backup units fleet-wide.
- **converge-check.py**: 6 CONVERGES entries (all repo hosts except con01);
  `.d/` paths trip MANUAL_PATTERNS → digest-only posture.
- **Tests** (`tests/board/test_board_api_backup_heartbeat.py`, new): 6 tests
  covering validation, latest-wins, field truncation, and a real HTTP
  POST→GET roundtrip — all pass.
- **Trail**: `docs/ssot/jobs/infrastructure/2026-12-12-backup-freshness-heartbeat.yml`.

## Result / verification

- `python3 -m unittest tests.board.test_board_api_backup_heartbeat` — 6/6 OK.
- `py_compile` clean on all touched scripts; `bash -n` clean on the helper.
- YAML lint clean on ssot.backup-repos.yml, ssot.jobs.yml, converge playbook.
- `render-jobs.py --check`: OK 464 jobs, 8 hosts; catalogs + generated units
  regenerated (`docs/ssot/generated/jobs.*.yml`, `systemd/generated/idc03/`).
- Watcher exercised against a stub board-api: all 19 declared repos flagged
  no-heartbeat, stale/reported-failure/undeclared-repo paths all fire
  correctly; unreachable board-api exits 1.
- Card comms posted to `backup-freshness-heartbeat`.

## Not done live (by design)

Dispatch is build-only: board-api on idc03 still runs the old code, no
units installed, no playbook applied. DONE-WHEN live check (kill a backup
timer → alert <90min) requires post-merge: deploy board-api, run
`backup-heartbeat-converge.yml` apply fleet-wide, install the idc03 watcher
unit via `render-jobs.py --host idc03 --ids backup-freshness-watch --install`.
gdrive-backup-idc02 is declared but depends on SYS-2208.

lessons:
- The `write`/`read`/`edit` file tools intermittently resolved paths to a stale sibling worktree (`dispatch-wt-20261005-...`) this session — verify `git status` paths after writes and fall back to shell heredocs when a write lands outside the worktree.
- board-api off-repo state endpoints (`/ready` precedent) are the right pattern for high-frequency non-card writes — own state dir + own flock, zero card-lock contention.
- systemd drop-in `.d/` paths automatically stay digest-only in converge-check via MANUAL_PATTERNS — no DIGEST_ONLY_PLAYBOOKS entry needed for copy-only converge playbooks.
- Watcher jobs that must distinguish "never ran" vs "ran and failed" need the producer to push an explicit failure heartbeat (ExecStopPost + $SERVICE_RESULT guard), not just success posts.
