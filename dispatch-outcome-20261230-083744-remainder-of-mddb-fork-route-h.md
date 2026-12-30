# Dispatch outcome — mddb-fork-route-http-v1-delete-batch-thr-904ac2 spec-gap remainder

Card: `mddb-fork-route-http-v1-delete-batch-thr-904ac2-spec-gap` (ref OPS-3654)
Date: 2026-12-30. Host: con01. Mode: unattended dispatch — no push, no deploy.

## What this was

The parent card's implementation dispatch (20261229-194907, merged as the
patch in `docs/ssot/jobs/ops/2026-12-29-mddb-delete-batch-batchdeleter.*`)
declared one spec item partial: the **live** before/after bench on the
idc03 ops bank was gated on an image build+deploy. A later session
(2026-12-29 ~20:45, card comms "DEPLOYED + VERIFIED") built
`localhost/mddb:2.19.16-deletebatch`, deployed it to mddb-ops (:11026) and
mddb-cms (:11027), and ran the live bench — landing the pin as commit
`a36eb38c6d0` (PR #505, on origin/master).

This dispatch's job was therefore verification, not re-implementation:
confirm the deploy is real and the bench claim holds.

## What I verified first-hand (idc03, 2026-12-30 ~08:50 +07)

- **Deployed image**: `podman inspect` shows mddb-ops AND mddb-cms both on
  `localhost/mddb:2.19.16-deletebatch`; live quadlets and canonical
  `stacks/idc03/{mddb-ops,mddb-cms}/*.container` all pin it.
- **Bank health**: `/v1/health` = healthy, mode=wr, ops DB ~11GB.
- **Live bench** (scratch collection `bench-deletebatch-mem3288-verify`,
  500 docs, run on idc03 against `http://100.102.134.91:11026/v1`):
  - pre-clean delete-batch x500 (all notFound): 0.13–0.30s
  - **delete-batch x500, deleted=500/failed=0: 0.76s (~658 docs/s)**
  - delete-batch x500 again (notFound=500): 0.10s
  - post-check `/v1/search`: 0 hits; `/v1/delete-collection` clean
    (deletedCount=0 — no residue).
- **Before number** (not re-measurable without redeploying the old image —
  a prod change outside dispatch scope): ~193s/500 docs ≈ 2.6 docs/s, the
  MEM-3288 collapse measurement in the parent spec, restated in commit
  `a36eb38c6d0` ("was ~2.6 docs/s on the bloated bank").

## Result

**Spec item DONE — exceeded.** Live delete-batch throughput on the ops
bank is ~658 docs/s under current host-logs TTL-drain write contention
(measured by me today) and was ~2800 docs/s at deploy time (commit
message). Against the ~2.6 docs/s before-collapse baseline that is
**~250x–1070x**, well past the spec's 10-100x expectation. The batched
BatchDeleter path (one KV tx + 1000-doc derived-index txs) is confirmed
working on the real 11GB production bank, not just in local benchmarks.

Side observation (out of scope, noted for awareness): `/v1/add-batch` on
the same bank is still slow — x10 fresh collection took 46s and a x500 add
committed server-side at ~4min while outliving a 300s client timeout.
Likely drain/write contention on the single-writer bbolt under
`MDDB_FREELIST_SYNC=true`; the delete path this card fixed is unaffected.

## Deliverables (this worktree)

- `scripts/mddb/bench-delete-batch.py` — reusable live bench
  (pre-clean → add-batch → timed delete-batch ×N → verify empty →
  delete-collection). Zero-dep python3, run on idc03.
- `docs/ssot/jobs/ops/2026-12-30-mddb-delete-batch-live-bench-verify.yml`
  — verification trail with all numbers and the deploy-state evidence.
- This outcome doc.

## How to verify

1. `ssh idc03 'podman inspect mddb-ops --format "{{.Config.Image}}"'` →
   `localhost/mddb:2.19.16-deletebatch`.
2. `ssh idc03 'python3 -' < scripts/mddb/bench-delete-batch.py` args as
   above → delete-batch x500 in well under a second.
3. Trail: `docs/ssot/jobs/ops/2026-12-30-mddb-delete-batch-live-bench-verify.yml`.

spec_coverage:
  - item: "VERIFY: bench delete-batch 500 docs before/after on idc03 ops bank; expect 10-100x"
    status: done
    note: "before ~2.6 docs/s (~193s/500, MEM-3288 baseline); after measured live 2026-12-30: 0.76s/500 = ~658 docs/s on mddb-ops :11026 running 2.19.16-deletebatch (~250x; deploy session saw ~2800 docs/s ≈1070x). Trail: docs/ssot/jobs/ops/2026-12-30-mddb-delete-batch-live-bench-verify.yml"

lessons:
- mddb HTTP binds the tailscale addr (MDDB_ADDR=100.102.134.91:11026), not localhost — curl 127.0.0.1:11026 returns empty; use the tailnet IP even from idc03 itself.
- /v1/add-batch on mddb-ops can commit server-side while the client times out (server write timeout is 900s there) — a lost response does NOT mean lost writes; check /v1/search before retrying or you double-insert.
- meta values in /v1/add(-batch) must be lists ({"k": ["v"]}), not scalars — scalar meta returns HTTP 400.
- Card comms text is truncated ~500 chars at storage — long bench reports lose their numbers; put measurements in the commit message or a jobs trail doc instead.
- delete-collection is the clean way to remove a bench scratch collection on mddb (POST /v1/delete-collection {"collection": name}) — leaves no residue.
