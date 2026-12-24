# Dispatch outcome — mddb follower warmup invisible health (MEM-1920)

## What was done
Evaluated the warmup-visibility problem in mddb-fork (`~/CascadeProjects/mddb-fork`,
main c87c340b, tag v2.19.14 — the build con01's follower runs as
`localhost/mddb:2.19.14-mem1904`). Read `services/mddbd/main.go`,
`startup_phases.go`, `vector_load.go`, `vector_persist.go`,
`internal/vector/persist_*.go`, `replication_snapshot_recv.go`,
`restore_backup.go`, `routes.go`.

## Findings
- **Already upstream in 2.19.14:** `/health` and `/v1/health` return
  `503 {"status":"warming_up","phase","elapsedSeconds","progress"}` from the
  first listen moment via the early health server (#329). Vector index load is
  async post-`Ready`; `/health` carries `vectorIndex:{ready:false,progress}`
  (#346) and unloaded-collection searches get 503+Retry-After.
- **The reported connection-refused/000 does not match this code** — likely the
  probe hit the quadlet stop/image-load window or before the tailnet-IP bind.
- **Real remaining gap:** during the post-ready vector rebuild `/health` stays
  `200 healthy` (progress is informational only); there is no `/ready`
  endpoint; and during a follower's ~13G snapshot apply `/health` reports
  healthy on a stale/empty DB.
- **Root amplifier:** con01's `MDDB_VECTOR_ALGORITHMS=flat,quantized` — neither
  `flat` nor `QuantizedVectorIndex` implements `vec.Persistable`, so the bank
  gets zero `.ann` checkpoint coverage and rebuilds from stored vectors on
  EVERY boot, not just the first.

## Deliverables
- Evaluation + recommendation:
  `docs/ssot/jobs/mddb/2026-12-08-follower-warmup-health-eval.yml`
- Fork patch carded: **MEM-2108**
  (`mddb-add-ready-endpoint-503-until-vector-a6da78`, repo mddb-fork,
  backlog) — add `/ready`+`/v1/ready` returning 503 until `Ready` &&
  vector-load done && no snapshot apply; keep `/health` as pure liveness.
- Recommendation posted to the card comms (two entries).

## How to verify
- `git -C ~/CascadeProjects/mddb-fork show v2.19.14:services/mddbd/startup_phases.go`
  — early health handler.
- Card MEM-2108 exists on the board; this card's comms carry the summary.
- On con01: `curl -s http://100.72.146.39:11123/health` shows
  `vectorIndex.progress` while warming; `curl -sf .../ready` should 404 today.

lessons:
- mddb /health on 2.19.14 is liveness-only by design — readiness signals live in nested fields (vectorIndex.progress, /v1/vector-stats indexProgress, /v1/replication/status), not the status code.
- MDDB_VECTOR_ALGORITHMS=flat,quantized gets zero .ann checkpoint coverage — the "first boot" rebuild recurs every restart; check Persistable impls before expecting checkpoints.
- Connection-refused on a 2.19.14 mddb is almost never warmup — the early health server binds before the DB opens; suspect quadlet/image-load/pre-bind windows instead.
