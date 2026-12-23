# Dispatch outcome — jobrun-regress-ansible-audit-board-idc02

## Verdict: fixed — root cause was phase-1 `jobs-render-drift` fleet/repo drift, not a job bug

`ansible-audit-board` @ idc02 failed 3 consecutive daily runs (rc=1) inside
`scripts/ops/ansible-audit-board.sh` phase-1 (`scripts/ops/jobs-render-drift.py`).
Phase-0 inventory parity and the 8 audit playbooks were already clean.

### Root causes found (16 gate FAILs total)

**Repo side** (committed `systemd/generated/` + `docs/ssot/generated/` vs
fresh render from `ssot.jobs.yml`):
- `e8dd8fc` (ops-2222 factor paper) was committed on a stale base and silently
  reverted `3d22ceb`'s `ssot.jobs.yml` hunk (`--mtf-log` + `oos-mtf-g0` on
  `set-paper-trade`) — while the generated units, catalog, and the installed
  tony_dell unit all kept the new ExecStart. Restored the manifest hunk.
- `c7dbb408`/`e8dd8fc` declared `set-stock-screen` + `set-factor-paper` jobs
  but never ran the renderer — committed the missing generated units.
- `fleet-restic-backup` was renamed without re-render (idc02/idc03 stale);
  `jobs.tony_dell.yml` catalog regenerated.

**Host side** (installed `~/.config/systemd/user` bytes vs render):
- tony_dell `gold-watch.timer`, `gold-tg-report.{service,timer}`,
  `gold-report-watchdog.timer` still carried pre-`a2c39e79aeb` bytes —
  reinstalled via shipped `render-jobs.py --install`.
- tony_dell `set-factor-paper`/`set-stock-screen` timers enabled (unit files
  were already present).
- macbook `superseded-branch-audit.service` reinstalled (missing ExecStopPost
  job-emit line).
- (Earlier same-day session had already removed idc02 orphan units
  `ansible-repo-sync-audit` + `ansible-converge` and reinstalled the
  `superseded-branch-audit` ExecStopPost line on 6 hosts.)

## What changed (2 commits on `dispatch/20261212-195820-job-run-regression-ansible-aud`)

- `514204b389e` — manifest hunk restore + rendered units (4 new tony_dell
  files, 4 refreshed idc02/idc03 fleet-restic-backup files) + catalog.
- `a5ba2553e95` — job trail `docs/ssot/jobs/infrastructure/2026-12-12-ansible-audit-board-jobs-render-drift-repair.yml`.

## Verification

- `jobs-render-drift.py --repo-only`: **0 fail** (was failing).
- `jobs-render-drift.py` full run incl. ssh host probes: **1 ok, 66 warn,
  0 fail** — all warns are tolerated classes (declared-unit-missing gated by
  audit-fleet-services; idc01 unreachable).
- `ssot-inventory-parity.py`: 0 fail. `managed-coverage.py`: 0 fail.
- End-to-end note: the job runs from `~/CascadeProjects/chaba` on idc02,
  which picks up the fix only after merge to master + `chaba-repo-sync`
  (15-min cadence). Next scheduled run 06:30 +07 should be green; the card
  auto-closes on green.

## How to verify

- `ssh idc02 'cd ~/CascadeProjects/chaba && python3 scripts/ops/jobs-render-drift.py'` → 0 fail.
- `systemctl --user list-timers ansible-audit-board.timer` on idc02; check
  `journalctl --user -u ansible-audit-board.service` after the 06:30 run.

lessons:
- jobs-render-drift FAILs split cleanly into repo-side (committed generated/ vs manifest render) and host-side (installed unit bytes vs render) — run `--repo-only` first to bisect before touching hosts.
- Dispatch worktrees sharing a host can hold another session's uncommitted ssot.jobs.yml edits; a stale-base sibling commit (e8dd8fc) clobbered a manifest hunk that only existed uncommitted — check `git diff` before assuming the worktree is clean, and prefer committing a verified restore over leaving drift for the daily gate.
- Declaring a job in ssot.jobs.yml without running render-jobs.py + committing systemd/generated/ leaves the drift gate red — new-job commits must include rendered units (c7dbb408/e8dd8fc didn't).
- Remote unit install that worked: scp scripts/render-jobs.py + ssot.jobs.yml to /tmp/render-jobs/{scripts,docs/ssot/infrastructure}/ then `--host <key> --ids <csv> --install` — `--ids` still enables the jobs' timers.
- The job's exec checkout (~/CascadeProjects/chaba) lags origin/master between repo-sync ticks — verify fixes from the dispatch worktree, not the job checkout.
