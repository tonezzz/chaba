# Dispatch outcome — MEM-1855 dig-verify (mddb-ops ingest tx-storm)

Card: `mddb-ops-host-logs-ingest-bbolt-tx-storm-9f2c1a` — commit `b5f04c2` on
`dispatch/20261206-194339-diagnosis-2026-12-06-dig-verif` (4 files, +164/-3).

## What was verified live (idc03, ~19:40-20:10 +07, post-compaction)

- mddb-ops DB now **3.58G** (was 31.2G at dig time; three compactions ran
  today via the maintenance lane). Container CPU **3.3%** (was ~87%).
- Write tx rate sampled over ~11min uptime: **~3-6 tx/s** — the dig's
  ~147 tx/s was a congestion-amplified burst (orphaned timed-out delete
  txs stacking on the single bbolt writer), not steady state. Steady
  ingest math predicts only ~2-4 tx/s.
- `/v1/search` host-logs limit=5: **3.1s** (was >20s; done-condition
  p95 <5s currently met on spot check).
- Fleet shippers all fresh, `failed=0`; host-logs 254,911 docs /
  1.29M meta_indices (~5/doc confirmed); idc03 /home **125G free**.

## Root-cause sharpening

The storm needed the delete path failing to amplify ingest — deletes that
outlive client timeouts still commit server-side and pile orphaned write
txs on bbolt's single writer (same mechanism as the 2026-12-04 collapse).
And the delete path was failing for a concrete, previously unnoticed
reason (below).

## New bug found and fixed

**`prune-old-docs.service` renders `TimeoutStartSec=300`** — the
ssot.jobs.yml entry had no `timeout:` field so render-jobs.py applied
its 5m default. Journal shows every recorded run (Dec-05 catch-up,
Dec-06 09:30) SIGTERMed at exactly 5min; export alone takes ~90-160s.
**The daily retention sweep has never completed since codification** —
this is the concrete "retention delivered but starved" mechanism, and
why host-logs sits at ~255k docs instead of the ~120k the 3d policy
implies.

Changes:
- `ssot.jobs.yml`: `job:prune-old-docs` → `timeout: 3h`; regenerated
  `systemd/generated/idc03/prune-old-docs.service` (TimeoutStartSec=10800).
  **Install after merge on idc03:**
  `render-jobs.py --host idc03 --ids prune-old-docs --install`
- `scripts/ada/prune-old-docs.py`: `sweep_bulk` now deletes in
  500-doc chunks with 1s spacing (`BULK_DELETE_CHUNK/DELAY`) — verified
  in mddb-fork source that `/v1/delete-batch` is ONE bolt tx per call
  regardless of size, so pacing is what yields the write lock.
- Trail: `docs/ssot/jobs/mddb/2026-12-06-ingest-tx-storm-diagnosis.yml`.

## Option disposition (card asked pick/combine)

- **A compact**: done 3× today; regrowth now watched by
  `mddb-ops-growth-check` (MEM-1870, merged PR #321).
- **B ingest rate**: not changed — steady state is ~2-4 tx/s, not the
  storm driver; cadence/granularity tradeoffs raised to Tony.
- **C mddb-side** (verified in mddb-fork @ f4c064f5 on tony-dell):
  per-doc meta index is NOT configurable; real levers are
  `MDDB_STORAGE_LAYOUT=per-collection` (isolates host-logs churn,
  needs offline split+restart) and ingest `options.skipFts` (drops the
  post-batch FTS tx per call; no current consumer keyword-searches
  host-logs). Both are capability/ops tradeoffs → board request raised
  on the card with recommendations (2+3 yes, rest no suggested).
- **D delete path**: fixed via the timeout + pacing above;
  device-telemetry-prune already had the paced-chunk pattern.
- **E search**: improved post-compact; logs-report's full-collection
  scan is inherent (retention window ≈ collection size) — recheck via
  growth-check trend.

## How to verify

- `ssh idc03 'systemctl --user cat prune-old-docs.service | grep
  TimeoutStartSec'` → 10800 after merge + render-jobs install.
- Tomorrow 09:30 +07: `journalctl --user -u prune-old-docs.service` →
  "Finished" + host-logs expired/deleted summary; `/v1/stats` doc count
  should fall ~255k → ~120k over subsequent sweeps.
- Tx rate: `/metrics` `mddb_db_write_transactions_total` delta —
  healthy ≈2-6/s; >50/s sustained = storm.

## Open items

- Board request pending on the card for options B1/B4/C(i)/C(ii)
  (per-collection layout, skipFts, interval, batch size).
- Done-condition items needing 7d observation tracked by
  mddb-ops-growth-check daily reports.

lessons:
- ssot.jobs.yml jobs with no `timeout:` render TimeoutStartSec=300 (5m
  default) — any job needing >5min silently dies daily; check the
  rendered unit, not manifest intent.
- journalctl --user -u <unit> --since today shows only today — check a
  multi-day window before claiming a timer never ran.
- mddb /v1/delete-batch and /v1/ingest are ONE bbolt tx per HTTP call
  regardless of doc count — pace calls, not just chunk size.
- Block-style YAML notes: any ': ' inside note text breaks the file —
  use ' — ' mid-sentence.
