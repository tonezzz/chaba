# Dispatch outcome — nest-worker-pack-timeout-leaks-classify-44ba9d (OPS-2077)

## What was found

Card spec verified against live state on tony-dell (the bug is fleet-wide —
all 5 hosts run the same transient `takeout-nest-worker.service` while-loop
around `scripts/ada/nest-worker.py --remote gdrive:takeout-nest --once`):

- `run_pack()` ran `subprocess.run(spec['run_sh'], shell=True, timeout=21600)`.
  On TimeoutExpired only the `/bin/sh -c` wrapper died; `tools/classify.py`
  survived as a grandchild, reparented to systemd --user, cwd deleted on the
  next pack retry, still making LiteLLM vision calls. Confirmed live: a legit
  run (sh 85225 → classify.py 85228 ← nest-worker 83429) plus the exact cmdline
  shape the orphans had.
- `classify.py` canonical copy is NOT on master — it lives at
  `gdrive:takeout-nest/tools/classify.py` (fetched fresh per pack claim) and
  repo-side only on unmerged branch `dispatch/20261206-112009` (which is 2
  revisions behind: missing both the 2026-12-06 `_sigterm` handler and this fix).
- `takeout-nest-worker.service` already has `KillMode=control-group` — fix (d)
  needed no change; the gap was the unit never stops during normal operation.

## What changed (commit 00c3069f631, branch dispatch/25691207-201353-…)

- `scripts/ada/nest-worker.py`
  - `run_timed()`: `start_new_session=True` + `_kill_group()` (SIGTERM group,
    90s grace for tools' own TERM cleanup, then SIGKILL) on timeout AND on any
    BaseException (preserves Ctrl-C semantics). Applied to venv create, prep,
    run_sh, venv run.
  - `PackTimeout` → `run_pack` returns False → pack `failed` marker (terminal)
    instead of worker crash + claim stuck 60min + infinite 6h re-burn.
  - `reap_orphans()`: at pass start and before each pack claim — SIGTERM/SIGKILL
    processes whose cwd under WORKDIR is ` (deleted)` or that have no
    `nest-worker.py` ancestor. Plausibility guard requires cmdline to reference
    WORKDIR or 'nest-worker'. Linux-only (`/proc` guard for macOS workers).
- `scripts/ops/nest-worker-gc.py`: report gains `orphaned_procs` (deleted-cwd
  pids under cache root); `is_live` semantics unchanged.
- `gdrive:takeout-nest/tools/classify.py` patched LIVE (verified byte-identical
  after upload; rollback `tools/classify.py.bak-20261207`): `PR_SET_PDEATHSIG`
  + `getppid()!=_ORIG_PPID` watchdog (exit 3), heartbeat every 50 files or 120s
  with img/s rate, album+hits copies via `rc_stream` (inherited stderr → rclone
  stats reach journal; child killed on any exception), per-retry logging.
- Repo artifacts: `docs/kb/patches/classify-20261207.py` (full file),
  `classify-orphan-watchdog-20261207.patch`, job trail
  `docs/ssot/jobs/ops/2026-12-07-nest-worker-orphan-leak.yml`.
- Tests: `tests/ada/test_nest_worker_orphans.py` — 5 tests, all pass;
  `test_nest_worker_scan.py` 8/8 pass; reaper dry-run vs live procs spares the
  legit classify.py.

## Deploy path

- nest-worker.py reaches hosts via chaba-repo-sync (~15–60min post-merge).
- classify.py is already live on Drive — next pack claim on any host fetches it.

## Debt flagged on card

- `tools/classify.py` repo copy (pending merge) needs re-sync from
  `docs/kb/patches/classify-20261207.py`.
- `tools/bundle-build.py` has zero signal handlers — same orphan exposure;
  group-kill covers it, watchdog port is cheap follow-up.

lessons:
- `subprocess.run(timeout=)` + `shell=True` orphans grandchildren — always
  `start_new_session` + `killpg`, and kill the GROUP (pgid==child pid), not
  just wait on the direct child (it can exit while grandchildren clean up).
- Orphan detection that works: `/proc/pid/cwd` ending in ` (deleted)` is the
  precise signature — a retry's rmtree marks old-inode cwds while the new
  legit run's same-path cwd stays clean.
- "Live process" ≠ "legit process": GC gates must distinguish orphans
  (reparented, dead spawner) from workers or they protect the leak forever.
- Pack tools fetched per-run from `gdrive:<root>/tools/` are single-point
  patches — check whether the repo copy exists on master before assuming
  it does (this one lived only on an unmerged dispatch branch).
