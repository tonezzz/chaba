# Dispatch outcome — mcp-health-snapshot-reads-stale-data-wir-54d4f9

Card: `mcp-health-snapshot-reads-stale-data-wir-54d4f9` (ref AUD-0130)
Branch: `dispatch/25691218-181850-root-cause-verified-2026-12-18`
Commit: `eacb417e7ca` — 8 files, +447/-11
Trail doc: `docs/ssot/jobs/ops/2026-12-18-mcp-health-freshness-watchdog.yml`

## What changed

1. **Snapshot is now self-refreshing** — `scripts/mcp-health-snapshot.mjs`
   calls `check_health` (the only `health_checks` writer) instead of
   `get_health_status` (pure read). Cadence split per card spec:
   `critical_only` (~6 critical+important services, ~1s) on 15-min ticks,
   full ~132-service sweep at most once per 55min (measured ~60-70s —
   inside the 15min timeout). Mode persists via `full_at` in the existing
   state file; `MCP_SNAPSHOT_MODE`/`MCP_HEALTH_WRAPPER` env overrides for
   ops/testing. Inbox-alert-on-failure + 6h suppression unchanged.

2. **`mcp-servers/mcp-health/server.js`** —
   - `check_health` accepts `critical_only: true` (same critical+important
     set `quick_health` uses; empty criticality falls back to full sweep).
   - `pg.types.setTypeParser(TIMESTAMP)` parses naive timestamps as UTC.
     **Found while verifying:** `health_checks.timestamp` stores UTC
     wall-clock but node-pg parsed it in client-local TZ (Asia/Bangkok),
     shifting every `last_checked`/history timestamp +7h — fresh rows
     looked 7h stale. This was a second latent bug blocking done-when (b).

3. **Freshness watchdog (class-fix)** — `scripts/ops/db-freshness-watchdog.py`
   + `db-freshness-watchdog` job declared in `ssot.jobs.yml` on tony_dell
   (every 30min). Generic `CHECKS` list asserts `max(ts_col)` freshness
   per table (health_checks: 45min); new pipelines = one dict entry.
   Fail paths: exit 1 → job-health-sweep → job-auto-health card (survives
   board-api loss) + best-effort `/inbox` alert naming the stale table
   (6h suppression). Rendered units committed under
   `systemd/generated/tony_dell/`; `jobs.tony_dell.yml` catalog re-rendered.

## Verification (all live on tony-dell)

- **(a) Fresh rows:** `max(timestamp)` in health_checks was `2026-12-07
  04:47` (card said 11-15; one-off manual runs since). After running the
  new snapshot via the **real production wrapper** (ssh → mirror server):
  `2026-12-18 11:30`, 4741 rows. Old server ignores `critical_only` →
  degraded gracefully to full check, rc=0, suppression held.
- **(b) last_checked freshness:** before TZ fix all 132 services showed
  ~422min 'stale'; after fix **0/132 older than 60min** (e.g. Caddy
  `2026-12-18T11:28:27Z`).
- **(c) Watchdog fires:** `DBFW_MAX_AGE_MIN=0` → rc=1 FAIL naming
  health_checks; `DBFW_PG_CONTAINER=nonexistent` → rc=1 'unreadable';
  normal → rc=0. The session's own stale→fresh transition was the live
  violation/pass demo. Units rendered + committed; **install post-merge:**
  `python3 scripts/render-jobs.py --host tony_dell --ids db-freshness-watchdog --install`
- **(d) audit-hosts:** `--host tony-omen` and `--host tony-dell` both ran
  clean (rc=0). Only new delta: expected-missing `db-freshness-watchdog.*`
  on dell — declared-but-uninstalled until post-merge install, same
  pattern as backup-heartbeat-watchdog. All other deltas are pre-existing
  host drift already tracked by fleet-health/drift-audit.

## Parallel work — reconcile at merge

`origin/fix/mcp-health-snapshot-stale` (commit `6fac616`, pushed 18:27
today by another session) covers the same card: full `check_health` every
tick (~60s, no critical split) + an in-script freshness self-check + the
same TZ parser fix. **This branch is the superset on card item 2** — the
generic declared `db-freshness-watchdog` job in ssot.jobs.yml, which the
other branch lacks (its in-script check only watches this one pipeline
and can't fire if the snapshot itself dies). Merge should keep this
branch's watchdog job + trail doc + units; for `mcp-health-snapshot.mjs`
and `server.js` pick one coherent variant (this branch's critical/full
split vs theirs' full-every-tick + per-kind alert state + freshness
self-check — both spec-valid; theirs is simpler, this one is lighter on
the wire). Card comms posted with the same note.

## Notes / residual

- First post-deploy tick on tony-omen runs full (no `full_at` in omen's
  state file), then critical-only. Until `chaba-tony-dell` mirror syncs
  the new server.js (hourly), `critical_only` is ignored → full checks
  every 15min (~60s each) — harmless, self-corrects.
- The ~120 identical inbox alerts were frozen-row noise, not incidents.
- Real finding surfaced by the first fresh sweep: **LiteLLM LLM Gateway
  is in error state** — inbox alert posted 11:26Z; outside this card's
  scope, may deserve its own look.
- `get_health_history`/`get_health_summary`/alerts benefit from the same
  TZ fix automatically (shared type parser).

lessons:
- node-pg parses TIMESTAMP WITHOUT TIME ZONE in the *client* local TZ —
  on +07 hosts every naive-UTC timestamp serializes 7h off; setTypeParser
  to UTC is the one-line class fix.
- "Reader-green/writer-dead" pipelines need a freshness assertion on
  max(ts), not just a green timer — declare it in ssot.jobs.yml so
  jobs-render-drift/audit-hosts enforce the unit exists.
- check_health is the ONLY health_checks writer; quick_health and
  get_health_score are read-only probes — don't assume "health check"
  tools persist.
- Parallel dispatches on the same card happen — check `git branch -r`
  for same-card branches BEFORE implementing; here both landed valid
  spec readings, so the outcome doc names the reconcile points.
