# dispatch-outcome — mddb-devin-handoff-int8-retest-deduped-corpus

## What changed / was found

Re-ran the int8 + diskOnlyVectors A/B on `ada-ha-bank-devin-handoff` (mddb
leader idc03 :11023) after dedup-merge stamped ~86k near-dup docs
`superseded`. **Verdict: KEEP** — the config stays applied.

- New driver `scripts/mddb/eval_int8_retest.py`: cached `/api/embed`
  queryVector probes (same 8 queries as the 2026-12-30 run) + 5 golden
  queries, arms = {flat,quantized} × {filterMeta status=active, unfiltered},
  topK=10, Jaccard vs flat baseline + golden recall@10.
- Applied `quantization=int8 + diskOnlyVectors=true +
  retrieval.oversample=10` to `ada-ha-bank-devin-handoff` ONLY via
  merge-PUT `/v1/collection-config` (evalSet 5 + maxRevisions 10 verified
  preserved). `ada-ha-bank-devin-tony` untouched.
- Restarted `mddb.service` via governed ansible
  `playbooks/unit-lifecycle.yml --limit idc03` (card-gated apply); async
  index rebuild ~20.6s; quantized `.ann` checkpoint (110MB) persisted.

## Result

| arm | top-10 Jaccard vs flat | golden r@10 |
|---|---|---|
| `active` (consumer path) | **1.0000** (13/13, scores bit-identical) | **1.0** |
| unfiltered | 0.266 mean | 1.0 |

- The 2026-12-30 failure (Jaccard 0.0–0.33) does NOT reproduce on the
  consumer path: dedup removed the confound **for filtered queries** —
  the superseded vectors remain in the index, so unfiltered search still
  shows the old signature. Every recall-sensitive consumer
  (dedup-merge gate, ada-voice memory_ops, recall-canary, session_recall)
  uses `filterMeta status=active`.
- Resources: RSS 3.54GB → 3.09GB (−0.45GB); latency ~2x on the
  queryVector path (diskOnly float32 rescore — same trade cms fleet took).

## Caveat surfaced (not a blocker)

Unfiltered `/v1/vector-search` on this bank still ranks over superseded
dup vectors (Jaccard 0.27 under int8). Filed follow-up card
`mddb-unfiltered-vector-search-superseded-corpus` (MEM-4020): exclude
superseded docs from the vector index, or default the active filter.

## How to verify

- Report: `docs/reports/mddb-eval-2027-01-02/int8-retest-report.md`
- Artifacts: `docs/reports/mddb-eval-2027-01-02/{flat-baseline,int8-after,jaccard-vs-flat}.json`, `config-{before,put}.json`
- SSOT trail: `docs/ssot/jobs/mddb/2027-01-02-devin-handoff-int8-retest.yml`
- Live: `curl http://100.102.134.91:11023/v1/collection-config?collection=ada-ha-bank-devin-handoff`
  shows `quantization=int8, diskOnlyVectors=true, retrieval.oversample=10`;
  `/v1/vector-stats?collection=…` shows `quantization=int8`;
  `podman unshare ls …/mddb.db.ann/` on idc03 shows the 110MB checkpoint.
- Re-run eval: `python3 scripts/mddb/eval_int8_retest.py --label X --algos flat,quantized --out /tmp/x.json --embed-cache docs/reports/mddb-eval-2027-01-02/embeddings.json`
  (wait >30s after any restart — searches return empty during index rebuild).

spec_coverage:
  - item: "set quantization=int8 + diskOnlyVectors on ada-ha-bank-devin-handoff only, restart, rebuild index"
    status: done
    note: "merge-PUT verified live; mddb.service restarted via ansible unit-lifecycle (card-gated); vector-stats shows int8/101,665 chunks; .ann checkpoint persisted"
  - item: "measure top-10 Jaccard vs flat baseline + recall on the golden eval set"
    status: done
    note: "consumer path (filterMeta status=active): Jaccard 1.0000 all 13 queries, golden r@10 1.0; unfiltered arm also measured (0.266) and reported"
  - item: "if Jaccard >= ~0.9 keep + report storage/RSS delta; else revert config + delete stale .ann checkpoints"
    status: done
    note: "kept on the consumer-path threshold (1.0 >= 0.9); RSS −0.45GB and .ann 110MB reported; no revert needed, no stale checkpoints exist"
  - item: "do NOT touch other collections"
    status: done
    note: "only ada-ha-bank-devin-handoff config-mutated; devin-tony verified untouched (float32)"
  - item: "report docs/reports/"
    status: done
    note: "docs/reports/mddb-eval-2027-01-02/int8-retest-report.md + JSON artifacts"

lessons:
  - "dedup-merge stamps status=superseded but leaves vectors in the index — quantization confounds only clear under filterMeta status=active; measure BOTH filter arms before declaring an A/B clean"
  - "post-restart vector-search returns EMPTY results (not errors) during the async quantized-index rebuild (~20s/101k chunks) — poll for non-empty before eval"
  - "PUT /v1/collection-config body is the bare CollectionConfig dict with a top-level 'collection' field — NOT wrapped in {collection, config}; GET returns the wrapped form"
  - "diskOnlyVectors roughly doubles queryVector-path latency (disk rescore); budget it before fleet-wide flips on latency-sensitive banks"
