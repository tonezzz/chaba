# Dispatch outcome — delete-mddb-ops-precompact-20261206-rollback (MEM-1872)

**Result: no deletion — correctly gated.** The card's spec forbids
deletion before Sun 2026-12-13 00:00 +07 (7 stable days post the
2026-12-06 compactions); this dispatch ran 2026-12-08 ~22:00 +07 (day
2/7). The emergency early-delete clause ("/home free < 50G") was also
not met: idc03 `/` (= `/home`, single `/dev/sda1` mount) shows 53G
avail. All probes were read-only; nothing on idc03 was mutated.

## Pre-flight audit (all verified live)

1. **Health**: `GET http://100.102.134.91:11026/health` → 200,
   `{"status":"healthy","durable":true,"mode":"wr"}`.
2. **Docs**: `/v1/stats totalDocuments=426,241` vs baseline ~310,698 =
   **+37% growth** — spec tolerates growth (only >5% shrink requires
   investigation). Driven by host-logs ingest (398,597 docs). Caveat:
   stats were ~13h cached (`statsAgeSeconds=47612`).
3. **Backups**: ≥2 post-compaction ops backups exist
   (`mddb-ops-20261206-1813.db.gz`, `mddb-ops-20261207-0230.db.gz`) —
   **but the service regressed**: both 2026-12-08 runs were killed at
   the 90min `TimeoutStartSec` after finishing only the main-mddb leg;
   no `mddb-ops-20261208-*.db.gz`. Structural: ops DB regrew 3.1G→21.8G
   (~7.8G/day) so its backup leg no longer fits the window. Filed as
   **MEM-2122** `mddb-backup-service-starved-by-90min-cap-2dea1d`.
4. **df reclaim**: N/A — nothing deleted.

## Scope correction (important)

The card expected ~38G across three `mddb.db.precompact-*` files.
**Only `mddb.db.precompact-1796536549` (3.0G) remains** — the compact
lane's keep-newest-1 retention (MEM-1868,
`ansible/playbooks/mddb-ops-maintenance.yml` compact post-step)
auto-pruned the 31G and 3.77G rollbacks during the Dec-6 compactions.
Actual remaining reclaim is ~3G, not ~38G.

## Why no early delete despite disk pressure

53G avail > 50G threshold. But trajectory is bad: ops DB +~7.8G/day +
~6G/night backup churn means `/` will likely cross <50G within a day or
two — at which point the emergency clause authorizes deletion of
whatever `.precompact-*` exists (still only ~3G; the mass is the
regrown live DB, covered by MEM-1840-lineage cards).

## Re-arm path (durable)

- Board request `post-gate-redispatch` raised on the card with options:
  `queue-now` (action:queue, suggested — next dispatch re-verifies the
  gate), `hold-sunday` (action:hold), `close` (action:close).
- Auto-dispatch will NOT re-send this card (wave ledger is durable),
  so the request is the re-arm mechanism.
- Timing note for the post-gate run: `mddb-ops-compact.timer` fires
  Sun 2026-12-13 **06:30 +07**, after the 00:00 gate — deleting before
  it removes the current 3G rollback; the compaction then leaves a new
  ~3G rollback on its own 7-day clock (→ 2026-12-20).

## Deliverables

- `docs/ssot/jobs/mddb/2026-12-08-precompact-rollback-gate-preflight.yml`
  — full audit trail (this commit).
- Card comms: pre-flight audit posted; request `post-gate-redispatch`
  open awaiting Tony.
- New card **MEM-2122**: mddb-backup starvation (high priority).

## How to verify

- Card comms + open request on
  `delete-mddb-ops-precompact-20261206-rollback` via board-api.
- `ls -lh ~/.config/containers/mddb-ops/data/` on idc03 — one
  `mddb.db.precompact-1796536549` (3.0G) still present.
- `journalctl --user -u mddb-backup.service --since 2026-12-08` on
  idc03 — two timeout kills; `~/mddb-backups/` lacks
  `mddb-ops-20261208-*`.

lessons:
- auto_dispatch_batch.py queues backlog cards without parsing
  spec-embedded date gates, and its ledger never re-sends — time-gated
  cards need a board request with an action:queue option as the re-arm
  path, or they die in review.
- The compact lane's keep-newest-1 precompact retention (MEM-1868)
  silently shrinks deletion-card scope: always `ls` the data dir at
  dispatch time instead of trusting the card's file list/size.
- systemd `Result=success` misled the timer-sentinel into auto-resolving
  timer-alert-idc03-mddb-backup while journal showed ExecMainStatus=15
  timeout kills — verify backup success by artifact files in
  ~/mddb-backups, not unit Result.
- bbolt regrowth can be violent: mddb-ops went 3.1G→21.8G in ~57h after
  compaction, which both broke the 90min backup window and will trip
  the <50G emergency clause within ~a day at current trajectory.
