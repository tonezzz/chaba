# Dispatch outcome — mddb-data-consolidation-eval (MEM-3012)

## What was done

Ran the recall-gated evaluation of all five consolidation arms against
live mddb (ops :11023, cms :11027) and wrote the arm scorecard to
`docs/reports/2026-12-29-mddb-data-consolidation-eval.md` with raw eval
JSONs under `docs/reports/mddb-eval-2026-12-29/` and the CMS harness at
`eval_cms_quant.py`.

Key measured results:

- **Ops baseline re-run** (Phase-0 caveat resolved — embed pool healthy):
  fts bm25 r@10 = 1.0 on devin-handoff/devin banks, vector r@10 = 0.0 on
  devin-handoff confirmed a GENUINE semantic miss (manual threshold=0
  probe: top score 0.57, expected doc absent), not threshold filtering.
- **QUANT-TIER A/B (new evidence):** replicated 607 stratified docs of
  `ada-ha-bank-devin-handoff` into scratch collections `eval-int8-ab-*`
  and `eval-int4-ab-handoff` (config set before embed drain so flat +
  quantized indexes hold identical vectors). `/v1/eval` on the bank's 5
  golden queries: **int8 r@10=1.0 = flat, int4 r@10=1.0 = flat,
  top-10 Jaccard = 1.0 on every query** — quantization is recall-neutral
  even at 4-bit on this corpus. Scratch collections deleted afterwards.
- **DEDUP-MERGE measured:** `/v1/find-duplicates` via gRPC :11024 (REST
  dies on the 30s write timeout). devin-tony full scan: 83 exact dups,
  86k similar pairs. devin-handoff 5000-doc prefix sample: **39.9% of
  docs in >=0.95 cosine groups** (largest n=145, timer-failure families)
  — the likely mechanism behind vector r@10=0.0.
- **EMBED-SKIP:** fts>=vector on every cold collection tested; only
  personal-tony needs vectors. devin-tony (441MB vector RAM, 4.4k docs)
  is the prime embed-skip candidate.
- **CMS golden eval** (69 queries/14 collections): hybrid is the best arm
  nearly everywhere; int8 production numbers captured (flat requests are
  served by the quantized index on diskOnly collections).
- **Live-state recon:** ops plane runs only auto/flat/quantized
  (MDDB_VECTOR_ALGORITHMS); quantized index populates for existing docs
  ONLY at server restart — `/v1/vector-reindex` skips unchanged docs.

Board actions: follow-up cards **MEM-3645** (sq4/bq eval — needs
MDDB_VECTOR_ALGORITHMS + restart window) and **MEM-3646** (reversible
near-dup merge job) filed queued; **request raised** on the int8 flip +
sq4 eval bundling decision (recommended: one restart does both).

## Spec coverage

spec_coverage:
  - item: "(1) QUANT-TIER per-collection vectorAlgorithm eval, gated by recall benchmark"
    status: partial
    note: "int8+int4 measured recall-neutral on 607-doc devin-handoff replica (r@10=1.0=flat, Jaccard 1.0); sq/sq4/pq/opq/bq NOT evaluable — algos disabled on :11023, needs restart (carded MEM-3645); full-corpus flip pending Tony's restart decision (request raised)"
  - item: "(2) DEDUP-MERGE near-dup merge eval (cosine>=0.95, reversible, error-budget threshold)"
    status: done
    note: "dup prevalence measured on both whale banks via gRPC find-duplicates; merge job itself carded MEM-3646 with reversible-stamp design"
  - item: "(3) EMBED-SKIP strip vectors from cold docs"
    status: done
    note: "per-collection fts-vs-vector eval shows embed-skip safe everywhere except personal-*; devin-kb precedent confirmed; pilot recommendation in report"
  - item: "(4) TIERING hot float32 / warm sq / cold embed-skip"
    status: done
    note: "tier map proposed in report §Arm 4 backed by measured recall+RAM numbers; sq tier gated on MEM-3645"
  - item: "(5) CHUNK/HYGIENE devin-handoff chunks + FTS dead-posting purge"
    status: done
    note: "chunk ratios quantified (devin-tony 25.4 chunks/doc is the real cost); job-runs 673k-doc FTS-only precedent verified live on cms"
  - item: "Benchmark layers A/B/C + evidence bar (same golden set, >=3 seeds, report deltas)"
    status: partial
    note: "Layer A fully run (ops 8 colls + cms 14 colls + scratch A/B, deltas reported); layer B bank=all bench not re-run (harness owned by memory-recall-bench-v1); layer C approximated by top-10 Jaccard=1.0 on scratch arms — proper LAQ check deferred to sq4/bq arms"

## How to verify

- Report: `docs/reports/2026-12-29-mddb-data-consolidation-eval.md`
- Raw results: `docs/reports/mddb-eval-2026-12-29/*.json`
- Reproduce A/B: recreate scratch collections per §Arm 1 (config BEFORE
  ingest), re-ingest sample, run `/v1/eval` — procedure documented.
- Board: card comms + open request `ops-plane-quantization-flip-*` on
  mddb-data-consolidation-eval; MEM-3645/MEM-3646 queued.

## Lessons

- mddb quantized index for EXISTING docs populates only at startup
  (`loadCollectionVectors` resolves collection `quantization` then);
  `/v1/vector-reindex` skips unchanged docs — it does NOT backfill
  quantized vectors. For A/B evals, set `quantization` BEFORE ingesting
  into a scratch collection.
- On diskOnlyVectors collections, `algorithm:"flat"` requests are
  silently served by the quantized index — flat-vs-quantized A/B is
  impossible post-flip; you must replicate docs into a shadow collection.
- REST `/v1/find-duplicates` and `/v1/eval` cannot complete on the
  122k-doc whale (30s HTTP write timeout); gRPC :11024
  FindDuplicates has no such cap — a ~15-line Go client against
  `mddb/proto` works.
- Embed queue saturation dominates wall-time (~800 deep, ~5s/embed
  effective during the run): bulk re-ingest of ~1.2k docs took ~80min.
  Budget hours for corpus-scale embedding work on idc03.
- `/v1/eval` per-config latency is not comparable across configs in one
  run — query embedding is cached server-side after first use, so only
  the first config pays embed cost; compare recall, not p50 across arms.
