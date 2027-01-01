# Dispatch outcome — mddb-compact-lane-drain-gate-prune-old-docs-gap

## What changed

`ansible/playbooks/mddb-ops-maintenance.yml` — compact lane pre-flight
gate "host-logs drain not running" widened. The ps/awk match now trips
on `host-logs-drain.py` (unchanged) OR `prune-old-docs.py` with any args,
and the interpreter match was loosened from `^python3` to `/python/` so
absolute-path argv[0] (`/usr/bin/python3 ...`) is caught too. Playbook
header gate list and the gate-eval skip message updated to match.

Deliberate scope choice: spec asked for "prune-old-docs.py with host-logs
in args"; I matched ALL prune-old-docs.py invocations because the script
sweeps every bank via env-routed bases (OPS_MDB/MDDB/CMS_URL) — a
`--only ada-ha-*` or unfiltered manual run is equally hazardous to a
compacting bank, and the systemd unit is already covered by the
is-active gate, so the ps match only adds coverage for nohup'd/manual
runs. False-positive direction is safe (skip-with-reason, never fail).

## Result

Commit `1964d40f59e` on `dispatch/20261225-001803-found-during-ops-mddb-ops-host`
(playbook + job trail `docs/ssot/jobs/mddb/2026-12-25-compact-drain-gate-prune-old-docs.yml`).
Not pushed per dispatch rules — merge-sweep lands it.

## Verification

- awk match matrix on simulated `ps -eo pid=,stat=,args=` rows:
  `python3 scripts/ada/prune-old-docs.py --only host-logs --budget-seconds 0` MATCH;
  `/usr/bin/python3 .../host-logs-drain.py delete ...` MATCH;
  `python3 scripts/foo.py` NO; T-state prune-old-docs NO;
  `python3 -m http.server` NO. Negative case exits 1 (gate passes).
- `yaml.safe_load` on the playbook: parses clean.
- ansible-playbook not installed on mn01 and the dispatch guard blocks
  ansible runs without --check anyway — no syntax-check possible. First
  real exercise is the next compact run on idc03; worst case is a
  spurious "host-logs drain running" skip, which is the safe direction.

## How to verify after merge

On idc03: `pgrep -af 'prune-old-docs.py'` while a drain runs, then a
`--check`-mode or real `--tags compact` run should report
`SKIP compaction: ... host-logs drain running — <pid line>`.

spec_coverage:
  - item: "Widen the compact drain-gate regex to also match prune-old-docs.py with host-logs in args (gate widening preferred over header doc)"
    status: done
    note: "ansible/playbooks/mddb-ops-maintenance.yml gate awk now matches host-logs-drain.py OR prune-old-docs.py (all args — superset of the spec's host-logs-only ask, justified in playbook comment); commit 1964d40f59e"

lessons:
  - "prune-old-docs.py is multi-bank (env-routed OPS_MDB/MDDB/CMS_URL) — matching only '--only host-logs' would still miss drains on other collections/banks; match the script name."
  - "ps args= argv[0] can be an absolute path (/usr/bin/python3) — /^python3/ misses it; use /python/."
