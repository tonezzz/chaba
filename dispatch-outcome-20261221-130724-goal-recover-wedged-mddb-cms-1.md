# Dispatch outcome — ops-mddb-cms-quantization-pilot-chaba-docs-20261221

## What happened

1. **Wedge confirmed + recovered.** mddb-cms :11027 was wedged: `/health`
   TCP timeout, journal saturated with `write admission saturated: 16
   writes in flight (limit 16)` 503s across job-runs/ada-cms-* writes;
   sibling primary :11023 healthy. Journal tail captured, then
   `cms-quantization-rollout.py restart --yes` — /health returned 200.
   Note: this restart also activated `localhost/mddb:2.19.14-writegate`
   (the write-admission backpressure image staged earlier), which changed
   subsequent behavior.

2. **First post-restart boot re-wedged** ~6 min after "ready to serve"
   (silent journal, accept backlog grew past 2600, fuse-overlayfs ~320MB/s
   reads on the 57GB bbolt — the `database statistics` walk alone took
   6m17s). A second manual restart produced a boot that stayed healthy
   through two full 69-query golden evals. Watchdog could not auto-restart
   (daily budget 6/6 already spent).

3. **Pre-pilot captured:** `plan` + `coverage` (1/21 covered — only
   chaba-glossary) and `recall --label pre-pilot` → prod
   recall@5=0.6473, recall@10=0.6618, mrr=0.6454 (n=69) in
   `data/mddb-recall/pre-pilot.json`.

4. **Pilot executed:** `run --collection chaba-docs --yes` — merge-PUT
   `{quantization:int8, diskOnlyVectors:true}` → restart → /health 200 →
   `chaba-docs.ann` checkpointed (202,242B) on the first annLoop tick
   after the quantized index populated. job-runs untouched (ALWAYS_SKIP).

5. **Post-pilot verified:** `recall --label post-pilot` produced
   IDENTICAL metrics (r@5=0.6473, r@10=0.6618, mrr=0.6454) — diskOnly
   float32 rescore held recall exactly; per-query results identical.
   `coverage` = 2/21 (chaba-docs + chaba-glossary COVERED);
   `chaba-docs.ann` confirmed in
   `/home/tony/.config/containers/mddb-cms/data/mddb.db.ann/`;
   `/v1/search` on ada-cms-pages → HTTP 200; /health 200 at end of run.

6. **Proof posted** to this card's comms and to parent card
   `mddb-fork-cms-write-path-backpressure-spec-gap` (OPS-2836).

## Changes (commit aca4ae5eb2e on dispatch branch)

- `scripts/mddb/spike-cms-bge/golden_eval.py` — fixed ZeroDivisionError in
  `finish()` when running `--skip-doccos` (gemini/bge arms absent); the
  `recall` subcommand could never write its artifact before this fix.
- `docs/ssot/jobs/mddb/2026-12-21-mddb-cms-quantization-pilot-chaba-docs.yml`
  — job trail: wedge evidence, pilot proof, fleet-window followup,
  wedge co-factor notes (stats walk, GOMEMLIMIT).

## Result

Phase-1 pilot DONE and verified. Fleet `--all` remains for a second
healthy window per Tony's staged approval ("then fleet --all in a
second window") — intentionally not run per dispatch constraints.

spec_coverage:
  - item: "Recover wedged mddb-cms (:11027) on idc03"
    status: done
    note: journal tail captured; restart issued; /health 200; service served two full evals post-recovery (writegate image active)
  - item: "Capture pre-pilot state: plan, coverage, recall --label pre-pilot"
    status: done
    note: data/mddb-recall/pre-pilot.json — prod r@5=0.6473 r@10=0.6618 mrr=0.6454
  - item: "Run pilot: run --collection chaba-docs (merge-PUT int8+diskOnlyVectors, restart, wait chaba-docs.ann, verify checkpoint)"
    status: done
    note: chaba-docs.ann 202KB present; coverage shows chaba-docs COVERED
  - item: "Verify post-pilot: recall --label post-pilot + coverage; chaba-docs.ann exists; recall did not regress; /v1/search ada-cms-pages 200"
    status: done
    note: post-pilot.json identical metrics; coverage 2/21; search 200
  - item: "Post pre/post recall + coverage proof in card comms + comment on OPS-2836 parent"
    status: done
    note: comms on ops-mddb-cms-quantization-pilot-chaba-docs-20261221 and mddb-fork-cms-write-path-backpressure-spec-gap
  - item: "job-runs MUST remain skipped; do NOT run --all in this window"
    status: done
    note: ALWAYS_SKIP honored — coverage shows job-runs absent; no --all run

lessons:
  - "golden_eval.py --skip-doccos always crashed at finish() (div-by-zero on absent gemini/bge arms) — recall artifacts were impossible until fixed; check for an existing artifact before trusting 'recall ran'."
  - "mddb-cms restart does NOT guarantee a stable window: first writegate boot re-wedged ~6min post-ready with silent journal + accept-queue growth; the 'database statistics' walk (6m17s observed) and 57GB bbolt scans via fuse-overlayfs are wedge co-factors independent of the write path."
  - "Watchdog daily restart budget (6/day) can be exhausted before a dispatch window — check ~/.local/state/mddb-cms-wedge-watchdog/state.json restarts_today before relying on auto-recovery."
  - "Restarting mddb-cms also deploys whatever Image= the quadlet currently pins — a 'restart' can silently flip the running image (embedstorm -> writegate observed)."
  - "diskOnlyVectors recall is exact in practice: post-pilot golden eval was bit-identical to pre-pilot (r@5/r@10/mrr and per-query rows)."
