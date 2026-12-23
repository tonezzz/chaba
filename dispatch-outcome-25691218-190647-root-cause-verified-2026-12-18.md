# Dispatch outcome — mcp-health-snapshot-reads-stale-data-wir-54d4f9 (attempt 2)

## What this session was

Attempt 1 (dispatch 25691218-181850) delivered the full fix but merge-sweep
conflicted on `scripts/mcp-health-snapshot.mjs`: **PR #373 had already
landed the item-1 fix on master** (commit 4c8ee522857, merged 18:31 +07)
while attempt 1 was in flight. Tony answered the merge-conflict request
with "resolve — let devin resolve the conflict and land it". This session
resolved it by keeping master's snapshot/server.js and carrying forward
only the still-missing class-fix half.

## What changed (commit ccaa30db64c, 7 files, +369)

- `scripts/ops/db-freshness-watchdog.py` (new, from attempt-1 commit
  eacb417e7ca, notes updated): generic reader-green/writer-dead guard —
  asserts `max(ts_col)` per table declared in `CHECKS` is younger than
  its bound (`health_checks`: 45min ≈ 3 missed 15-min ticks). Queries via
  `podman exec chaba-postgres-16 psql` on tony-dell. Fail paths: exit 1 →
  tony-dell job-health-sweep → job-auto-health card (survives board-api
  loss) + best-effort board-api `/inbox` alert naming the stale table
  with 6h suppression. Adding a pipeline = one dict entry.
- `docs/ssot/infrastructure/ssot.jobs.yml`: `db-freshness-watchdog`
  declared on tony_dell, every 30min, timeout 2m, emit_run.
- `systemd/generated/tony_dell/db-freshness-watchdog.{service,timer}`:
  rendered via `render-jobs.py --host tony_dell --ids
  db-freshness-watchdog` (verified identical to attempt-1's render).
- `docs/ssot/generated/jobs.tony_dell.yml` + `jobs.idc02.yml`:
  catalog re-rendered; idc02 picked up the previously unrendered
  `security-plan-gate` entry (generated catch-up, not a hand edit).
- `docs/ssot/jobs/ops/2026-12-18-mcp-health-freshness-watchdog.yml`:
  trail doc rewritten to record the conflict postmortem and final state.

**Not carried forward:** attempt-1's `critical_only`/hourly-gate variant
of the snapshot and the `critical_only` arg on `check_health` — master's
measured approach (full ~132-service sweep every 15-min tick, ~60s,
300s timeout, plus inline freshness verify with 'pipeline stale' inbox
alert >45min) already satisfies spec item 1 and is simpler.

## Done-when verification

- **(a) Fresh rows on schedule** — verified by surface on tony-dell
  postgres: before the first new-code tick `max(timestamp)` was
  2026-12-18 11:30:23 UTC (attempt-1 manual run; omen repo-sync pulled
  the fix 19:04 +07 so the 18:58 tick still ran old code). The scheduled
  **19:13:18 +07 tick ran check_health**: +132 rows, `max(timestamp)` =
  12:14:20 UTC (~1min old at check time), snapshot log shows
  `summary total=132 healthy=120 error=0 unknown=0 — all healthy` then
  `health_checks fresh: newest row 60s old`.
- **(b) last_checked fresh** — 129 distinct `service_name` rows written
  inside the 12:13:20–12:14:20 UTC sweep window; every configured
  service's latest row <2min old. server.js TZ fix (typeParser oid
  1114) confirmed live on tony-dell's chaba-tony-dell mirror.
- **(c) Watchdog exists + fires** — declared in ssot.jobs.yml (audit
  auto-derives expected_services; audit-hosts already reports the
  declared-but-uninstalled pair). Tested from the worktree on tony-dell:
  - `python3 scripts/ops/db-freshness-watchdog.py` → rc=0,
    `health_checks newest row ~40min old (bound 45min) — ok`
  - `DBFW_MAX_AGE_MIN=0` → rc=1, `FAIL health_checks — 40.0min old …`
    and **real `/inbox` alert posted** (verified end-to-end; one test
    alert in the inbox, session=db-freshness-watchdog)
  - `DBFW_PG_CONTAINER=nonexistent-ctr` → rc=1 `unreadable`
- **(d) audit-hosts clean** — `--host tony-omen` and `--host tony-dell`
  ran; the only delta attributable to this change is the expected
  `Expected service missing: db-freshness-watchdog.{timer,service}` on
  dell (declared, awaiting post-merge install). All other deltas are
  pre-existing host drift tracked by fleet-health/drift-audit.
  `render-jobs.py --host tony_dell --check` → OK 520 jobs, 8 hosts.

## Post-merge action required

Units are declared + rendered but NOT installed (dispatch does not
deploy). After merge-sweep lands this and dell's repo-sync pulls:

```
python3 scripts/render-jobs.py --host tony_dell --ids db-freshness-watchdog --install
```

Until then audit-hosts will keep reporting the expected-missing pair —
that is the designed hold in review, same as every job card.

## Notes

- LiteLLM LLM Gateway recovered during the first fresh sweep
  (`service_recovery` alert at 12:13:38 UTC) — the earlier 'error' was
  real but transient.
- The ~120 identical stale inbox alerts were noise from frozen rows,
  not incidents.
- Attempt-1's branch `dispatch/25691218-181850-...` remains on origin
  unmerged; safe to delete after this lands (its unique content — the
  watchdog — is now on master via this commit).

lessons:
- When a dispatch branch conflicts because the same fix landed via PR while the dispatch ran, diff file-by-file: the two spec items were independent, so keeping master's half and cherry-picking the missing half resolved it cleanly — no need to re-do either side.
- `git log --oneline -3 -- <file>` on the *remote host's* checkout plus `systemctl --user list-timers` LAST/PASSED timestamps tells you whether a scheduled job ran old or new code — omen's 18:58 tick predated its 19:04 repo-sync, so it still ran the frozen-row reader.
- audit-hosts.py auto-merges ssot.jobs.yml-derived expected_services — declaring a job is enough for the audit to expect its units; 'Expected service missing' post-merge/pre-install is the designed hold, not drift.
- render-jobs-catalog.py regenerates ALL host catalogs; unrelated catch-up entries (e.g. security-plan-gate on idc02) come along — keep them, reverting leaves generated files stale vs ssot.jobs.yml.
