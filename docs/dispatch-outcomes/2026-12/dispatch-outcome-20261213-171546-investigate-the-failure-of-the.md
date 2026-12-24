# Dispatch outcome — timer-alert-idc03-nlm-queue-watch

## What was found

The `nlm-queue-watch.service` exit-code alerts on idc03 are **true
positives, not a watcher bug**. The script
(`scripts/ada/nlm-queue-watch.py`) exits 0/1/2 = ok/warn/crit by design;
systemd's `status=2/INVALIDARGUMENT` label is cosmetic.

- **12-13 06:21 run (rc=2, crit):** `notebooklm-rest` on idc02 was dead.
  It was cleanly SIGTERMed at 2026-12-12 12:09:17 +07 during the
  fleet-wide user-service stop/restart churn already documented in
  `docs/ssot/jobs/ops/2026-12-12-idc02-mddb-ops-down-eval-smoke-failures.yml`
  (same event that left mddb-ops and gev-cmd-relay dead ~7h). Its
  quadlet has `Restart=on-failure`, which does not fire on a clean
  stop — the container stayed dead ~21.5h until started 12-13 09:42.
  Journal evidence: `/health unreachable: Connection refused`,
  `podman exec` → "no container with name or ID notebooklm-rest".
- **12-10/12-11 runs (rc=1, warn):** warn-level results (dead-queue
  delta / consumer symptom / degraded probe). idc03's user journal only
  retains ~1 day so the exact warn detail rotated; `job-runs.jsonl`
  confirms rc=1 vs rc=0 on 12-09/12-12. timer-sentinel cards any
  non-zero exit, so warns page as failures — existing semantics.

## Resolution / verification

- `notebooklm-rest` on idc02 is active since 12-13 09:42; `/health` and
  `/health/auth` return ok from both localhost and idc03
  (`http://idc02:3011`).
- Manual watcher run on idc03 (2026-12-13 ~17:17 +07): **rc=0**, all 5
  checks ok; dead_queue 1350 letters, newest dead_at 12-10 — **zero new
  dead letters during the outage** (no data loss; live queue empty).
- Next scheduled run 12-14 06:20 should exit 0.

## Deliverables

- `docs/ssot/jobs/ops/2026-12-13-nlm-queue-watch-idc03-notebooklm-rest-outage.yml`
  — full RCA + remediation plan (committed on dispatch branch
  `dispatch/20261213-171546-investigate-the-failure-of-the`, commit
  7c1b86c8b43).
- Card `timer-alert-idc03-nlm-queue-watch` updated via board-api with
  root cause, evidence, and remediation plan.

## Remediation plan (needs approval — prod changes not applied)

1. Audit `Restart=on-failure` → `Restart=always` for declared always-on
   quadlets on idc02 (notebooklm-rest, mddb-ops, gev-cmd-relay, web,
   weaviate, caddy-edge) so clean SIGTERM stops self-heal — per
   host-hygiene rules, repo+restart change with stated rollback.
2. Optional: fold `:3011/health` (and other always-on endpoints) into
   the health-sweep so dead containers page in minutes, not at the
   next 06:20 watcher run.
3. Optional: teach timer-sentinel to distinguish rc=1 warn vs rc=2
   crit for 0/1/2-contract jobs (would have prevented the 12-10
   warn-page). Separate card if wanted.
4. Open item carried from the 12-12 ops doc: the 12:08–12:10 mass-stop
   culprit is still unidentified.

lessons:
- systemd labels any non-zero oneshot exit with a generic
  status=N/NAME (exit 2 → INVALIDARGUMENT); check the script's own
  contract (0/1/2 = ok/warn/crit) before treating it as arg breakage.
- `Restart=on-failure` does NOT revive units stopped by clean SIGTERM —
  after any mass user-service stop event on idc02, verify always-on
  quadlets individually (mddb-ops, gev-cmd-relay, notebooklm-rest all
  stayed dead on 12-12).
- idc03's user journal retains only ~1 day; for older timer-alert
  forensics use `~/var/chaba/reports/job-runs.jsonl` (rc history) and
  MDDB job-emit records instead of journalctl.
