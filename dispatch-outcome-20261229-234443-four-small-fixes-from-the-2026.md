# Dispatch outcome — fleet-status-data-quality

Card: `fleet-status-data-quality` — four small fixes (D–G) from the
2026-12-18 status assessment. Branch `dispatch/20261229-234443-…`,
commit `488c19be7c4` (20 files, +351/−57). Not pushed, not deployed —
close-out merge + the usual unit/config sync paths pick it up.

Job-record trail:
`docs/ssot/jobs/monitoring/2026-12-30-fleet-status-data-quality.yml`
(full changes/verification/residual detail lives there).

## What changed

**D — mcp-health freshness** (`mcp-servers/mcp-health/server.js`)
- New `HEALTH_STALE_MS` (24h) + `effectiveHealthStatus()`: stored
  `health_checks` rows older than 24h, unparseable, or missing a
  timestamp now surface as `status:"unknown"`, `stale:true`, with
  `stored_status` preserving the real last verdict. `last_checked`
  still carries the true timestamp.
- Applied to `get_health_status`, `analyze_dependencies`,
  `get_troubleshooting_info` — the stored-row readers. Live
  `check_health` still re-probes; its results now also stamp
  `last_checked`.
- Disabled services report `"intentional"` in the status readers
  (was: stale pass/fail leftovers), `SKIP`+reason in `quick_health`
  (new `skipped` count in summary), `"intentional"` in `batch_check`.

**E — Postgres check** (`ssot.health.home.datastore.yml`,
`ssot.health.mobile.yml`)
- Entry changed `type: container` (disabled, false-FAIL ~2.1s) →
  `type: systemd`, `service: chaba-postgres.service`, `host: idc03`,
  `expected_state: active`, `disabled` removed. The quadlet unit is
  the health signal; podman/port checks remain in verification notes.
- Verified live via tony-omen→idc03: unit `active/running`, container
  `chaba-postgres-16` up, listening `100.102.134.91:5432` — the new
  check path (`systemctl --user show` over ssh via execOnHealthHost)
  will report healthy.

**F — backup freshness in fleet-status digest**
(`scripts/chaba/fleet-status.py`)
- `collect_backup()`: GETs board-api `/backup-heartbeat`, loads
  `ssot.backup-repos.yml` and evaluates with the SAME
  `backup-freshness-watch.py` `evaluate()` (importlib) — one freshness
  contract across watcher + digest. Plus `chaba-backup` on tony-omen
  via ssh `~/var/chaba/backup-state.json` (the one producer not
  heartbeat-wired; verified live: `success`, 22h ago).
- Render: `- backups: N/M fresh` + `last ok: id:Xh` ages line
  (stalest-first, standby-silent `:sb`) + `! repo: reason` findings
  (cap 4). Cadence-aware limits (26h daily / 190h weekly) — better
  than a flat 26h.
- Live `--check` run: `24/26 fresh`, surfaced two REAL findings —
  `mddb-backup-idc03` reported-failure (heartbeat 2026-12-29 03:10)
  and `monitor-backup-heartbeat-watchdog` no-heartbeat.
- Spec sub-note "chaba-backup.service + chaba-backup-monitor.service
  failed units needing repair/reset": verified on tony-omen —
  `Result=success`, `ExecMainStatus=0`, not in `--failed`; last run
  today 02:02 success. Self-healed since the 12-18 assessment; the
  digest now watches it via backup-state.json.

**G — idc01 retired-host noise**
- Removed from active probe/host lists: `chaba-audit.py`
  units_failed, `key-watch.py` cf-idc01 slot, `monitor-coverage-lint.py`,
  `audit-security.py` HOSTS, `host-report.py` DEFAULT_HOSTS,
  `pull-report-metas.sh` rsync source. `mddb-binlog-canary.py`
  follower question now names idc02+con01.
- `flood-hub-poll` (ssot.jobs.yml, host idc01, FLOODS_API_KEY
  IP-locked to idc01 egress — can never run again): `enabled: false`
  + retirement note; `systemd/generated/idc01/` units deleted;
  `render-jobs-catalog.py` re-run (catalog keeps listing the disabled
  job — same as embed-lane-banks precedent).
- Retired stamps: `ssot.values.yml` idc01 `status: retired` + new
  note; `ssot.idc01.yml` `status: retired`; `ssot.mysystem.home.yml`
  context.agent warm-DR → RETIRED; `ssot.chaba.memory.yml` home
  section gained a `hosts.idc01` tombstone query rendering
  `- idc01 [retired] — RETIRED; unreachable by design, do not target`;
  `tony-dell-monitor.sh` comments.
- Verified already-clean: `audit-hosts.py` audited_hosts,
  `host-services-cms.py` retired stub, `jobs-render-drift` WARN path,
  `backlog-audit` RETIRED, `lesson_primer` RETIRED_RE,
  `claw-publish` STATIC_HOSTS.

## Verification

- `fleet-status.py --check` full live run — backups section renders
  correctly inside the digest (real ages + findings).
- `render-memory.py --check` exit 0; tombstone line confirmed via
  `run_query` probe.
- `jobs-render-drift.py --repo-only`: 7 ok / 0 warn / 0 fail.
- `py_compile` all edited Python; `bash -n` edited shell; `yaml.safe_load`
  all edited YAML.
- server.js: **no node on con01** — verified by diff review only;
  edits use syntax already present in the file (optional chaining,
  object spread). Recommend a `node --check` on a node-equipped host
  at merge time (or the next mcp-health spawn will surface any issue
  immediately in its stderr log).

## spec_coverage

```yaml
spec_coverage:
  - item: "D. mcp-health freshness: get_health_status/check_health stamp last_checked; results stale >24h marked 'unknown' not pass/fail"
    status: done
    note: "server.js effectiveHealthStatus + last_checked stamps; all three stored-row readers + check_health results covered"
  - item: "E. Postgres check reflects reality (repoint at container/podman path or correct DSN)"
    status: done
    note: "repointed to systemd chaba-postgres.service@idc03; unit verified active/running live — podman path unreachable from mcp-health's probe context, quadlet unit is the correct signal"
  - item: "F. Backup freshness in fleet-status digest: last success Xh ago per job; >26h = finding"
    status: done
    note: "backups section live in --check: 24 declared repos + chaba-backup@omen, cadence-aware limits, findings surfaced"
  - item: "F sub-note: chaba-backup.service + chaba-backup-monitor.service failed units needing repair/reset"
    status: done
    note: "verified already self-healed — Result=success, not failed; last backup success today 02:02; digest now watches state file"
  - item: "G. idc01 stops generating unreachable-audit noise; memory host-inventory stops describing it as warm-DR"
    status: done
    note: "6 probe lists cleaned, flood-hub-poll disabled+units removed, memory tombstone + context.agent RETIRED, status:retired stamped in values/idc01.yml"
```

## Residual / follow-ups (not blocking)

- **idc03 ssh host key changed** — con01 AND tony-dell known_hosts
  reject it (`REMOTE HOST IDENTIFICATION HAS CHANGED`, fp
  `SHA256:uy4OJnZtZFxoEEXGaxsbBEMvcM6C+GZcH0Hni5rCXG4`); tony-omen
  still connects. This false-downs idc03 in digests produced on
  tony-dell until known_hosts is refreshed fleet-wide. Needs operator
  confirmation the change is legit, then `ssh-keygen -R idc03` per
  host — flagged in the job record; worth a card if not already known.
- flood-hub-poll consumers now read a stale `flood-hub-status` doc —
  successor needs a new declared producer + non-IP-locked key.
- `public/docs/overview/ssot.health.yml` remains a stale published
  mirror — republish or retire.

lessons:
- Stored-status readers need their own freshness contract — stamp last_checked on writes and degrade to 'unknown' past a TTL instead of implying freshness they don't have.
- When a backup producer can't join a heartbeat registry, reading its local state file over ssh is a fine stopgap — but reuse the registry's evaluate() so watcher and digest share one freshness contract.
- ssot.jobs.yml `enabled: false` is the retirement convention: keep the entry as a tombstone, delete systemd/generated/<host>/ units, re-run render-jobs-catalog.py (catalog still lists disabled jobs by design).
- render-memory's skip_status only filters YAML lists — map-of-dicts queries (like hosts) can't be status-filtered; a dedicated `hosts.<id>` tombstone query is the clean way to mark one retired entry.
- con01 has no node — server.js changes there verify by diff review only; say so in the outcome rather than claiming node --check.
