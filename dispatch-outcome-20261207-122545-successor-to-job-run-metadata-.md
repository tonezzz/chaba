# Dispatch outcome — job-run-metadata-rollout-distill

Card: `job-run-metadata-rollout-distill` (phase B/C of
job-run-metadata-unified-sink). Commit `358d17b661a` on
`dispatch/20261207-122545-successor-to-job-run-metadata-` — 397 files,
+2185/-27. Not pushed (dispatch rail).

## What changed

1. **Fleet rollout** — `docs/ssot/infrastructure/ssot.jobs.yml`:
   `emit_run: true` on all 393 jobs (manifest is 100% `dispatch:
   systemd`, so the render-jobs.py ExecStopPost hook covers every
   oneshot `.service`; timers need nothing). `emit_metrics` +
   `emit_metrics_from` on 14 entries that already write parseable
   stats: nest-worker-gc ×5 (`totals.*`), process-catalog /
   fs-catalog / local-bin-census (`hosts`,`delta` from stats.jsonl),
   aihub-credit-usage-sweep (`status`, `capture_wait_seconds`),
   staleness-sentinel ×2 (`stale_count`, `stale_units`),
   chaba-education-report + chaba-lessons-audit (report scalars from
   the chaba-tony-dell served checkout), network-scan-tony
   (`host_count`). New daily job `job-run-distill` @ idc03 06:20 +07.
2. **job-emit.py** — `MAX_METRIC_VALUE_BYTES=16384` oversize guard
   (catalog `metrics.hosts` dicts motivated it); oversize values
   degrade to `{_omitted: oversize, bytes: n}`.
3. **Collector** — `scripts/fleet-jobs-report.py` gained a "Job Runs
   (MDDB job-runs)" section (24h window, per-host runs/failures,
   failing-envelope rows) via new shared client
   `scripts/lib/jobruns.py`. MDDB is primary; timer-timeline rollup
   remains the declared-vs-observed fallback; source failure degrades
   to a warning.
4. **Distill** — `scripts/ops/job-run-distill.py`: rc-streak ≥3 and
   slowdown >2× median-baseline (≥6 samples, ≥5s delta) → one review
   card per (job_id, host) `jobrun-regress-<job>-<host>` with
   signature-deduped comments, RECOVERED + auto-close (job-health-
   sweep lifecycle). `expected_alert_exit` jobs exempt from
   rc-streak only.
5. **Inject** — `scripts/ops/job-runs.py`: `list`/`last`/`stats`
   over MDDB job-runs; `last` is the skip-if-fresh primitive.
   render-jobs skip-if-fresh itself left as documented follow-up
   (needs per-timer freshness semantics — bigger design).
6. **timeline.jsonl wrinkle** — DECISION documented in
   `docs/ssot/jobs/ops/2026-12-07-job-run-metadata-rollout.yml`:
   job-runs does NOT subsume timeline.jsonl; three namespaces coexist
   (result_record / ops-timeline / job-run envelopes), collectors
   read each for its own contract.
7. Regenerated `systemd/generated/` (ExecStopPost on all 384 enabled
   services + new distill units) and `docs/ssot/generated/` catalog —
   the catalog regen also picked up pre-existing drift
   (autostart-cron-audit, chaba-repo-sync, nest-worker-gc were in the
   manifest but missing from committed catalog).

## Verified

- `render-jobs.py --check`: OK 393 jobs, 8 hosts.
- pytest: test_render_jobs + test_job_emit + test_jobruns +
  test_fleet_jobs_report + test_job_dispatcher + test_job_health_sweep
  = 103 passed.
- Live: `job-runs.py stats --since 72h` and `list --failures` read
  real MDDB envelopes; `fleet-jobs-report.read_job_runs()` +
  `render_report` produce the new section with live data (7 runs, 1
  failure); `job-run-distill.py --days 3 --dry-run` clean;
  `card_state` verified against board-api (missing/open) via the
  tailnet endpoint — loopback default is correct on idc03 where the
  job runs.

## Post-merge rollout (not done here — needs merge + repo-sync)

- `chaba-repo-sync` on each exec host, then
  `render-jobs.py --host <h> --install` per host to pick up the new
  ExecStopPost lines; `job-run-distill` needs `--ids job-run-distill`
  install on idc03.
- Emission is best-effort; expect job-runs volume ~2-3k envelopes/day
  fleet-wide. Watch `JOBRUNS_MAX_PAGES` (40k docs ≈ 2 weeks runway) —
  when outgrown, add a meta time-index or rollup collection.

lessons:
- `scripts/lib/*.py` modules must put `scripts/` (package parent) on
  sys.path, not their own dir — `from lib.mddb_http import ...` fails
  on direct `scripts/lib` path insertion.
- `docs/ssot/generated/jobs.*.yml` is rendered by
  render-jobs-catalog.py and drifts independently of
  systemd/generated — regenerate BOTH after manifest edits; the
  catalog had silently missed several already-merged jobs.
- ts_end carries each host's local UTC offset — never string-sort
  envelopes across hosts; parse to instant (jobruns.fetch_runs does).
- fleet-jobs-report BOARD_API default is idc03 loopback; from other
  hosts use https://idc03.taila0626a.ts.net:10000.
