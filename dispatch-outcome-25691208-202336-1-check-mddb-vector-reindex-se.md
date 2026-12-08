# dispatch-outcome — mddb-stall-reindex-loop-20261207

## What was found

Investigation-only card with four spec questions; all answered against live
idc03 state (journalctl, systemctl --user, mddb REST endpoints).

1. **mddb-vector-reindex.service — recovered, not looping.** It crash-looped
   ~40x on 2026-12-07 (12:04–14:27) in two phases: fast embed-gate failures
   ("Connection refused" every ~11s while embed-pool-shim was down) then
   three "mddb never became healthy" aborts burning the full
   MDDB_REINDEX_HEALTH_WAIT=1200s during the stall. Real sweeps ran from
   13:32 onward (PARTIAL while big banks deferred), and it finished clean
   sweeps on Dec 08 06:18 and 15:28 — `collections=66 attempted=66
   deferred=0 unattempted=0 | embedded=0..2 skipped=282677 failed=0`.
   Embed queue is drained (leader depth 0–1/1000, cms 6/4000); shim
   /health shows 1/1 primaries alive; mddb /v1/health = healthy.

2. **Stall root cause = con01 replication snapshot, not a locked
   transaction or index rebuild.** mddb was SIGKILLed at 12:01:42 (SIGTERM
   timeout) → unclean shutdown → "binlog cannot be continued; starting a
   new one — followers will resynchronise from a snapshot" at 12:02:54 →
   con01 requested a snapshot at 12:02:59 → snapshot completed 13:28:59
   (~86 min, files=1). Every handler queued behind the DB during that
   window (burst of "response not delivered" at 13:28:59 with elapsed
   ~4.0–4.6e12 ns ≈ 67–77 min, matching databaseWaitSeconds ~4550). The
   4-slot search cap produced the 300+ SEARCH_BUSY rejections. Recovery
   coincided exactly with snapshot completion; no restart occurred.

3. **embed-pool-shim stop at 12:02:45 was intentional** — clean
   `systemctl --user stop`, step 1 of the documented embed-storm kill
   chain in `docs/ssot/ssot.learning.mddb-embed-storm-2026-12-07.yml`
   (commit 85b5d7cdf7e). Not a deploy side-effect; no runbook ordering
   change needed. Shim is running again since Dec 08 14:14.

4. **Health-gate recommendation: do NOT tolerate 'stalled'.** During the
   stall the DB could not serve anything — async reindex jobs would pile
   onto the same blocked DB and fail on timeouts anyway. HEALTH_WAIT=1200s
   is already generous vs an ~86min stall; the correct recovery trigger is
   mddb-embed-probe's down→up kick (proved itself at 15:19:40 today).
   Optional un-done tweak: add RestartSec/StartLimitBurst to the hand unit
   on idc03 to cut the ~40x fast-fail churn (each embed-gate abort also
   emits an ops event).

## What changed

- `scripts/mddb/vector-reindex.py` — `_wait_healthy` now prints the last
  seen `/v1/health` body on gate timeout (observability only; gate
  semantics unchanged). Committed as a0fca62adc4 on the dispatch branch.
- `docs/ssot/jobs/infrastructure/2026-12-08-mddb-stall-reindex-loop.yml` —
  full findings trail.

## How to verify

- `ssh idc03 'systemctl --user status mddb-vector-reindex.service'` →
  inactive, last exit status=0/SUCCESS 2026-12-08 15:28:36.
- `curl http://100.102.134.91:11023/v1/health` → `"status":"healthy"`.
- `journalctl --user -u mddb.service --since "2026-12-07 12:00"` on idc03 →
  snapshot request 12:02:59 / completed 13:28:59 brackets the stall.
- Card comms posted with the same summary.

lessons:
- mddb unclean shutdown (SIGKILL after SIGTERM timeout) invalidates the
  binlog → next boot forces a full replication snapshot to followers;
  a single-file snapshot of the whole DB can monopolise the store for
  ~90min and present as status=stalled with databaseWaitSeconds in the
  thousands. Check `journalctl -u mddb.service` for "resynchronise from a
  snapshot" before assuming a DB lock.
- mddb-vector-reindex has TWO distinct failure gates: the mddb
  /v1/health gate (1200s wait, ~20min cycle) and the embed-pool-shim
  /health gate (fast ~11s fail via RestartSec=10). A stopped shim produces
  the high restart count; a stalled DB produces the long cycles.
- mddb-embed-probe's down→up transition is the designed recovery trigger
  for vector-reindex — it fired correctly today; no extra kick needed.
- embed-pool-shim /health `stats` are cumulative since process start;
  `dead_until` epoch timestamps are the reliable per-upstream liveness
  signal, not win counts.
