# Dispatch outcome — mddb-fork: route HTTP /v1/delete-batch through BatchDeleter + batched afterDelete

Card: `mddb-fork-route-http-v1-delete-batch-thr-904ac2` (ref MEM-3288, attempt 2)
Date: 2026-12-29. Host: mn01. Mode: unattended dispatch — no push, no deploy.

Attempt 1 died in ~42s before writing code (idc02 worktree was clean); this
attempt did the full implementation in a local clone of mddb-fork at
`.dispatch-scratch/mddb-fork` (gitignored scratch inside this worktree).

## What changed (mddb-fork, branch `fix/delete-batch-batched-afterdelete`, commit `7556bab3`, base `d06757e9`)

- `services/mddbd/http_handlers_delete.go` — `handleDeleteBatch` now builds
  `[]*proto.DeleteDocument` and calls `NewBatchDeleter(s, 8).ProcessBatchDelete`,
  the same path gRPC and MCP already used. Response shape
  `{deleted, notFound, not_found, failed, errors}` preserved.
- `services/mddbd/batchdelete.go` — `commitDelete` marks each committed doc
  (`deleted` flag) and, after the single KV transaction, calls the new
  `afterBatchDelete`. `DeletedDoc` gained `OldDoc` (retained only when
  `MDDB_TRIGGERS=true`, so delete-trigger evaluation keeps working without
  holding a whole batch in memory). `lookupDocument` switched `unmarshalDoc`
  → `loadDoc`, which also fixes lookups of JSON-serialized documents.
- `afterBatchDelete` runs the cleanup `deleteDocumentIf`/`afterDelete` perform
  per doc, with bolt-backed stores batched at 1000 docs/tx:
  `dropBatchVectors` → `TTLManager.RemoveDocs` → automation triggers (goroutine,
  triggers-enabled only) → per-doc `deleteDocPayload` + `invalidateDocReadCaches`
  → `FTSIndex.RemoveDocs` → `GeoStore.DeleteDocs` → per-doc GeoIndex/GeoHashIndex
  removes + `WebhookManager.Fire("doc.deleted")` + `SSEHub.BroadcastWithAuth`.
- New batched store methods: `VectorStore.DeleteDocs` (+`deleteVectorDocInTx`:
  legacy, `vsum`, `vimg`, `docID#` chunk keys), `GeoStore.DeleteDocs`,
  `TTLManager.RemoveDocs` (shared `removeInTx`), `Server.deleteImageBytesBatch`.
- New tests: `batchdelete_fts_test.go` (BatchDeleter + HTTP handler FTS/TTL
  regression) and `batchdelete_bench_test.go` (before/after benchmark).

## Result

- **Latent bug fixed:** `BatchDeleter.commitDelete` never ran `afterDelete`, so
  gRPC/MCP batch deletes orphaned FTS postings, TTL entries, geo points,
  vectors, image bytes and external payloads. The shared path now covers every
  transport.
- **Local bench, 500 docs** (`go test -bench BenchmarkDeleteBatch -benchtime=2x`):
  per-doc loop 167.7 ms/op (~2,981 docs/s, 57.4 MB alloc) → BatchDeleter
  10.2 ms/op (~48,868 docs/s, 3.7 MB alloc): **~16x faster, ~16x fewer
  allocations** on local disk. On the 25G ops bank with
  `MDDB_FREELIST_SYNC=true` each commit also rewrites the freelist, so the
  live gap should be larger — but the live bench needs an image build +
  deploy, which is gated (see spec_coverage).
- **Tests:** `go build ./services/mddbd` OK (`GOMEMLIMIT=1200MiB` — mn01's
  earlyoom kills unconstrained compiles ~2 GB RSS); `go vet` clean on all
  touched packages. All delete-path tests pass: `TestBatchDeleter_*` (9),
  `TestBatchDeleteRemovesDerivedEntries`, `TestDeleteBatchHandlerRemovesFTSEntries`,
  `TestDeleteBatchAnswersNotFoundInCamelCaseAndKeepsTheAlias`,
  `TestMCPDeleteBatchAnswersNotFoundInCamelCase`, `TestDeleteHandlersRefuseAndReport`;
  package tests for `internal/{ttl,geo,vector,fts}` pass; the broad mddbd
  `Delete|TTL|Geo|Vector|FTS|Collection|Batch` sweep passes when run from
  `services/mddbd` (earlier failures were CWD-relative missing fixtures, not
  regressions).

## Semantic deltas worth knowing

- Duplicate `(key,lang)` pairs in one batch both count as `deleted` (parallel
  lookup sees the doc twice; the second bbolt `Delete` is a no-op) where the
  old sequential loop reported the second as `notFound`. Idempotent and
  cosmetic — gRPC/MCP already behaved this way.
- `deleteDocPayload` now runs post-commit rather than inside the KV tx (the
  file's own comment warns against network calls inside open bbolt txs); a
  payload-backend failure is warn-logged like `cleanUpDeletedCollection`
  instead of failing the doc — the index delete already committed.
- Per-doc error strings gain a `key/lang:` prefix.

## Deliverables

- mddb-fork branch `fix/delete-batch-batched-afterdelete` @ `7556bab3` in the
  local clone `.dispatch-scratch/mddb-fork` (not pushed — dispatch mode).
- Apply-ready patch: `docs/ssot/jobs/ops/2026-12-29-mddb-delete-batch-batchdeleter.patch`
  (`git am` on the mddb repo; `reports/` is gitignored so the patch lives
  beside the jobs trail per the docs/ssot/jobs/*.patch convention).
- Trail: `docs/ssot/jobs/ops/2026-12-29-mddb-delete-batch-batchdeleter.yml`.

## How to verify / land

1. `git -C <mddb checkout> am docs/ssot/jobs/ops/2026-12-29-mddb-delete-batch-batchdeleter.patch`
   (or fetch branch `fix/delete-batch-batched-afterdelete` once pushed).
2. `cd services/mddbd && GOMEMLIMIT=1200MiB go test -run 'Delete|Batch' .`
3. Build image, bump the mddb-ops quadlet (`localhost/mddb:2.19.14-quantpersist`
   → new tag), restart, then re-run the 500-doc delete-batch probe on
   idc03 :11026 — expect the ~193s/batch collapse to drop toward single-digit
   seconds (10-100x per spec).

spec_coverage:
  - item: "(1) point handleDeleteBatch at BatchDeleter"
    status: done
    note: "http_handlers_delete.go calls NewBatchDeleter(s,8).ProcessBatchDelete; shape {deleted,notFound,not_found,failed,errors} preserved"
  - item: "(2) batched afterDelete — FTSIndex.RemoveDocs + TTL/geo/cache/search-cache; webhook+SSE per doc or batch-event"
    status: done
    note: "afterBatchDelete batches FTS/TTL/geo/vector/image-bytes at 1000-doc txs; per-doc payload/cache-invalidate/webhook/SSE; search-cache bumped once per batch + per-doc read-cache invalidation"
  - item: "(3) preserve response shape and not-found semantics"
    status: done
    note: "camelCase+snake_case aliases kept; not-found counted via Found flag; missing key/lang still failed"
  - item: "(4) fix latent bug — commitDelete skips afterDelete (gRPC/MCP orphan FTS/TTL/geo)"
    status: done
    note: "afterBatchDelete runs for every ProcessBatchDelete caller; regression test asserts FTS+TTL entries removed"
  - item: "VERIFY: bench delete-batch 500 docs before/after on idc03 ops bank; expect 10-100x"
    status: partial
    note: "local bench shows ~16x (167.7ms->10.2ms/500 docs); live idc03 bench gated on image build+deploy — not permitted in dispatch mode"
  - item: "run existing batchdelete/document_delete tests + add FTS-removal regression test"
    status: done
    note: "all targeted tests pass; batchdelete_fts_test.go added (BatchDeleter + HTTP handler)"

lessons:
  - mn01 has ~2GB free RAM: `go build`/`go test` compiles get OOM-killed by earlyoom — always run with `GOMEMLIMIT=1200MiB`.
  - mddb package tests use CWD-relative fixtures (testdata/, ../../test/) — run the test binary from `services/mddbd`, not the repo root, or you get phantom missing-fixture failures.
  - mddb-fork is not checked out on dispatch hosts; clone into `.dispatch-scratch/` (gitignored) and export the result via `git format-patch` into `docs/ssot/jobs/<domain>/` (tracked; `reports/` itself is gitignored) — the clone never merges.
  - BatchDeleter.commitDelete's single-tx design means `deleteDocPayload` (a network call for external backends) must stay post-commit — storage_route.go warns against backend calls inside open bbolt txs.
