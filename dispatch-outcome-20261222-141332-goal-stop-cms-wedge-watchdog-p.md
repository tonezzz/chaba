# Dispatch outcome — mddb-wedge-watchdog-canary-io-false-positive

## What changed

Picked **option (a): operator-declared maintenance kill-switch file** —
`~/.local/state/mddb-ops-maintenance/active` (env
`MDDB_CMS_MAINTENANCE_FLAG`). While the flag exists and is younger than
`MDDB_CMS_MAINTENANCE_FLAG_MAX_AGE_S` (default 6h), the watchdog
suppresses alert/restart/milestone actions exactly like the existing
WARMUP path: probe failures still count toward `consecutive_failures`,
so the first failing run after the flag clears restarts immediately if
the service is genuinely wedged — zero added detection latency for
undeclared wedges. A stale flag (>6h) is ignored so a forgotten flag
cannot suppress forever. One deduped `MAINTENANCE SUPPRESSION` comment
per episode keeps the audit trail on `mddb-cms-wedge-alert`;
queue-saturation alerts stay observational.

**Why not (b)/(c):** the 2026-12-22 12:18 REAL wedge (search
concurrency saturated, one /v1/add handler 2m20s) is indistinguishable
from planned-IO stall by `/proc/pressure/io`, loadavg, or embed-queue
depth (the false positive ran at queue 677-694, below the 3000 alert
threshold, but the 12:18 wedge wasn't a queue event at all). Any
heuristic gate reintroduces the same ambiguity and risks delaying
detection of the exact wedge class the watchdog exists for.

## Files

- `scripts/mddb/cms-wedge-watchdog.py` — `maintenance_active()`,
  suppression wiring in `main()`, `--check` fields, docstring.
- `ansible/playbooks/mddb-ops-maintenance.yml` — compact lane now
  creates the flag at start and clears it in block `always:` **only if
  this run created it** (a pre-existing flag = another op's window is
  left alone). Covers the intentional mddb-cms service-down window,
  where conn-refused probes would otherwise read as a hard wedge and
  the watchdog would restart the bank mid-`compact-db`.
- `docs/ssot/infrastructure/ssot.jobs.yml` — job note updated.
- `tests/mddb/test_cms_wedge_watchdog.py` — new, 7 tests.
- `docs/ssot/jobs/mddb/2026-12-22-wedge-watchdog-maintenance-flag.yml` —
  decision/runbook trail.

## Result / verification

- `pytest tests/mddb/test_cms_wedge-watchdog.py` — **7 passed**:
  simulated IO stall (dead-port probes, failures pre-seeded past
  RESTART_AFTER) with flag → failures counted, `episode_restarts`
  stays 0, no restart; identical run without flag → restart attempted
  (`episode_restarts=1`, unchanged behavior); stale flag → restart
  still fires; local HTTP stub ok-run → failures reset, no restart.
- `ansible-playbook --syntax-check` clean; pre-commit SSOT validation
  passed; commit `691a3bc` on `dispatch/20261222-141332-...`.
- Deploy: merge → idc03 `chaba-repo-sync` picks up the script on the
  watchdog's next 2-min tick (exec is `%h/CascadeProjects/chaba/...`,
  no unit change). Playbook change applies on next
  `ansible-run.sh playbooks/mddb-ops-maintenance.yml --tags compact`.
- Post-merge live check: `--check` shows `maintenance_flag`; touching
  the flag should print `MAINTENANCE — ... alert/restart suppressed`
  in the watchdog journal.

Manual heavy-IO ops (fts-reindex, ad-hoc reindex) must `touch` the flag
for the window and `rm` after — documented in the script docstring,
ssot.jobs note, playbook comments, and the job doc.

spec_coverage:
  - item: "stop cms-wedge-watchdog.py restarting mddb-cms on planned heavy IO/maintenance probe failures"
    status: done
    note: "maintenance flag suppresses alert/restart/milestone; tests prove no restart under simulated stall"
  - item: "evaluate options (a)/(b)/(c), pick one (decision-assist)"
    status: done
    note: "chose (a); rejection rationale for (b)/(c) in job doc + commit message"
  - item: "must not delay detection of real wedge class (12-15 write storm, 12-22 12:18 episode)"
    status: done
    note: "flag is opt-in only; undeclared wedges follow unchanged path — control test shows restart fires"
  - item: "files: cms-wedge-watchdog.py, ssot.jobs.yml note, tests if a test file exists"
    status: done
    note: "all three touched; no prior watchdog test existed so tests/mddb/test_cms_wedge_watchdog.py created"
  - item: "dry-run/unit test showing suppression during simulated IO stall and unchanged behavior otherwise"
    status: done
    note: "7 tests: flag suppression, no-flag control restart, stale-flag, ok-path reset"
  - item: "deploy = merge -> idc03 repo-sync picks up script (no unit change needed)"
    status: done
    note: "script-only change to the job's exec path; playbook var/tasks are ansible-side, applied on next playbook run"

lessons:
  - "cms-wedge-watchdog env-var constants bind at import — tests must exec the script fresh per scenario via importlib.spec_from_file_location, not import once and monkeypatch."
  - "The compact lane stops mddb-cms.service entirely — conn-refused probes read as a HARD wedge (worse than IO stall); the maintenance flag must cover service-down windows too, which the playbook now does itself."
  - "Ansible block `always:` + `is changed` on the create-task result is a clean 'remove only what we created' pattern for shared kill-switch files."
  - "ansible-lint in pre-commit hit its 20s budget (non-blocking warning) — run 'cd ansible && ansible-lint' manually before pushing playbook changes."
