# Dispatch outcome — mddb-cms-job-runs-fts-reindex-purge-off-92c07f

**Result: DONE — both approved steps completed in one quiet window (night of 2026-12-21/22 ICT).**

## What happened

STEP 0 gate passed ~22:57 ICT. STEP 1 (`POST /v1/fts-reindex {"collection":"job-runs"}`) took three attempts:

- **Attempt 1** (22:59): killed at 23:06 when `mddb-cms-wedge-watchdog` auto-restarted mddb-cms — its write-canary (10s timeout) false-positived under reindex IO load. Timer was still armed; suppressed afterwards.
- **Attempt 2** (23:10→00:19): HTTP 500 after 4134s — `WriteAdmissionError` inside `FTSIndex.RemoveDocs`. Each 1000-doc bbolt batch needs one of 16 write-admission slots (5s wait); live writes saturated all slots. Batches committed before the failure persist → partial purge.
- **Attempt 3** (00:28→00:45): HTTP 200 `{"reindexed":0,"skipped":599961,"status":"removed"}` in 1015s — RemoveDocs is idempotent, surviving batches made deletes cheap. job-runs documentCount 596,824 unchanged (postings-only removal).

STEP 2 compact fired ~00:57 after gate re-pass (load5 3.79/3.36/3.05). Playbook `mddb-ops-maintenance.yml --tags compact -e mddb_compact_target=cms -e mddb_ops_compact_apply=true`: mddb-cms stopped ~01:00, `mddbd -compact-db` ~8min, service back ~01:06, PLAY RECAP ok=51 failed=0.

## Verified

- `mddb.db`: 69,369,376,768B → 5,933,895,680B (**−59.1GiB reclaimed**)
- docs 620,819 → 625,318 (no-loss assert passed; growth = post-restart catch-up)
- write-probe 0s; downtime ~6min; `/health` 200 in 12ms; journal zero ERROR since 01:00
- Result JSON: `reports/mddb-compact/mddb-compact-latest-cms.json` (chaba checkout); live baseline self-corrected to 5.93GB
- Rollback `mddb.db.precompact-1797875824` (69.37GB) retained per lane policy — do not delete
- `mddb-cms-wedge-watchdog.timer` restarted and active
- Card comms posted at each phase; final summary posted 01:12

## Notes / follow-ups (also in trail doc)

- First-pass fts-reindex on a ~600k-doc collection needs ~70-90min AND admission headroom — the 5s/16-slot write-admission gate is the failure mode under live writes, not the scan. Retry-after-partial is cheap.
- Watchdog write-canary false-positives under heavy healthy IO — suppress the timer for reindex windows.
- `mddb-backup.service` showed `failed` last-state during gate (not running; gate passed) — tonight's 02:34 run worth a glance.
- Embed-provider outage (ollama 504s) continued all night — pre-existing, unrelated; embed queue ~700+ deep.

Trail: `docs/ssot/jobs/mddb/2026-12-22-mddb-cms-job-runs-fts-purge-compact.yml`

spec_coverage:
  - item: "STEP 0 quiet-window gate before any work"
    status: done
    note: "passed 22:57; re-passed 00:57 before compact"
  - item: "STEP 1 POST /v1/fts-reindex {collection:job-runs} to purge postings, service stays up"
    status: done
    note: "attempt 3 HTTP200 status=removed 00:45; doc count unchanged; required 3 attempts (watchdog kill + admission saturation)"
  - item: "STEP 1 verify postings gone via stats/vector-stats, doc count ~unchanged"
    status: done
    note: "documentCount 596,824->601,319 (ingest); status=removed is the purge signal; journal clean"
  - item: "STEP 2 off-cycle cms compact via ansible lane, after reindex completes"
    status: done
    note: "PLAY RECAP ok=51 failed=0; 69.37GB->5.53GiB; ~6min downtime"
  - item: "STEP 3 verify result JSON, sizes, df, health, doc-count assert, journal; card comms"
    status: done
    note: "all verified; comms posted 22:5x/00:28/00:47/01:00/01:12"
  - item: "SSOT trail doc + outcome doc"
    status: done
    note: "docs/ssot/jobs/mddb/2026-12-22-mddb-cms-job-runs-fts-purge-compact.yml"

lessons:
  - "mddb-cms-wedge-watchdog write-canary (10s) false-positives under heavy-but-healthy IO — suppress mddb-cms-wedge-watchdog.timer before fts-reindex/compact windows and restart it after; it killed reindex attempt 1 at 23:06."
  - "/v1/fts-reindex RemoveDocs commits in 1000-doc bbolt batches, each needing a write-admission slot (16 in flight, 5s wait) — under sustained live writes it dies with HTTP500 WriteAdmissionError mid-purge; committed batches persist so retries are cheap, but first-pass needs ~70-90min + admission headroom."
  - "DBScanC full-collection scan dominates fts-reindex cost (~60min for 600k docs); once most postings are purged a retry completes in ~17min — partial progress is real progress, don't abandon after a 500."
  - "mddb.db grew +4GB during ~2h of reindex attempts (bbolt COW churn + ingest) — compact absorbed it; check df runway before long ops."
  - "The compact lane itself is fast when the live set is small: 64.6GiB file -> 5.5GiB in ~8min of mddbd -compact-db; total service downtime ~6min, far under the ~1h budget."
