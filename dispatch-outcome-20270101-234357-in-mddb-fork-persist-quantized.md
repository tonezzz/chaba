# Dispatch outcome — mddb-fork-stale-quantized-ann-checkpoint-db70e3

Card: `mddb-fork-stale-quantized-ann-checkpoint-db70e3` (ref MEM-3689)
Date: 2026-01-01. Host: tony-omen. Mode: unattended dispatch — no push, no deploy.

## What changed

mddb-fork is not part of this repo; per the established convention (see
`docs/ssot/jobs/ops/2026-12-29-mddb-delete-batch-batchdeleter.*`) the fix
was implemented on a branch in a local clone and delivered as an
`git am`-able patch plus a jobs trail.

- Cloned `~/CascadeProjects/mddb-dell` into `./mddb-fork/` (untracked in
  this worktree), fetched `persist-quantized` @ `906cea45` — the
  deployed `2.19.14-quantpersist` tip on idc03 :11023 — and committed
  `da187959` on `fix/quantized-ann-checkpoint-config-gate`.
- Root cause confirmed in source: `QuantizedVectorIndex.persistRestore`
  (`services/mddbd/internal/vector/persist_quantized.go`) installed the
  decoded checkpoint section unconditionally — the `QuantNone` guard
  lives only in `Add`, which restore bypasses. After a config rollback
  the restored collection made `HasCollection()` true, so
  `planSearch(QuantizedDefault)` routed flat/auto searches to raw int8,
  and with `diskOnlyVectors` also removed there was no `rescoreFromDisk`
  — exactly the stale-index serving seen 2026-12-30.
- Fix: `persistRestore` now resolves the collection's CURRENT
  quantization type via the same `getQuantType` callback `Add` uses and
  refuses the section when it is `QuantNone`. `restoreIndexes` records
  the index `rebuilt` with reason "the collection has no quantization
  configured"; `persistSnapshot` returns nil for the absent collection,
  so the next checkpoint write drops the stale section — GC is automatic,
  no `.ann` surgery needed.

## Verification

- `go build ./services/mddbd/...` — OK; `go vet` on the touched package — clean.
- `go test ./services/mddbd/internal/vector/ -count=1` — PASS (38s),
  incl. new `TestPersistQuantizedRestoreRefusesUnquantizedCollection`.
- `go test ./services/mddbd -run 'Persist|Checkpoint|DiskOnly|Quantiz'` —
  PASS, incl. new server-level repro
  `TestVectorPersistQuantizedCheckpointDiesWithConfig`: int8+diskOnly
  load → clean-stop checkpoint → config rollback → reload asserts
  `HasCollection()==false` and `indexes.quantized==rebuilt`. The pre-fix
  code fails this test (index resurrects).
- Config still requesting int8/int4 restores unchanged (existing
  `TestVectorPersistDiskOnlyReadsQuantizedCheckpoint` and int8/int4
  round-trip tests pass); int8→int4 config changes still restore since
  mixed-type entries are already handled.

## Deliverables (this worktree)

- `docs/ssot/jobs/mddb/2026-01-01-quantized-ann-checkpoint-config-gate.patch`
  — the fix as `git format-patch` output (commit `da187959`,
  3 files, +83/-1).
- `docs/ssot/jobs/mddb/2026-01-01-quantized-ann-checkpoint-config-gate.yml`
  — jobs trail with root cause, changes, test evidence, deploy gate.
- `./mddb-fork/` — the clone the commit was made in (untracked;
  `git -C mddb-fork log` shows the branch if the worktree persists).
- This outcome doc.

## Deploy note

Not deployed — image build + quadlet bump + idc03 restart is a
production change outside dispatch scope. Prod `.ann` files are already
clean (deleted 2026-12-30); this fix prevents recurrence on the next
quantization rollback. Apply:
`git -C <mddb-fork checkout> am docs/ssot/jobs/mddb/2026-01-01-quantized-ann-checkpoint-config-gate.patch`

spec_coverage:
  - item: "gate quantized checkpoint restore on current CollectionConfig.Quantization (skip or drop section when config no longer requests it)"
    status: done
    note: "persistRestore refuses the section when resolveQuantType==QuantNone; unit + server-level rollback tests prove the repro is fixed. Patch: docs/ssot/jobs/mddb/2026-01-01-quantized-ann-checkpoint-config-gate.patch"
  - item: "or garbage-collect .ann sections whose quantization config was removed"
    status: done
    note: "automatic: with the collection absent from the index, persistSnapshot writes no quantized section, so the next checkpoint rewrite drops it — no manual .ann deletion needed"

lessons:
- mddb-fork is not vendored in chaba — clone a local mirror (~/CascadeProjects/mddb-dell) into the dispatch worktree, fetch the deployed branch tip by sha/ref, deliver as docs/ssot/jobs/**/*.patch + trail yml (precedent: 2026-12-29 delete-batch card).
- persistRestore bypasses Add's QuantNone guard — any index whose Add is config-gated needs the same gate inside persistRestore or a stale checkpoint resurrects it.
- Cloning a local repo does NOT fetch its remote-tracking branches — `git fetch <path> refs/remotes/origin/<branch>` to get e.g. persist-quantized.
