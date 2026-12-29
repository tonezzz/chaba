# Dispatch outcome — fleet-status-data-quality (attempt 2)

Card: `fleet-status-data-quality` — four small fixes from the
2026-12-18 status assessment (items D–G).
Branch: `dispatch/20261229-235222-four-small-fixes-from-the-2026`,
commit `fc9a0945fce` (17 files, +454/−83). Trail doc:
`docs/ssot/jobs/ops/2026-12-29-fleet-status-data-quality.yml`.

Attempt 1 produced zero commits; this run lands the full deliverable.

## What changed

**D — mcp-health freshness** (`mcp-servers/mcp-health/server.js`):
added `STATUS_STALE_MS` (24h) + `freshnessOf()`/`effectiveStatus()`.
All latest-row read paths — `get_health_status`,
`get_health_summary` (new `last_check_stale`/`last_check_age_hours`),
`analyze_dependencies`, `get_troubleshooting_info` — now report a
stored verdict older than 24h as `status:"unknown"` with the stored
value preserved in `last_status` plus `stale`/`age_hours`.
`check_health` already stamps `timestamp` via
`DEFAULT CURRENT_TIMESTAMP` and re-probes live — unchanged. Verified
`node --check` (via idc03 node v18; con01 has no node).

**E — Postgres check** (`ssot.health.home.datastore.yml`,
`ssot.health.mobile.yml`): the disable note's premise ("mcp-health has
no remote podman check") was stale — `checkContainerService` supports
`host:` via `execOnHealthHost` ssh, proven live by the enabled iCloud
MCP container check on mn01. Repointed `postgres` idc03→tony_dell
(the app-facing primary per `ssot.services.yml` + `DATABASE_URL`
consumers at `100.68.142.13:5432`; quadlet "restored to live" on
dell), re-enabled, and added `postgres-idc03` monitoring the second
live instance that hosts the `health_checks` DB itself. Verified
live: both `chaba-postgres-16` containers "Up (healthy)".

**F — backup freshness** (`scripts/chaba/fleet-status.py`): new
`backups` section — `collect_backup()` GETs board-api
`/backup-heartbeat` and evaluates with `backup-freshness-watch.py`'s
own `load_repos`/`evaluate` (imported, single-sourced; >stale_after_h
= finding). Renders "N/M fresh — oldest last-success Xh ago (repo)"
+ up to 6 failing-repo lines. Also covers omen `chaba-backup` via
`~/var/chaba/backup-state.json` (pre-registry system-unit producer).
Live `--check` output: `backups: 23/25 fresh — oldest last-success
70h ago (restic-tony-dell-home), 2 need attention` surfacing real
findings (`mddb-backup-idc03` reported-failure,
`monitor-backup-heartbeat-watchdog` no-heartbeat — both already the
watcher's domain, card `backup-auto-freshness`).

**tony-omen units**: `chaba-backup.{service,timer}` +
`chaba-backup-monitor.{service,timer}` are SYSTEM units — verified
live: last backup success 2026-12-29 02:02:47+07 (~22h), monitor fired
24 min prior, `is-failed` = inactive. The assessment-era failure had
already cleared; nothing to repair. The 9 failed USER units on omen
are job-rendered and tracked by job-health-sweep — separate triage
card territory, not backup units.

**G — idc01 retirement sweep**:
- `ssot.jobs.yml`: `idc01` out of `config.repo` (kills the
  jobs-render-drift host-probe WARN) + `flood-hub-poll` job removed —
  undeclarable without a repo host, and `FLOODS_API_KEY` is IP-locked
  to idc01's dead egress. Context preserved in
  `docs/ssot/jobs/ada/2026-11-24-flood-hub-keyless-prep.yml` +
  archived `flood-hub-integration` card; poll script kept for any
  future re-host.
- Deleted `systemd/generated/idc01/` +
  `docs/ssot/generated/jobs.idc01.yml`; re-ran
  `render-jobs-catalog.py` (other catalogs byte-identical);
  `jobs-render-drift.py --repo-only` → 7 ok / 0 fail.
- Probe/audit lists cleaned: `chaba-audit.py` `check_units_failed`,
  `key-watch.py` `cf-idc01`, `review-sweep.py` `KNOWN_HOSTS`,
  `monitor-coverage-lint.py` `HOSTS`, `pull-report-metas.sh` source.
- Memory: `ssot.values.yml` idc01 → `status: retired` + corrected
  note; `ssot.chaba.memory.yml` hosts include → `key: hosts.*` +
  `skip_status: [retired]` (the `.*` expansion is required —
  skip_status cannot filter inside a whole-map value; verified via
  render-memory's `run_query`: idc01 absent, all live hosts present);
  `ssot.mysystem.home.yml` context.agent warm-DR → RETIRED.
- Already correct, untouched: `ssot.idc01.yml`,
  `ssot.audit.hosts.yml` (`retired: true`), ansible inventory
  (`disabled:` group), `ssot.services.yml` (`follower_idc01`
  RETIRED), `backlog-audit.py` RETIRED tuple.

## Verification

- `node --check` server.js via idc03 (v18.19.1): SYNTAX-OK.
- `fleet-status.py --check` on con01: backups section renders live;
  `py_compile` clean on all edited scripts; `bash -n` on the shell
  script.
- `yaml.safe_load` on every edited yml: clean.
- `jobs-render-drift.py --repo-only`: **7 ok, 0 warn, 0 fail**.
- render-memory `run_query` simulation: idc01 drops from inventory.
- Live probes: `ssh idc03 podman ps` → `chaba-postgres-16 Up
  (healthy)`; `ssh tony-dell podman ps` → `Up 4 days (healthy)`;
  `GET /backup-heartbeat` → 200, 25 repo beats.

## Deploy notes

No deploy (dispatch scope). Takes effect on normal paths: mcp-health
reads `ssot.health.*.yml` at next repo sync; fleet-status runs per
render host on the chaba-fleet-status job set; memory picks up the
manifest on the next chaba-render-memory tick; jobs-render-drift
stops probing idc01 on merge.

## spec_coverage

```yaml
spec_coverage:
  - item: "D. mcp-health freshness — stamp last_checked, >24h stale -> unknown"
    status: done
    note: "effectiveStatus() on all four latest-row read paths; check_health already stamps via DEFAULT CURRENT_TIMESTAMP"
  - item: "E. Postgres check reflects reality"
    status: done
    note: "repointed to app-facing tony-dell primary + added idc03 instance; both re-enabled; remote container check proven live"
  - item: "F. backup freshness in fleet-status digest"
    status: done
    note: "backups section live in --check; omen chaba-backup covered via backup-state.json; omen units verified healthy (assessment-era failure already cleared)"
  - item: "G. idc01 retired — drop from audit lists + refresh memory render"
    status: done
    note: "all live consumers cleaned; memory inventory verified idc01-free; flood-hub-poll removed with config.repo"
```

## Follow-ups worth carding (not done here)

- `monitor-backup-heartbeat-watchdog` reports `no-heartbeat` — the
  watchdog's own producer may never have been wired; the
  backup-auto-freshness card already carries it.
- `mddb-backup-idc03` `ok:false` beat ~21h ago — real current
  failure, also on backup-auto-freshness.
- Two divergent `chaba`/`trade` DB sets on the two postgres
  instances — replication topology undocumented; worth a card if not
  already known.
- fleet-status `--check` on con01 shows ssh host-key-change warnings
  for idc03 (stale known_hosts here) — cosmetic on render hosts.

lessons:
- render-memory `skip_status` only filters list-valued queries — a
  map key needs `hosts.*` to expand entries before filtering.
- ssot.health container checks DO support remote hosts via
  execOnHealthHost ssh — "no remote podman check" notes are stale;
  iCloud MCP@mn01 is the live precedent.
- board-api `/backup-heartbeat` + backup-freshness-watch `evaluate()`
  is the single source for backup verdicts — import it rather than
  re-implementing thresholds.
- Two live `chaba-postgres-16` containers exist (tony-dell
  app-facing + idc03 health-DB) — SSOT notes saying "migrated to
  idc03" are stale; check ssot.services.yml + audit.hosts.yml for
  live truth.
- idc01's host key differs across hosts' known_hosts — ssh warns
  but `StrictHostKeyChecking=no` still connects; fleet probes
  tolerate it.
