# Dispatch outcome — vi-scoreboard-weekly-job (OPS-2550)

## What changed

Wired the `vi-scoreboard-weekly` candidate job from
`docs/ssot/jobs/trading/2026-12-15-vi-scoreboard.yml` `job_proposal`
(report §5) into a real scheduled job. One commit on the dispatch
branch: `9bef5967a1b`.

- `scripts/vi-scoreboard-commit.sh` (new) — faithful twin of
  `vi-paper-commit.sh` / `vi-us-paper-commit.sh`: pathspec-scoped
  `git add docs/reports/vi-scoreboard-*`, `CHABA_ROLE_COMMIT_OK=1`
  exec-role escape, push via `git-safe-push.sh`. No-op exit 0 when
  nothing changed (verified locally).
- `docs/ssot/infrastructure/ssot.jobs.yml` — new job
  `vi-scoreboard-weekly`: host `tony_dell`, `dispatch: systemd`,
  `emit_run: true`, `on_calendar: 'Sun *-*-* 08:00:00 Asia/Bangkok'`,
  `persistent: true`, `timeout: 10m`, `cwd` + two-step `exec`
  (`vi-scoreboard.py` then `vi-scoreboard-commit.sh`), and
  `condition_path` on BOTH ExecStart scripts.
- `systemd/generated/tony_dell/vi-scoreboard-weekly.{service,timer}`
  (rendered + committed — the file_exists done-when evidence) and
  `docs/ssot/generated/jobs.tony_dell.yml` regenerated via
  `render-jobs-catalog.py`.
- `docs/ssot/jobs/trading/2026-12-15-vi-scoreboard-weekly.yml` (new
  runbook) and status updates in `2026-12-15-vi-scoreboard.yml`
  (`job_proposal:` NOT wired -> WIRED) and `scripts/vi-scoreboard.py`
  §5 ("Job proposal (optional, not wired)" -> "Scheduling / wired").
- Drive-by drift fix: `portfolio-pulse` was declared in ssot.jobs.yml
  by an earlier dispatch but its rendered units + catalog entry were
  never committed — the render pass picked them up
  (`systemd/generated/tony_dell/portfolio-pulse.{service,timer}` +
  catalog lines), which jobs-render-drift.py would otherwise FAIL on.

## Schedule rationale

Sunday 08:00 Asia/Bangkok — after every producer the scoreboard
consumes: `vi-us-paper-refresh` (Sun 06:30, 60m timeout → worst
07:30), `vi-paper-monitor` (Sun 06:00, 15m), daily 07:45
`trading-shadow-alerts` (10m timeout → worst 07:55 — the proposal's
"after the 07:45 run" anchor), and clear of the Sun 09:00
set-factsheet-harvest. RandomizedDelaySec=5min still lands ~08:05.

## Install + verification evidence (tony-dell, ssh alias `tony-dell`)

- Install: scp'd `scripts/render-jobs.py` + `ssot.jobs.yml` to
  `/tmp/render-jobs/{scripts,docs/ssot/infrastructure}/`, then
  `python3 /tmp/render-jobs/scripts/render-jobs.py --host tony_dell
  --ids vi-scoreboard-weekly --install` → wrote
  `~/.config/systemd/user/vi-scoreboard-weekly.{service,timer}`,
  daemon-reload, `enable --now` → symlink in
  `timers.target.wants/`.
- `systemctl --user list-timers`: **enabled + active**, next fire
  **Sun 2026-12-20 08:03:36 +07** (4 days out).
- Condition-skip verified live: `systemctl --user start
  vi-scoreboard-weekly.service` → rc=0, unit skipped with
  `Result=success`, journal shows "skipped, unmet condition check
  ConditionPathExists=.../vi-scoreboard-commit.sh" — exactly the
  designed behavior until the commit script lands.
- Producer verified on the tony-dell exec checkout:
  `python3 scripts/vi-scoreboard.py --out-dir /tmp/vi-scoreboard-verify`
  → rc=0, wrote `vi-scoreboard-2026-12-15.{json,md}`, headline "1 of
  11 forward-tracked variants ahead of their benchmark; oldest
  forward window = 42d" — identical to the committed report, so all
  data sources (`~/set-eval/paper`, `~/gold-eval/paper`,
  `docs/reports` ledgers, `vi-paper.py` import) resolve on-host.
- `render-jobs.py --check`: OK 505 jobs, 8 hosts. SSOT pre-commit
  validation passed (warnings are pre-existing file-wide noise).

## First-run status (documented reason, per job-card done-when)

No scheduled run has fired yet — by design. `vi-scoreboard-commit.sh`
is not on tony-dell's exec checkout until this branch merges and
`chaba-repo-sync` pulls it (15-min cadence on tony-dell); the
`condition_path` makes the unit skip cleanly rather than fail.
First real fire: **Sun 2026-12-20 ~08:00–08:05 +07**, which lands a
`docs/reports/vi-scoreboard-2026-12-20.{md,json}` pair committed +
pushed by ExecStart[1]. The manual producer run above is the
rc=0 evidence for the script half; the commit half is a byte-twin
of four already-working scripts.

## How to verify

- `git show 9bef5967a1b --stat` — the 10-file change set.
- `ssh tony-dell 'systemctl --user list-timers vi-scoreboard-weekly.timer'`
  → active, next Sun 08:0x.
- After merge + repo-sync: `ssh tony-dell 'ls
  ~/CascadeProjects/chaba/scripts/vi-scoreboard-commit.sh'` exists →
  condition passes; next Sunday run commits
  `docs/reports/vi-scoreboard-<date>.{md,json}` to origin.
- `python3 scripts/render-jobs.py --check` and
  `scripts/ops/jobs-render-drift.py` stay green (generated units +
  catalog committed; installed unit bytes == render output).

## Notes for reviewer

- The card YAML carries no `auto_done_when`/`pipeline: ci` — install
  evidence is in this outcome + card comms: committed
  `systemd/generated/tony_dell/vi-scoreboard-weekly.timer`, timer
  `enabled`/`active` on tony-dell, producer rc=0 verified, first
  scheduled fire documented (2026-12-20, gated only by post-merge
  repo-sync of the commit script).
- tony-dell exec checkout had pre-existing dirty files
  (`experiments/gold-thb-usd-causality/data/{SEAM.md,predictions.csv}`)
  — untouched; the pathspec commit can never sweep them.

lessons:
- condition_path on a LIST of ExecStart scripts skips the whole oneshot cleanly (Result=success, no emit) — the right guard when only the commit-twin script is pending merge; verified live via `systemctl --user start` on tony-dell.
- render-jobs.py --host <key> (no --ids) rewrites ALL of a host's generated units — a job declared in ssot.jobs.yml but never rendered (portfolio-pulse) surfaces as new untracked files; always `git status` after render and commit the drift fix with your change.
- docs/ssot/generated/jobs.<host>.yml must be regenerated via scripts/render-jobs-catalog.py on every ssot.jobs.yml edit or jobs-render-drift.py FAILs — render-jobs.py alone does not update it.
- vi-scoreboard.py degrades honestly on hosts missing ~/set-eval|gold-eval/paper (warn + skip, rc=0) — safe to smoke-test with --out-dir on any host, but only tony-dell has the full source set.
