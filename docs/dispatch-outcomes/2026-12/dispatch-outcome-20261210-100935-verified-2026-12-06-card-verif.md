# Dispatch outcome — srch-023-checkpoint-coverage-flat-quanti-7c6707

Date: 2026-12-10 · Host: con01 (worktree) · Card ref: MEM-2025

## Result: DONE — decision made and documented

**Decision: (a) ACCEPT** — SRCH-023 `.ann` checkpoint payoff is
embed-lane-only under the current `MDDB_VECTOR_ALGORITHMS=flat,quantized`
allowlist. No prod config change.

- **(b) enable hnsw — rejected.** hnsw is Persistable but adding it changes
  the serving index (approximate NN vs flat exact scan) — a recall/latency
  change needing its own bench, for a ~40s rebuild saving. Revisit only if
  index-build grows ~10x.
- **(c) upstream Persistable quantized — carded as follow-up MEM-2158**
  (`mddb-make-quantizedvectorindex-persistab-0047f4`): make
  QuantizedVectorIndex implement vec.Persistable — covers the disk-only
  path prod uses with zero recall delta. Upstream tradik/mddb first, fork
  patch fallback.

## Evidence checked

- Verify job doc `docs/ssot/jobs/mddb/2026-12-06-vector-index-checkpoint-verify.yml`,
  warmup eval `2026-12-08-follower-warmup-health-eval.yml`, and the
  flat-vs-quantized bench `2026-10-08-mddb-flat-vs-quantized-bench.yml`.
- Repo env pins re-grepped: idc03 mddb + mddb-cms, idc01 mddb + follower,
  con01 follower all carry `MDDB_VECTOR_ALGORITHMS=flat,quantized`;
  idc02 embed/ops and idc03 mddb-ops / idc02 mddb-ops have NO pin.

## Side finding (flagged, not resolved)

`stacks/idc03/mddb-ops/mddb-ops.container` has **no**
`MDDB_VECTOR_ALGORITHMS` line, yet the verify doc/card spec claim ops
:11026 runs flat,quantized. If the live container matches the repo unit,
ops runs all algorithms and should already get `.ann` coverage — needs one
`podman inspect` on idc03 to resolve; corrects "4 of 5 banks" to at most 3.
Noted in the decision doc; does not change the decision.

## Deliverables

- `docs/ssot/jobs/mddb/2026-12-10-srch-023-checkpoint-coverage-decision.yml`
  (committed on dispatch branch, not pushed)
- Follow-up card MEM-2158 in backlog via board-api
- Card comms posted on srch-023-checkpoint-coverage-flat-quanti-7c6707

## How to verify

- `git show` the commit on this dispatch branch; YAML parses.
- Card comms on the board show the decision summary.
- MEM-2158 exists in backlog with the full spec.

lessons:
- Repo container files are not always the live env — idc03 mddb-ops has no MDDB_VECTOR_ALGORITHMS pin in stacks/ though the 2026-12-06 verify claimed it was restricted; re-check `podman inspect` before repeating "all banks pinned" claims.
- The 35-45min mddb restart figure conflated embedding catch-up and follower snapshot apply with index build — index rebuild alone is ~40s leader / ~10s cms; quote component costs, not the total.
- Decision cards of this shape resolve well as: accept-no-change + card the real engineering follow-up, rather than bundling an upstream feature into a triage card.
