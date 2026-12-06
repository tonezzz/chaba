# jobs-render-live-unit-drift-remediation — live unit drift fix (2026-12-05)

Card: jobs-render-live-unit-drift-remediation (dispatch
20261205-155047, host tony-dell). Parent gate evidence:
docs/ssot/jobs/infrastructure/2026-12-05-jobs-render-drift-gate.yml.

## Result

`python3 scripts/ops/jobs-render-drift.py`: **27 FAIL -> 2 FAIL**
(2 remaining are the pending Tony decision below; 74 WARN are the
pre-existing declared-but-not-installed class owned by
audit-fleet-services).

### Repo side (commit d46c56fc1b4 on the dispatch branch)

- `devin-taskdir-prune` x5 host entries gained
  `condition_path: '%h/CascadeProjects/chaba/scripts/devin/taskdir-prune.py'`
  — the hand-installed units on tony_dell/tony_omen/mn01/macbook carried
  the guard since the ad-hoc fleet era; condition_path: support only
  landed in render-jobs.py today (973ac02a459), so the 2026-12-03 codify
  could not mirror it. New render byte-matches all four live units
  (verified by diff). idc03's installed unit lacked the guard —
  converged via selective install.
- `devin-summaries-sync` (tony_omen): codified the live throttle
  `--max-writes 5 --write-delay 2` (present since 2026-11-25, bounds
  MDDB write bursts; undeclared until the gate flagged it). Render now
  byte-matches the live unit.
- Re-rendered `docs/ssot/generated/jobs.*.yml` — stale since
  973ac02a459 (batch-2 follow-up added hotmail-mail-watch + normalized
  opencode-models-verify on_calendar without re-running the cataloger;
  6 catalog FAILs) — and `systemd/generated/` for the two job changes.

### Host side (render-jobs.py --manifest <shipped> --host <h> --ids <ids> --install)

Payload shipped to /tmp/drift-remediation on each host (dispatch
worktree is not pulled there — same pattern as batch-2 follow-up).

- **idc03**: removed orphan `chaba-jobs.{service,timer}` (dispatcher
  fully migrated — zero dispatch:dispatcher jobs; units were
  disabled/inactive, files only) + daemon-reload. Selective install of
  `devin-taskdir-prune` (gained ConditionPathExists in render).
- **tony_omen**: `devin-cli-summaries-prune.timer` was ENABLED+ACTIVE
  (weekly Sun 06:00, last ran 12-04 deleting 1599 summaries) —
  `disable --now` then removed all 4 orphan files
  (devin-cli-summaries-prune.{service,timer}, flood-alert.{service,timer})
  + daemon-reload. Selective install of `opencode-models-verify`.
- **tony_dell**: selective install `ansible-converge-check` (name gained
  ", advisory consultant lane") + `opencode-models-verify`.
- **con01**: selective install `chaba-system-report` (ExecStart host
  loop gained kk-mac), `jev-bench` (hourly->daily rename),
  `opencode-models-verify`.
- **mn01, macbook**: no host mutation — manifest condition_path makes
  render byte-match the already-correct live units.

## Findings worth keeping

- **Ghost timers**: opencode-models-verify.timer was loaded+firing on
  tony_dell/tony-omen/con01 since 07:39 with NO unit file on disk —
  the drift gate's file-presence probe reported WARN "not installed"
  while systemd ran the in-memory unit hourly. File absence != unit
  inactive; the WARN class can mask live ghosts. My --ids installs only
  persisted the rendered files — zero behavior change there.
- **Untracked work on omen**: `scripts/devin/cli-summaries-prune.py`
  exists ONLY as an untracked file on tony-omen's exec checkout (dated
  12-04, never committed anywhere — `git log --all` empty). The orphan
  units I removed were its only trigger. Script left on disk; if the
  weekly prune is wanted it needs a proper codify card (script + job).
- **idc02/idc03 opencode-models-verify.timer**: dead since deploy —
  installed OnCalendar `*:*:MM:00` is unparseable (manifest fixed to
  `*-*-* *:MM:00` in 973ac02a459 but never installed there). Reviving
  starts hourly probe-all-routes incl. model auto-toggle on the two
  public VPS — board request raised on the card, awaiting Tony.
- noul-gate endpoint (idc02:8777) timed out — fail-open per skill;
  mutations were rendered-artifact converges, fully reversible.

## Verify

```
python3 scripts/ops/jobs-render-drift.py
# expect: 2 FAIL (idc02+idc03 opencode-models-verify.timer — pending
# Tony's revive decision), ~74 WARN (pre-existing missing-unit class)
```

Per-host: `systemctl --user list-timers <job>.timer` shows sane next
elapse; `systemctl --user cat <unit>` matches systemd/generated/<host>/.

## Rollback

- Orphan removals: re-render from any manifest state that declares the
  job, or restore from git if the units were ever committed.
- Unit installs: previous bytes are regenerable by checking out the
  prior manifest and re-running --ids --install.
