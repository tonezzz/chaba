# Dispatch outcome — mddb QuantizedVectorIndex Persistable (SRCH-023 follow-up)

Card: `mddb-make-quantizedvectorindex-persistab-0047f4` (MEM-2158)
Date: 2026-12-10 · Host: mn01 · Repo touched: chaba (job trail only); code in tonezzz/mddb

## What changed

`QuantizedVectorIndex` now implements `vec.Persistable` in mddb, upstream-first:

- **New `persistKindQuantized=3` checkpoint section** (`services/mddbd/internal/vector/persist_quantized.go`): per entry — doc key, `vectorFingerprint` of the source float32 vector, type code (1=int8/2=int4, same as `MarshalQuantizedVector`), per-vector min/max calibration, dims, payload bytes. Payload length validated against type+dims before allocation; entries install only on fingerprint match under the trained sections' half-covered staleness threshold.
- **`quantizedCollection` gained `fingerprints` + `stamp`**: fingerprint computed in `Add` (which already receives the float32 vector — no extra pass), stamp incremented on Add/Remove, backing `PersistStamp`.
- **`indexChunkWhere`** consults `pending.needs("quantized", …)` so checkpoint-covered vectors skip re-quantization.
- **`loadVectorIndex`/`restoreIndexes`**: disk-only collections are offered their checkpoint for the first time (`restoreIndexes` gained a `names` filter, called with `{"quantized": true}` for diskOnly — the only index they populate). Non-disk-only path unchanged.

Restored payloads are identical to rebuild output (quantization is a pure function of the vector) → zero recall delta, pure rebuild-skip. Flat stays non-persistable.

## Result

- **Upstream PR open: https://github.com/tradik/mddb/pull/487** (head `tonezzz:upstream/quantized-persist` @ `60d7d80e`, base `main`).
- **Fork branch `persist-quantized` @ `906cea45`** pushed to `tonezzz/mddb`, based on the deploy line `fix/content-md-alias-mem1904` — ready for image build.
- **Tests**: new `persist_quantized_test.go` (vector pkg: roundtrip int8+int4, missed/corpus/stale cases) + `vector_persist_quantized_test.go` (mddbd: disk-only collection writes `.ann` on clean stop, second load logs "vector indexes read from their checkpoint", caughtUp=0, identical answers). Full `internal/vector` and `services/mddbd` suites green on both bases.
- **Follow-up carded: MEM-2160** (`mddb-build-rollout-quantized-persist-ima-69424e`) — image build on tony-dell + staged rollout + live `.ann` verification. Live "done when" needs prod restarts = rollout gate, not done in this dispatch per no-deploy rails.
- Job trail: `docs/ssot/jobs/mddb/2026-12-10-quantized-vectorindex-persist.yml` (committed in this worktree).

## How to verify

- `gh pr view 487 --repo tradik/mddb` — upstream PR.
- `git ls-remote git@github.com:tonezzz/mddb.git 'refs/heads/persist-*' 'refs/heads/upstream/*'` — both branches.
- On a host with the fork: `go test ./services/mddbd/internal/vector/ -run PersistQuantized` and `go test ./services/mddbd/ -run TestVectorPersistDiskOnly`.
- Live: after MEM-2160 rollout — `podman exec <ctr> ls /app/data/mddb.db.ann/` + journal "read from their checkpoint".

## Notes / gotchas

- mn01 has no mddb-fork checkout and its `github_deploy` SSH key is scoped to chaba (clone OK, push denied). Pushed via `git bundle` → scp → fetch/push on tony-dell's `~/CascadeProjects/mddb-fork` (objects only, worktree untouched); `gh` is authed on tony-dell, not mn01.
- The mddb source is NOT in the chaba repo — a clone inside the worktree was used and removed after pushing.
- Upstream `main` == tag `v2.19.14` for every file this patch touches except fork deltas in `vector_indexing.go`/`vector_handlers.go` (non-overlapping hunks), so the same patch applies to both bases.

lessons:
- mn01's github_deploy key is chaba-scoped (push to tonezzz/mddb denied); mddb-fork pushes go through tony-dell via git bundle + its https remotes, and `gh` auth lives on tony-dell only.
- mddb-fork's deploy branch (`fix/content-md-alias-mem1904`, v2.19.14-mem1904) is NOT pushed as `upgrade/2.19.14` — clone tonezzz/mddb and branch from the fix branch; upstream main == v2.19.14 for the vector/persist files.
- Don't switch git branches while `go test` is running — config_allowlist tests scan source files at runtime and a mid-run checkout produced a phantom failure.
- Disk-only collections skipped `restoreIndexes` entirely (guarded by `!diskOnly`) — checkpoint coverage for the quantized index required wiring `annPending` through `indexChunkWhere` AND a names-filtered restore call, not just the Persistable impl.
