# Dispatch outcome — timer-health-converge-service-blindspot (AUD-1782)

## What changed

`ansible/playbooks/timer-health-converge.yml` had two defects matching the
card evidence:

1. **Service blind spot** — the probe ran
   `systemctl list-units --type=timer --state=failed` in system scope only.
   Timer-triggered job failures land on the `.service` unit (the `.timer`
   stays active), and user-scope units were never probed — so idc02/idc03
   failures (mddb-embed fallout, kanban-commit, embed-lane-banks) were
   invisible to the converge loop.
2. **Check-mode blind spot** — every probe used `shell` with no
   `check_mode: false`, so `--check --diff` produced 9 skipped tasks × 7
   hosts and zero data.

### Playbook rewrite (`ansible/playbooks/timer-health-converge.yml`)

- Probe `systemctl list-units --state=failed` (no `--type` filter) in BOTH
  system scope and user scope (`XDG_RUNTIME_DIR=/run/user/<uid> systemctl
  --user`), filtering to `.service`/`.timer` names and emitting JSON
  `{scope,name,uid,unit_file_state}` entries.
- Both probe tasks set `check_mode: false`; restart tasks, re-probe, and
  the post-remediation fail task are gated on `not ansible_check_mode`.
  `--check --diff` now reports the real would-restart set.
- Filters: masked / masked-runtime / transient unit-file states;
  `converge_ignore_re: '^(devin-task-|run-|app-|session-)'` keeps transient
  Devin-task units out; `host_skip_unit_re` is built per host from
  `ssot.audit.hosts.yml` (`known_failed`, `expected_absent`, and
  expected_services with inactive/absent state) via the shared
  `tasks/ssot-host-context.yml` loader — acknowledged failures no longer
  churn nightly.
- `fleet_timer_re` renamed `fleet_unit_re`; restarts split into
  user-scope (`systemctl --user restart`, no become) and system-scope
  (`systemctl restart`, `become: true`).

### Supporting updates

- `docs/ssot/infrastructure/ssot.jobs.yml` — timer-health-converge entry
  renamed to "failed fleet units -> restart", note documents the new
  policy (AUD-1782).
- `docs/ssot/infrastructure/ssot.audit.hosts.yml` — timer note updated to
  "failed fleet units".
- `systemd/generated/tony_dell/timer-health-converge.{service,timer}` —
  regenerated via `render-jobs.py` (Description strings only).
- `tests/ops/test_timer_health_converge.py` — NEW, 41 static contract
  tests (probe shape, check_mode flags, scope split, exclusion wiring).
- `docs/ssot/jobs/infrastructure/2026-12-05-timer-health-converge-service-blindspot.yml`
  — job record with root cause, verification, rollback, follow-ups.

## Result

Committed on `dispatch/20261205-161325-evidence-ansible-playbook-play` as
`6c2c1e6be83` (not pushed, per dispatch rules). Verified locally:

- `python3 -m unittest tests.ops.test_timer_health_converge
  tests.ops.test_render_jobs` — 41 tests OK (pytest absent on mn01).
- `yaml.safe_load` clean on all edited YAML; `git diff --check` clean;
  pre-commit SSOT validation passed.
- `render-jobs.py --check` OK (332 jobs); `--host tony_dell --ids
  timer-health-converge` regenerated both unit files.
- Embedded probe script run directly on mn01 returned valid JSON (2 failed
  units: `dailyaidecheck.service` system-scope static,
  `update-notifier-crash.service` user-scope static — both correctly
  out-of-scope for restart).
- **Not run:** `ansible-playbook` is not installed on mn01, so a live
  `--check --diff` could not be executed here. Post-merge on tony-dell:
  `scripts/ansible-run.sh playbooks/timer-health-converge.yml --check
  --diff` (optionally `--limit idc03,idc02` first). The rendered units pick
  up the new playbook via repo-sync automatically — no `--install` needed.

## How to verify

1. Merge dispatch branch; let `chaba-repo-sync.timer` refresh the exec
   checkout on tony-dell.
2. `cd ~/CascadeProjects/chaba && scripts/ansible-run.sh
   playbooks/timer-health-converge.yml --check --diff --limit idc03` —
   expect real probe/debug output instead of skipped shell tasks, and a
   `would restart` set reflecting actual failed units minus
   known_failed/masked/transient exclusions.
3. Compare against `systemctl --user list-units --state=failed` on the
   target host — the playbook's in-scope list should be a subset.

lessons:
- ansible `shell`/`command` probes need `check_mode: false` or every registered var is empty under `--check` — the empty "9 skipped x 7 hosts" dry run was this, not a connectivity failure.
- `systemctl list-units --state=failed` without `--type` is required to see job `.service` failures; `.timer` units stay active when their service fails.
- User-scope units need `XDG_RUNTIME_DIR=/run/user/<uid> systemctl --user` over SSH and a separate `become`-less restart path.
- Before auto-restarting failed units, intersect against `ssot.audit.hosts.yml` known_failed/expected_absent/inactive or acknowledged failures churn every night.
- `fleet_unit_re`-style keyword regexes miss units outside the keyword list (e.g. opencode-models-sync, runner-agent) — converge scope is bounded by the same regexes as audit fleet_sys_re; extending coverage is a separate card.
