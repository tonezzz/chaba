# Dispatch outcome — mddb-fork vector load skip collections (MEM-2945 / MEM-2937 option 1)

Card: `mddb-fork-vector-load-skip-collections-20261221` (ref MEM-2945).
Tony-approved option 1 from MEM-2937 request
`job-runs-vector-strategy-investigation-s-2ddcd9`: honor
`MDDB_EMBEDDING_SKIP_COLLECTIONS` at vector load/index time so
`job-runs` (~331k legacy float32 vectors) never loads or indexes vectors.

## Finding: the work was already landed by sibling dispatches

This card was created at 21:23 formalizing the MEM-2937 approval, but the
implementation + deploy had already completed ~20:00 the same day:

- **Fork code + tests** — dispatch `20261221-184400` (con01), branch
  `feat/vector-skip-embed-skip-collections` @ `00554d29` in
  `~/CascadeProjects/mddb-fork` (pushed to github fork + tony-dell
  remotes): `vectorIndexSkipped()` = union of
  `MDDB_EMBEDDING_SKIP_COLLECTIONS` + new `MDDB_VECTOR_SKIP_COLLECTIONS`,
  guarding loadVectorIndex / loadCollectionVectors / write-path
  indexChunkWhere / summary+image index / flatIndexer / reindex /
  stats. `vector_skip_test.go` added; full `go test .` green (471s).
- **Deploy** — dispatch `20261221-194344` (mn01): built
  `localhost/mddb:2.19.14-vectorskip` (ad72a781e1e0) on tony-dell,
  shipped to idc03, repinned live + canonical
  `stacks/idc03/mddb-cms/mddb-cms.container`, restarted mddb-cms
  19:48:51+07, verified (see trail doc).

This session therefore did **verification + close-out**, plus landed the
one orphaned deliverable: the wedge dispatch `20261221-175604`'s
MAX_RESTARTS_PER_DAY 6→12 change (its commit had failed; changes sat
staged-uncommitted in its dirty worktree).

## What changed in this worktree

- `scripts/mddb/cms-wedge-watchdog.py` — `MDDB_CMS_MAX_RESTARTS_PER_DAY`
  default 6→12 + docstring rationale (identical to the orphaned staged
  diff; `py_compile` clean).
- `docs/ssot/infrastructure/ssot.jobs.yml` — watchdog note updated
  6/day→12/day with incident ref (YAML re-validated).
- `docs/ssot/jobs/mddb/2026-12-21-jobruns-rebuild-wedge-decision.yml` —
  preserved verbatim from the orphaned worktree (full incident analysis,
  options A–D, FTS-off mitigation record).
- `dispatch-outcome-25691221-175604-incident-2026-12-21-17-14-17-3.md` —
  preserved verbatim (that dispatch's outcome doc, never committed).

## Live verification on idc03 (re-checked ~21:35 +07, ~2h post-deploy)

- `podman ps`: `mddb-cms` on `localhost/mddb:2.19.14-vectorskip`, active.
- Live quadlet: `Image=localhost/mddb:2.19.14-vectorskip`,
  `Environment=MDDB_EMBEDDING_SKIP_COLLECTIONS=job-runs` already present.
- Journal: `19:51:45 collections excluded from the vector index by the
  skip list … collections=[job-runs]`; `19:52:10 vector index loaded
  documents=22574 collections=19 elapsed=1m43.8s` (pre-change boot:
  `documents=354294 collections=20 elapsed=3m29.4s`).
- `GET /health` → 200 in ~1.5ms.
- `GET /v1/vector-stats` → `index_ready=true`; job-runs
  `embedded_documents=0, total_chunks=0, total_documents=586770`
  (stored docs kept, vectors zeroed); ada-cms-pages + chaba-docs show
  int8 + diskOnlyVectors checkpoint loads intact.
- `POST /v1/search` ada-cms-pages `query:""` → 200 in 0.76s.
- `POST /v1/vector-search` chaba-docs → 200 in 13.1s.
- `:11023` primary Ada banks untouched (no restart, no config change).
- RAM: mddb-cms container RSS 1.43GB post-deploy; the ~331k job-runs
  float32 vectors (~1.4GB per card brief) are no longer resident.

MEM-2937 (`ops-mddb-cms-jobruns-vector-rebuild-wedge-20261221`) received
the boot-time/RAM/verification comment; it sits in `review` for Tony.

## Notes / caveats

- Fork branch `feat/vector-skip-embed-skip-collections` @ `00554d29` is
  pushed to the fork remote but **not merged to fork/main** (`f080ccb1`)
  — same state as the deployed writegate line (`38e1a9d0` also not in
  fork/main); the deployed-image branch is the working line. Merge is a
  Tony/fork-hygiene decision, flagged on the parent card.
- The watchdog cap change takes effect on idc03 after the next
  chaba-repo-sync + unit restart of the exec checkout — script default
  only, env override `MDDB_CMS_MAX_RESTARTS_PER_DAY` unchanged.
- job-runs stored vectors (~331k) still occupy bbolt disk — reclaim is a
  separate compaction card (already noted as follow-up in trail doc).

## How to verify

1. `ssh idc03 'podman ps | grep mddb-cms'` → `localhost/mddb:2.19.14-vectorskip`.
2. `ssh idc03 'journalctl --user -u mddb-cms --since today | grep -E "skip list|vector index loaded"'` → skip line `collections=[job-runs]`, load `documents=22574 collections=19`.
3. `curl http://100.102.134.91:11027/v1/vector-stats` → job-runs `embedded_documents: 0`.
4. This branch's diff: `git show` — watchdog default + ssot.jobs.yml + two preserved docs.

## spec_coverage

```yaml
spec_coverage:
  - item: "1. mddb fork honors MDDB_EMBEDDING_SKIP_COLLECTIONS at vector load + write-index time (0 vector RAM, 0 startup rebuild for skipped collections)"
    status: done
    note: "landed earlier today: feat/vector-skip-embed-skip-collections @00554d29 (eb84aad3+allowlist); verified live — journal skip line + load documents=22574/19col vs 354294/20col"
  - item: "2. Go unit tests: skipped collections load 0 vectors on startup + skip write-path indexing; non-skip collections normal"
    status: done
    note: "vector_skip_test.go on the fork branch; full go test . green 471s at 00554d29 (dispatch 184400 comms)"
  - item: "3. Build updated mddb-cms image, configure MDDB_EMBEDDING_SKIP_COLLECTIONS=job-runs in quadlet/env on idc03 (+ watchdog MAX_RESTARTS_PER_DAY if appropriate), restart mddb-cms.service"
    status: done
    note: "localhost/mddb:2.19.14-vectorskip deployed 19:48 by dispatch 194344; env var already present in live quadlet; MAX_RESTARTS_PER_DAY 6->12 committed on this branch (orphaned change recovered)"
  - item: "4. Verify on idc03: fast startup, /health 200, /v1/vector-stats job-runs 0 vectors, /v1/search ada-cms-pages 200, /v1/vector-search chaba-docs 200"
    status: done
    note: "all re-verified live ~21:35 +07 — see Live verification section; numbers in MEM-2937 comment"
  - item: "5. Comment boot time, RAM delta, verification proof on MEM-2937 and close"
    status: done
    note: "evidence comment posted to ops-mddb-cms-jobruns-vector-rebuild-wedge-20261221 (MEM-2937); card is in review for Tony to close"
  - item: "Constraints: don't touch :11023; preserve writegate backpressure + .ann checkpoint loading for non-skip collections; Ansible-first/quadlet rules"
    status: done
    note: ":11023 untouched; image is writegate-descendant (backpressure retained); 19 collections load .ann/int8+diskOnlyVectors checkpoints normally; quadlet edited live+canonical per precedent"
```

lessons:
- Dispatch cards can be created AFTER the work they describe already landed — always check card comms + `docs/ssot/jobs/` trail docs for a same-day sibling dispatch before re-implementing; this session was verify+close-out, not a rebuild.
- A dispatch whose commit fails can leave staged deliverables in a dirty worktree that merge-sweep GCs only when clean — recover orphaned diffs by reading `git diff --cached` in the kept worktree before they are lost.
- mddb-cms binds only the tailscale IP (100.102.134.91), not 127.0.0.1 — curl probes must use the tailscale address.
- Fork deployed-line branches are not merged to fork/main even for the currently-running writegate image — "deployed" ≠ "merged" in mddb-fork; check `git merge-base --is-ancestor` before claiming merge status.
