# Dispatch outcome — mddb-embed-throughput-idc03-spec-gap-spec-gap (remainder)

## What was done

Re-measured the single uncovered spec item — the parent verify bar —
against live idc03 mddb-cms :11027 at ~02:28 ICT. Result: **FAIL**,
service still in an active wedge/restart cycle. Trail doc:
`docs/ssot/jobs/mddb/2026-12-20-mddb-embed-verify-bar-recheck.yml`.

## Verify-bar measurement (2026-12-20 02:28 +07)

| axis | bar | measured | verdict |
|---|---|---|---|
| /v1/add p95 | < 5s sustained 24h | 18,123 write-timeout warnings in 24h; handlers at elapsed=21m+ vs 2m timeout right now | FAIL |
| queue depth | < 100 | 61–63/4000 (`/v1/vector-stats`) | pass-snapshot, moot |
| watchdog restarts | 0 in 24h | 14 service starts in 24h; watchdog used all 6 daily restarts (00:02→01:49), cap hit | FAIL |

Watchdog state at check: `last_status=fail`, `consecutive_failures=17`,
`last_fail_at=02:27` (write-canary 10s timeout, 0 bytes), `last_ok_at
=01:53` — wedged ~35min continuously after the last restart. Host still
saturated: load ~9–10 on 4 cores, mddbd 185% CPU.

## Blockers (unchanged since 00:40 ICT check)

- Board request `verify-bar-p95-5s-queue-100-zero-watchdo-b616cf` on
  `mddb-embed-throughput-idc03-spec-gap` still **open** — unblock path
  (MEM-2768 fork backpressure vs capacity relief vs both) awaits Tony.
- MEM-2768 `mddb-fork-cms-write-path-backpressure` still backlog — the
  decided fix (bounded write admission → 503+Retry-After) is not built.
- Earliest meaningful re-check is ~24h after the unblock path lands;
  re-dispatching this verify sooner just re-measures the same wedge.
  Noted in the trail doc's assessment.

## How to verify

- Trail doc: `docs/ssot/jobs/mddb/2026-12-20-mddb-embed-verify-bar-recheck.yml`
- Live: `ssh idc03 'cat ~/.local/state/mddb-cms-wedge-watchdog/state.json'`;
  `journalctl --user -u mddb-cms.service --since "24 hours ago" | grep -c
  "handler finished after the HTTP write timeout"`;
  `curl http://100.102.134.91:11027/v1/vector-stats`.

spec_coverage:
  - item: "Verify: sustained /v1/add p95 < 5s over 24h with queue depth < 100, zero wedge-watchdog restarts"
    status: not-done
    note: "Measured 02:28 ICT: FAIL — 18,123 /v1/add write-timeouts in 24h (handlers at 21m+ elapsed now), 14 service starts/24h incl. all 6 daily watchdog restarts, canary failing 35min post-restart. Queue depth 63 passes but is moot. Blocked on open unblock request + MEM-2768 backlog; see trail doc docs/ssot/jobs/mddb/2026-12-20-mddb-embed-verify-bar-recheck.yml."

lessons:
  - The wedge cycle is self-sustaining at ~20-22min/restart: each watchdog restart buys <1min of canary-OK then write-canary fails again (last_ok 01:53 → fail 02:27) — restart count is a lagging indicator; the canary fail streak is the live signal.
  - `journalctl --user -u mddb-cms.service | grep "handler finished after the HTTP write timeout"` gives a per-hour wedge timeline without ssh-ing into app logs — pair with watchdog state.json for restart budget.
  - Verify-bar spec items that need a 24h clean window cannot be closed by re-measuring during an active incident — declare not-done once with evidence and let the remainder card wait for the unblock path; repeated verify dispatches burn cycles.
