# Dispatch outcome — mddb-fork-vector-skip-embed-skip-collections

Card: `mddb-fork-vector-skip-embed-skip-collections` (chaba board)
Dispatch worktree: `dispatch-wt-20261221-184130-goal-in-the-mddb-fork-checkout`
Date: 2026-12-21

## What changed

### mddb-fork (the code change — DONE, pushed)

Repo: fork of tradik/mddb. Work done in con01 worktree
`~/CascadeProjects/worktrees/mddb-vector-skip`, branch
`feat/vector-skip-embed-skip-collections`, based on
`feat/write-admission-backpressure @38e1a9d0` (the deployed
`localhost/mddb:2.19.14-writegate` source line).

Commits on the branch (HEAD `00554d29`):

- `eb84aad3` feat(vector): skip embed-skipped collections at the vector index
- `9cf3b79b` chore(config): classify embedding/vector skip-list env knobs
- `00554d29` chore(config): classify write-admission/spill env knobs
  (pre-existing gap from the writegate base, fixed so
  `TestEveryConfigKeyIsClassified` passes)

Pushed to BOTH remotes: `tony-dell` (tony-dell-m2m:~/CascadeProjects/mddb-fork)
and github `fork` (github.com:tonezzz/mddb, via ssh — the https remote has
no creds on con01). `feat/write-admission-backpressure @38e1a9d0` was also
pushed to the github fork this dispatch — it had been tony-dell-remote-only,
a flagged durability risk.

Semantics implemented (env-driven, no per-collection config):

- `MDDB_EMBEDDING_SKIP_COLLECTIONS` (existing, comma list, `*` prefix) now
  ALSO excludes collections from the vector index — a skipped collection
  behaves as if it has no vector index at all.
- New optional `MDDB_VECTOR_SKIP_COLLECTIONS` overrides/extends the list
  (same syntax) for collections that should skip vectors but not embeddings.
- Excluded everywhere vectors are touched: `loadVectorIndex` (the ~4min
  bbolt scan on boot), `loadCollectionVectors`, per-write `indexChunkWhere`
  (covers embedding worker, replication applier, reindex, startup load —
  the single choke point), `reindexVectors` (400/ error on skipped),
  `flatIndexer.IndexChunk` (worker fallback), `summaryIndex.add`
  (covers summary AND image indexes for load/replication/worker/reindex),
  `addVectorCounts` (so `/v1/vector-stats`, gRPC, MCP and GraphQL stats all
  report the collection as unembedded), and `/v1/vector-reindex` handler.
- Stored vectors in bbolt are NOT deleted — "stored vectors untouched" is
  logged at load; skipping is index-level only (reversible by unsetting
  the env). Checkpoint sweep still sees full counts so checkpoints survive.
- `docs/config.md` + `CHANGELOG.md` updated in the fork.

New test file `services/mddbd/vector_skip_test.go` (6 tests): skip-listed
collection absent from loaded index set, write-path skip, stats reporting,
reindex refusal, matcher unit tests.

### chaba worktree (docs/config — committed locally, NOT pushed)

Commit `895f1d9b4e8` on `dispatch/20261221-184130-goal-in-the-mddb-fork-checkout`:

- `stacks/idc03/mddb-cms/mddb-cms.container` — comment above
  `MDDB_EMBEDDING_SKIP_COLLECTIONS=job-runs` documenting that the fork's
  vector-skip covers job-runs once the next image ships, and that
  `MDDB_VECTOR_SKIP_COLLECTIONS` can add more.
- `docs/ssot/infrastructure/ssot.services.yml` — corrected stale image-tag
  comment (was `quantpersist`, actually `writegate` since 2026-12-20);
  noted "vector-skip build pending". Image tag itself unchanged — deploy
  is a separate step.
- `docs/ssot/jobs/mddb/2026-12-21-mddb-vector-skip-embed-skip.yml` — trail
  doc: semantics, verification, deploy runbook, followups.

## Result / verification

- `go build` clean; targeted suites green in the golang:1.27.4-alpine
  container (con01 has no host Go):
  - All 6 `vector_skip_test.go` tests PASS, including
    `TestLoadVectorIndexSkipsListedCollections` which logs
    `collections excluded from the vector index by the skip list;
    stored vectors untouched collections=[job-runs]` and loads
    `collections=1`.
  - `TestEveryConfigKeyIsClassified` PASS after the allowlist commits.
  - `TestVectorPersistRebuildsWhatCannotBeVerified` PASS in isolation
    (2.15s) — it was NOT the cause of the suite timeout.
  - FULL `go test .` suite: **PASS — `ok mddb 471.092s`** with
    `-timeout 25m` in golang:1.27.4-alpine. (An earlier run hit the
    default 10m `-test.timeout` mid-suite on a cold cache; warm-cache
    run completes in ~8min. All fixture/doc tests pass — the
    `docs/API.md`/`testdata` paths resolve fine from services/mddbd.)
    The only real failure found and fixed was the config-allowlist
    classification (9cf3b79b + 00554d29).

## How to verify (deploy — SEPARATE STEP, not done here)

Deploy needs Tony/a quiet window; runbook is in the trail doc
`docs/ssot/jobs/mddb/2026-12-21-mddb-vector-skip-embed-skip.yml`
(`deploy_runbook:`). Short version, on tony-dell:

1. `git -C ~/CascadeProjects/mddb-fork worktree add
   ~/CascadeProjects/worktrees/mddb-vector-skip-deploy
   feat/vector-skip-embed-skip-collections`
2. `cd services/mddbd && CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -o
   mddbd-linux-amd64 .`
3. `podman build -f Dockerfile.release --build-arg TARGETARCH=amd64 -t
   localhost/mddb:2.19.14-vectorskip .` (context = services/mddbd)
4. `podman save | ssh idc03 podman load`
5. Repin `Image=` in live `~/.config/containers/systemd/mddb-cms.container`
   on idc03 + `stacks/idc03/mddb-cms/mddb-cms.container` + ssot.services.yml;
   `systemctl --user daemon-reload && restart mddb-cms.service`.
6. NO new env needed — `MDDB_EMBEDDING_SKIP_COLLECTIONS=job-runs` already
   set on the quadlet and now covers the vector index too.

Post-restart checks: journal shows NO job-runs line under vector-index
load (look for `collections excluded from the vector index ...
collections=[job-runs]`); `/health` 200; `/v1/vector-stats` no longer
counts job-runs documents; `/v1/search` job-runs meta-filtered listing
still 200; poll `indexProgress`/`index_ready` — warmup can exceed the
watchdog wait (known pitfall).

Expected win: the ~4min bbolt vector scan of ~331k job-runs legacy vectors
on every mddb-cms boot is skipped; job-runs stored vectors remain in bbolt
untouched (reclaim is a separate retention-track question).

## Spec coverage

```yaml
spec_coverage:
  - item: "Read MDDB_EMBEDDING_SKIP_COLLECTIONS (or MDDB_VECTOR_SKIP_COLLECTIONS override defaulting to it) and exclude matching collections from vector index load AND per-write indexing"
    status: done
    note: "eb84aad3 — vectorIndexSkipped() gates loadVectorIndex, loadCollectionVectors, indexChunkWhere (single write choke point), flatIndexer, summaryIndex.add, reindex; MDDB_VECTOR_SKIP_COLLECTIONS added as override"
  - item: "Keep it env-driven; document in container/SSOT that job-runs is covered via MDDB_EMBEDDING_SKIP_COLLECTIONS"
    status: done
    note: "chaba 895f1d9b — quadlet comment + ssot.services.yml + trail doc; no per-collection config added"
  - item: "Unit test that a skip-listed collection is absent from the loaded index set; existing vector tests stay green"
    status: done
    note: "vector_skip_test.go 6 tests pass; full `go test .` suite green (ok mddb 471s, -timeout 25m)"
  - item: "Deploy: build image, repin quadlet, restart mddb-cms, verify journal/vector-stats"
    status: not-done
    note: "explicitly out of scope — card says deploy is a separate step needing Tony/quiet window; runbook written to trail doc"
  - item: "Done-when: fork PR/commit merged"
    status: partial
    note: "branch pushed to github fork tonezzz/mddb + tony-dell remote; no PR opened and nothing merged to a mainline branch — the fork's deploy line lives on feature branches (fork main is 14 behind and lacks writegate)"
```

## Notes / risks

- Duplicate dispatch `devin-task-20261221-184400-...` was noted as
  possibly running the same card on con01 — this worktree's branch is the
  one with commits; merge-sweep should pick it up. If the duplicate also
  produced a branch, the changes are semantically identical in intent and
  the union-merge/card-comms will show which landed.
- `feat/write-admission-backpressure` (deployed writegate source) is now
  on the github fork — previously only on the tony-dell remote.
- job-runs' ~331k stored vectors still occupy bbolt; this change skips
  indexing them, it does not reclaim the space.
- Full `go test .` passes in ~8min warm-cache but can exceed the default
  10m `-test.timeout` on a cold cache in the con01 container — use
  `-timeout 25m` for full-suite runs here.

lessons:
  - "mddb-fork https remote (github.com/tonezzz/mddb) has no credential helper on con01 — push via `git push git@github.com:tonezzz/mddb.git <branch>:<branch>` (ssh key auths as tonezzz) or via the tony-dell remote."
  - "services/mddbd test suite needs >10m in the con01 golang container — `go test .` default -test.timeout=10m0s kills it mid-run; use -timeout 25m."
  - "Every new MDDB_* env var must be classified in services/mddbd/config_allowlist.go or TestEveryConfigKeyIsClassified fails — including vars inherited from base branches (writegate's 3 knobs were unclassified)."
  - "mddb-fork feature branches are the deploy line: fork main is 14 behind origin and lacks writegate/embed-storm code — 'merged' for this repo means pushed to the fork remote, not merged to main."
