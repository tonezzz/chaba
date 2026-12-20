# Dispatch outcome — mddb-fork-cms-write-path-backpressure

## What changed

**mddb-fork** (canonical repo on tony-dell, worktree
`~/CascadeProjects/worktrees/mddb-write-backpressure`, branch
`feat/write-admission-backpressure`, commit `38e1a9d0`, base
`embed-storm-resilience @7014ae66` — **pushed to origin** so the image-build
stage can reach it):

1. **Write admission backpressure** — new `write_admission.go`: a slot
   semaphore (`MDDB_WRITE_MAX_INFLIGHT`, default 16, `0` disables) +
   `MDDB_WRITE_ADMISSION_WAIT` (default 5s). Every collection-data write tx
   counts against it: `Server.DBUpdateC`, `Server.DBUpdate`, and — via a new
   `boltx.AdmittedRouter` interface — all component writes (FTS, vectors,
   geo, TTL) across HTTP/gRPC/MCP/GraphQL/internal callers. Past the wait,
   writes are refused with `WriteAdmissionError` → HTTP `503` +
   `Retry-After` + code `WRITE_ADMISSION_SATURATED` (mapped in `bad()`),
   gRPC `UNAVAILABLE` (via `grpcError`), MCP/GraphQL detail (via
   `mcpQuotaContent`). `/health` reports `writeAdmission{inflight,limit,
   refused}`.
2. **Durable embed queue** — new `embedding_spill.go`: parked embed jobs
   append to `<db>.embed-queue` (JSONL; `MDDB_EMBED_SPILL_FILE` override,
   `off` disables), reload into `parked` on `SetSpillPath` (wired in
   `startEmbeddingWorker`), re-`pending.Add`ed for indexing-status
   visibility, and compacted toward the parked set on `releaseParked`.
   Replays are content-hash no-ops; keep-last dedup per (collection, docID);
   corrupt lines skipped. Graceful `Stop()` already drains the queue — the
   spill covers exactly the parked set that restart used to wipe.
3. **Vector checkpoint coverage** — config-only per the 2026-12-20 decision
   doc; rollout runbook written (below). No fork code needed.

Docs: `docs/config.md` env table + `CHANGELOG.md` Unreleased in the fork;
trail/runbook doc in this repo:
`docs/ssot/jobs/mddb/2026-12-20-mddb-write-backpressure-spill-checkpoints.yml`.

## Result / verification

- `go build ./...` clean; `go vet` clean on touched packages.
- New tests pass: `write_admission_test.go` (admit/release/refuse,
  disabled, HTTP 503 mapping, nil-gate passthrough) and
  `embedding_spill_test.go` (round-trip, keep-last dedup + corrupt line,
  compact, worker park→spill→reload, path resolution).
- Targeted regression suite green: `go test -run
  'Embed|Park|Queue|Batch|Boltx|Router|Write|Health|Quota|Tenant'` on
  `services/mddbd` + `internal/boltx` (~38s, ok).
- NOT verified (needs deploy): live 503 behavior under saturation, spill
  reload on a real restart, .ann coverage after quantization pilot.

## How to verify after rollout

- `/health` shows `writeAdmission`; induce saturation → fast 503s instead
  of `elapsed=8m50s` write-timeout pileups.
- Restart mddb-cms with non-empty spill → journal `embed spill: reloaded
  parked jobs from disk`.
- Item-3 pilot per runbook → `<collection>.ann` appears; restart vector
  build time drops as coverage grows.

## spec_coverage

```yaml
spec_coverage:
  - item: "1. WRITE ADMISSION BACKPRESSURE — bounded writer queue or fast 429/503 when saturated"
    status: done
    note: "write_admission.go semaphore on every collection-data write tx; 503+Retry-After/UNAVAILABLE; tested; fork branch pushed @38e1a9d0. Deploy = image build + quadlet, per rollout path."
  - item: "2. DURABLE EMBED QUEUE — persist pending jobs or accept-and-requeue on boot"
    status: done
    note: "embedding_spill.go JSONL spill of parked jobs, reload on boot; covers the wedge-window loss class (queue drains on graceful Stop). Tested."
  - item: "3. VECTOR CHECKPOINT COVERAGE — persist flat indexes or per-collection quantization rollout"
    status: partial
    note: "Config-only path chosen per decision doc; full pilot→recall→fleet runbook in trail doc. Actual PUT collection-config + reindex + restart on idc03 needs a live window and Tony's approval — not done unattended."
```

## Follow-ups / open

- Image build on tony-dell + staged quadlet rollout (idc03 mddb-cms
  first) — needs the usual deploy approval; branch is pushed and ready.
- Item-3 quantization pilot on :11027 (suggest chaba-docs or devin-kb;
  never job-runs) — live-window task, runbook in trail doc.
- Capacity decision (job-runs 553k docs / 39GB on 4 cores) still open —
  backpressure bounds the symptom.

lessons:
- mddb write paths are wider than DBUpdateC: FTS/vector/geo/TTL writes go through boltx.Update + Router — gating only Server.DBUpdateC leaves most write txs ungated; the AdmittedRouter interface is the clean choke point.
- Embed queue vs parked distinction matters for durability: graceful Stop drains the fairq, so only parked jobs need spilling — spilling at park() (not Enqueue) keeps disk IO off the hot write path.
- spillPath default derives from s.Path inside startEmbeddingWorker — worker has no DB handle, so spill wiring must happen at the Server call site, not in NewEmbeddingWorker.
- pending.Tracker.Done without Add is safe ("only updates counters") but reloaded jobs should still be Add()ed or indexing-status lies about pending embeds.
