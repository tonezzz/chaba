# Dispatch outcome — mddb-fork-vector-skip-embed-skip-collections (attempt 2, con01)

## Situation found

Attempt 1 (`devin-task-20261221-184130`) was declared dead by merge-sweep at
18:42 and retried as this session — but the attempt-1 process (PID 686971)
was actually still alive and mid-implementation in
`~/CascadeProjects/worktrees/mddb-vector-skip`. Two live sessions on one card
meant a commit race on the same mddb branch, so this session deliberately did
NOT touch the implementation files attempt 1 was editing. Attempt 1 landed
the feature commit; this session verified it, added the missing allowlist
classification, and wrote the deploy-handoff trail.

## What changed

**mddb-fork** (`feat/vector-skip-embed-skip-collections`, pushed to BOTH the
github `fork` remote and the `tony-dell` canonical remote):

- `eb84aad3 feat(vector): skip embed-skipped collections at the vector index`
  (attempt 1): `vectorIndexSkipped()` = `MDDB_EMBEDDING_SKIP_COLLECTIONS` ∪
  `MDDB_VECTOR_SKIP_COLLECTIONS` (new, additive, same `*`-prefix syntax).
  Guards at every layer: `loadVectorIndex` filters skip-listed collections
  out of the load counts (stored vectors never read; counts kept for
  `sweepCheckpoints` so .ann checkpoints survive), `loadCollectionVectors`
  early-return, `indexChunkWhere` write-path choke point (worker,
  replication, reindex, startup load), `summaryIndex.add` (covers summary
  AND image indexes), `flatIndexer.IndexChunk`, `reindexVectors` +
  `handleVectorReindex` refusal, and `addVectorCounts` stats filter (covers
  /v1/vector-stats, /v1/stats, gRPC, MCP, GraphQL in one place).
  `vector_skip_test.go` covers matcher, load-absence, write-path,
  stats-zero and reindex-refusal. `docs/config.md` + `CHANGELOG.md` updated
  (EMBEDDING_SKIP was previously undocumented).
- `00554d29 chore(config): classify write-admission/spill env knobs in
  the allowlist` (attempt 1): the suite's `TestEveryConfigKeyIsClassified`
  failure was the allowlist gap — attempt 1 saw my `9cf3b79b` already
  covered the skip vars and classified the remaining writegate knobs
  (`MDDB_WRITE_MAX_INFLIGHT`, `MDDB_EMBED_SPILL_FILE`, …) on top.

**chaba repo** (this dispatch branch):

- `stacks/idc03/mddb-cms/mddb-cms.container`: comment above
  `MDDB_EMBEDDING_SKIP_COLLECTIONS=job-runs` documenting that job-runs is
  now covered by the vector-index skip too (no env change needed).
- `docs/ssot/jobs/mddb/2026-12-21-mddb-vector-skip-embed-skip.yml`: full
  trail — semantics, deploy handoff (image build precedent, repin, restart,
  verify, rollback), verification status.

## Result

- Code: committed + pushed — branch head `00554d29` on github
  `tonezzz/mddb` and `tony-dell:CascadeProjects/mddb-fork` (the canonical
  checkout deploy builds from). Deploy itself is the separate step the card
  reserves for Tony/quiet window — NOT done here.
- Tests: all new `vector_skip_test.go` tests pass; `go build` clean; FULL
  `go test .` suite GREEN at `00554d29` — `ok mddb 471.092s` in the
  golang:1.27.4-alpine container (attempt 1's earlier 10-minute command
  timeout was just the cap, not a hung test; the one real failure it
  surfaced — `TestEveryConfigKeyIsClassified` on the unclassified skip
  env vars — is fixed on the branch by `9cf3b79b` + `00554d29`).
- Expected deploy effect: job-runs (~331k stored vectors) absent from the
  vector load — boot drops ~4min; `/v1/vector-stats` shows
  `embedded_documents: 0` for job-runs; stored vectors and .ann checkpoints
  untouched, so lifting the env restores the index.

## How to verify

1. `cd ~/CascadeProjects/worktrees/mddb-vector-skip && git log --oneline -3`
   → `00554d29`, `9cf3b79b`, `eb84aad3` on
   `feat/vector-skip-embed-skip-collections`.
2. `git ls-remote tony-dell feat/vector-skip-embed-skip-collections` →
   `00554d29`.
3. Deploy dispatch: follow `deploy_handoff` in
   `docs/ssot/jobs/mddb/2026-12-21-mddb-vector-skip-embed-skip.yml`; after
   restart, journal must show `collections excluded from the vector index
   by the skip list` with `collections=[job-runs]` and no `built from the
   stored vectors` line for job-runs.

## spec_coverage

```yaml
spec_coverage:
  - item: "vector-index skip for embed-skip collections in services/mddbd (load AND write path; skipped collection behaves as if it has no vector index)"
    status: done
    note: "eb84aad3 — loadVectorCount filter + indexChunkWhere/summaryIndex.add/flatIndexer guards + reindex refusal; stats report 0 embeddings"
  - item: "env-driven, no per-collection config; document that job-runs is covered via MDDB_EMBEDDING_SKIP_COLLECTIONS"
    status: done
    note: "union semantics EMBEDDING_SKIP ∪ VECTOR_SKIP; config.md + CHANGELOG + container comment + jobs trail doc"
  - item: "unit test: skip-listed collection absent from loaded index set; existing vector tests stay green"
    status: done
    note: "vector_skip_test.go covers load-absence/write-path/stats/reindex; full go test . GREEN at 00554d29 (ok mddb 471.092s, golang:1.27.4 container) after the allowlist commits fixed TestEveryConfigKeyIsClassified"
  - item: "deploy: build image, repin quadlet, restart mddb-cms, verify journal/health/search/vector-stats"
    status: not-done
    note: "explicitly out of scope for the coding dispatch — deploy_handoff runbook written for the separate deploy step"
```

lessons:
- merge-sweep can declare a live dispatch dead while its process still runs — before retrying card work, check `ps` for the prior task's devin PID and its run log; a "zero-commit" verdict may be premature.
- When two sessions share one card, the loser should verify + document rather than edit the same files — commit races on a shared worktree are worse than duplicated effort.
- mddb fork env knobs belong in services/mddbd/config_allowlist.go (cfgPublic) — new MDDB_* vars otherwise show unclassified in /v1/config audit.
- The mddb fork's github remote needs SSH (git@github.com:tonezzz/mddb.git) for push; the https remote has no stored credentials on con01. tony-dell remote (tony-dell-m2m:...) is the canonical build host.
