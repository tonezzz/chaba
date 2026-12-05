# Dispatch outcome — mddb-ops write-path degradation (reads fast, deletes hang)

Card: `mddb-ops-write-path-degradation-reads-fa-27ac71` (ref MEM-1840)
Date: 2026-12-05. Mode: unattended dispatch, read-only diagnostics + one
throwaway probe collection. No deploys, no commits to default branch.

## What was found

**The DELETE path on mddb-ops (idc03 :11026) is structurally slow — not
wedged, and not host-load related.** Reads stayed ~5ms throughout.

Evidence:

- **Safe probe** (throwaway collection, 31 docs, same script per bank):

  | bank | ingest | add | delete-batch-31 |
  |---|---|---|---|
  | :11026 mddb-ops (idc03) | 1.01s | 1.25s | **57.4s (~1.9s/doc)** |
  | :11023 leader (idc03, same host load) | 0.15s | 0.06s | 9.8s (~0.32s/doc) |
  | :11027 cms (idc03) | 0.08s | 0.02s | 0.82s |
  | :11025 ops (idc02) | 0.07s | 0.01s | 0.16s |

- **Root cause (mddb-fork `upgrade/2.18.10`, the branch the deployed
  `2.18.10-merge` image is built from):** `handleDeleteBatch` loops
  `deleteDocumentInternal` **per document** — each doc is its own
  `bolt.Update` tx (docs/bykey/rev/idxmeta + binlog) plus payload,
  vector, FTS, geo, TTL, cache, webhook and SSE cleanup. On :11026 the
  DB is **18.7G** with `MDDB_FREELIST_SYNC=true`, so every one of those
  N commits rewrites the freelist; host-logs alone has 330k docs and
  **1.66M meta indices**. The gRPC `BatchDeleter` already does all
  deletes in ONE tx but is unreachable via HTTP (gRPC disabled) and
  skips index cleanup — that is the real fix to port.
- **deleteWhere is worse:** `RunWhere` re-scans the whole collection
  meta index on every call, deletes per-doc up to `limit`, and
  `handleWhere` does **not** call `liftWriteDeadline` — a call over
  300s loses its response. This is the prune-old-docs 09:30→13:52 hang.
- **Proximal load:** a manual 475k-key host-logs drain
  (`~/mddb-ops-drain-out-20261204`, pid 2299498 on idc03,
  `/tmp/host-logs-drain.py delete --chunk 200 --delay 1`) has run ~23h:
  320k/475k sent, deleted=318,888, throughput decayed 23/s→4/s. It
  owns the single bbolt writer, so every retention delete-batch queues
  behind it. ETA ~11h for the remainder.
- **Host state:** CPUWeight=2000/IOWeight=2000 verified live (governance
  OK); MemoryMax=2GiB (peak 1.5G); disk 77% — includes a stale **62G**
  `mddb.db.precompact-20261204` next to the live 18.7G `mddb.db`.
  iostat: ~200MB/s writes, 2-3.5k small-read IOPS, CPU ~54%user/40%sys,
  iowait <1% — syscall/page-fault bound, not IO-wait bound.
- **The 04:20 prune failure** additionally overlaps the 04:30 daily
  mddb-ops restart — in-flight delete-batch was killed mid-write
  (RemoteDisconnected), then retried into warmup.
- Deployed image **does** have `liftWriteDeadline` on delete-batch
  (verified on `origin/upgrade/2.18.10`) — the earlier suspicion that
  the 300s fix might be missing is disproved; client timeouts are the
  only bound on that path.

## Recommended fixes (ranked, in trail doc)

1. Let the drain finish (~11h); optionally SIGSTOP it during the
   04:20/09:30 retention windows if alerts recur.
2. Post-drain: offline compact (`mddb-ops-maintenance.yml --tags
   compact`) to shrink 18.7G + rebuild freelist; then remove the 62G
   `.precompact` leftover after verifying backup policy.
3. mddb-fork: single-tx batch commit for HTTP `/v1/delete-batch`
   (BatchDeleter.commitDelete shape) with per-doc index cleanup
   post-commit.
4. prune-old-docs: off `deleteWhere` on host-logs-scale collections —
   use `/v1/export` + `/v1/delete-batch` exact keys; add pacing/sleeps
   to prune.py chunks.

## Deliverables

- Trail: `docs/ssot/jobs/ops/2026-12-05-mddb-ops-write-path-degradation.yml`
- Card comms: full diagnosis posted to the card.
- Probe collections `devin-probe-deletepath-*` were fully deleted
  (verified via search=0 on :11026; same on other banks).

## How to verify

- Re-run the 31-doc delete-batch probe on :11026 — expect <5s after
  drain + compact (leader parity ~0.3s/doc).
- `tail ~/mddb-ops-drain-out-20261204/drain.log` on idc03 for drain rate.
- Next timer-alert runs (04:20 / 09:30) should pass post-compact.

lessons:
- mddb HTTP /v1/delete-batch is N separate bbolt write txs, not one — on a big DB with MDDB_FREELIST_SYNC=true every doc pays a freelist rewrite; per-doc delete cost scales with DB size, not doc size.
- deleteWhere re-scans the whole collection meta index per call AND does not lift MDDB_HTTP_WRITE_TIMEOUT — unusable on 300k+ doc collections; use /v1/export + /v1/delete-batch exact keys for bulk.
- The fast single-tx delete path (BatchDeleter.commitDelete) exists but is gRPC-only and skips FTS/vector/geo/payload cleanup — check index-residue before wiring it to HTTP.
- Manual nohup drains on idc03 (~/mddb-ops-drain-out-*) keep running for a day+ and own the single bbolt writer — always check `pgrep -af drain` before attributing write-path degradation to a server bug.
- Deployed image tag (2.18.10-merge) does not tell you the branch — verify handler code on origin/upgrade/2.18.10 before claiming a fix is missing.
