# Dispatch outcome — mddb-embed-throughput-idc03-spec-gap-spec-gap-spec-gap-spec- (remainder, final generation)

## What was done

Re-measured the single uncovered spec item — the parent verify bar —
against live idc03 mddb-cms :11027 at ~03:26 ICT using
`scripts/mddb/verify-add-bar.py` (delivered by the previous dispatch).
Result: **FAIL on all 3 axes**, statistically identical to the 03:05
recheck — same wedge episode, zero state change in the ~20min between
measurements. Trail doc:
`docs/ssot/jobs/mddb/2026-12-20-mddb-embed-verify-bar-recheck-0326.yml`.

## Verify-bar measurement (2026-12-20 03:26 +07, trailing 24h)

| axis | bar | measured | verdict |
|---|---|---|---|
| /v1/add p95 | < 5s sustained 24h | all-probe canary p95 = 10.0s (censored floor); 289/660 probes FAILed at 10s bound (43.8%); ok-only p95 = 7.8s; 19,275 write-timeout warnings, handlers at ~49min elapsed | FAIL |
| queue depth | < 100 sustained | 598 samples: p50=0, p95=246, max=452; 84 samples ≥100 (14.1%); last samples still climbing 152→156/4000; off-host /v1/vector-stats now >15s no-response | FAIL |
| watchdog restarts | 0 in 24h | 12 watchdog-issued restarts, 14 service starts; daily cap 6/6 exhausted (00:02→01:49), restart_deferred=backup-active (mddb-backup still activating) | FAIL |

Host state: load ~9.7 on 4 cores; watchdog consecutive_failures=45,
last_ok_at=01:53 — ~90min continuous fail streak on the current boot.
Fails by hour show uninterrupted wedging since Dec 19 ~16:00 ICT.

## Blockers (unchanged)

- Board request `verify-bar-p95-5s-queue-100-zero-watchdo-b616cf` on
  `mddb-embed-throughput-idc03-spec-gap` still **open** — unblock path
  awaits Tony.
- MEM-2768 `mddb-fork-cms-write-path-backpressure` still backlog —
  bounded write admission decided but not built.
- New wrinkle vs 03:05: the watchdog's daily restart budget is exhausted
  AND mddb-backup is still activating — automatic recovery is now
  impossible today; the wedge persists until manual intervention or the
  daily counter rolls over.

## Process note — spec-gap chain terminates here

This card's id is exactly 60 chars. merge-sweep names children
`<cid>-spec-gap`[:60]; appending `-spec-gap` to a 60-char id truncates
back to the id itself → board-api "already exists" → `spec_cov_carded`
stamped → **no further remainder dispatch will fire**. This was the
last automated verify check. The verify item stays open on the parent
chain until the unblock path lands and a clean 24h window elapses.
Next check is one command:
`python3 scripts/mddb/verify-add-bar.py --host idc03 --since "24 hours ago"`.

## How to verify

- `python3 scripts/mddb/verify-add-bar.py --host idc03 --since "24 hours ago"` → VERDICT: FAIL, exit 1
- Trail doc: `docs/ssot/jobs/mddb/2026-12-20-mddb-embed-verify-bar-recheck-0326.yml`
- Live: `ssh idc03 'cat ~/.local/state/mddb-cms-wedge-watchdog/state.json'`

spec_coverage:
  - item: "Verify: sustained /v1/add p95 < 5s over 24h with queue depth < 100, zero wedge-watchdog restarts"
    status: not-done
    note: "FAIL on all 3 axes measured 03:26 ICT via scripts/mddb/verify-add-bar.py: canary p95=10.0s floor (289/660 probes failed), queue max=452 with 84 samples >=100 (still climbing 152->156), 12 watchdog restarts/24h + daily cap 6/6 exhausted with restart deferred (backup-active). Blocked on open unblock request verify-bar-p95-5s-queue-100-zero-watchdo-b616cf + MEM-2768 backlog; see trail doc docs/ssot/jobs/mddb/2026-12-20-mddb-embed-verify-bar-recheck-0326.yml."

lessons:
  - The wedge-watchdog's own journal IS the verify dataset: `journalctl --user -u mddb-cms-wedge-watchdog.service` carries per-2min canary latency and queue depth — no live probing needed for a 24h p95.
  - `systemctl --user is-active` on the timer-driven watchdog oneshot reports 'failed' between runs — cosmetic; state.json freshness is the real liveness signal.
  - When the watchdog daily restart cap (6/day) is exhausted and a backup is activating, the wedge becomes unrecoverable until manual intervention — check `restarts_today` + `restart_deferred` in state.json, not just last_status.
  - A 60-char card id makes '<cid>-spec-gap'[:60] collide with itself — spec-gap chains self-terminate exactly at the truncation boundary; this dispatch was the last one.
  - Re-measuring a verify-over-24h item 20min after the previous dispatch adds no information during an active incident — the durable deliverable is the trail doc confirming no state change, not another spot check.
