# Retrieval bench — mddb-semantic vs weaviate-hybrid (2026-12-23T09:39:39+0700)

Card `retrieval-bench-mddb-semantic-vs-weaviat-896911` · fixture
`fixtures/bench-retrieval-mddb-weaviate.json` (62 queries: 50 shared-corpus
known-item + 12 ada-cms-pages) · raw results `data/bench-retrieval/bench-results.json`.

## Arms

| arm | endpoint | corpus | query path |
|---|---|---|---|
| mddb | `http://100.102.134.91:11027/v1/vector-search` × 7 collections | ada-cms-pages, infrastructure-ssot, kb-*, chaba-docs | text query → server-side embed (bge-m3 via embed-pool) + int8 quantized search + oversample=10 rescore |
| weaviate | `http://100.123.163.11:8084/v1/graphql` hybrid α=0.5 on `SSOTDocument` | repo docs only (ssot/kb/docs/session — **no ada-cms-pages**) | client embeds via `http://100.123.163.11:5000/embed-single` (all-MiniLM-L6-v2 384d, CPU) + BM25⊕vector |

## Results — all scored queries

| arm | n | recall@5 | MRR | p50 ms | p95 ms | mean ms |
|---|---|---|---|---|---|---|
| mddb | 62 | 0.5 | 0.42708333333333337 | 175.0 | 224.8 | 185.3 |
| weaviate | 50 | 0.98 | 0.9448717948717948 | 260.5 | 601.1 | 315.4 |

## Shared corpus only (the apples-to-apples subset, n=50)

| arm | recall@5 | MRR | p50 ms | p95 ms |
|---|---|---|---|---|
| mddb | 0.46 | 0.39333333333333337 | 183.5 | 265.3 |
| weaviate | 0.98 | 0.9448717948717948 | 260.5 | 601.1 |

## By language

| lang | arm | n | recall@5 | p50 ms | p95 ms |
|---|---|---|---|---|---|
| en | mddb | 53 | 0.49056603773584906 | 180.1 | 265.3 |
| en | weaviate | 44 | 0.9772727272727273 | 262.7 | 601.1 |
| th | mddb | 9 | 0.5555555555555556 | 172.2 | 209.9 |
| th | weaviate | 6 | 1.0 | 240.2 | 303.3 |

## Run variance (same fixture, two runs ~10 min apart)

| run | mddb topK/coll | embed-pool state | mddb recall@5 (shared) | mddb p50 | weaviate recall@5 | weaviate p50 |
|---|---|---|---|---|---|---|
| 1 (09:38) | 8 | degraded (~2.5-3.5s/query embed) | 0.32 | 2865ms | 0.98 | 2556ms |
| 2 (09:39, this doc) | 15 | healthy (~100ms embed) | 0.46 | 184ms | 0.98 | 260ms |

Two lessons: (a) mddb recall is sensitive to per-collection topK under
chunk→doc dedupe — topK=8 lost ~14pt vs topK=15; (b) mddb end-to-end
latency is hostage to embed-pool health (15x swing), while the weaviate
MiniLM embed stays ~0.2-0.6s regardless. `server_ms_max` in the raw JSON
isolates mddb's pure search share (~50-370ms) from embed time.

## Notes

- **Coverage asymmetry**: weaviate `SSOTDocument` has no ada-cms-pages
  equivalent (~2k CMS docs on mddb). The 12 cms-subset queries are scored
  mddb-only; they quantify the gap Weaviate would need a new collection
  to close.
- **Latency caveat**: mddb wall time is dominated by the server-side
  query embed through the degraded embed-pool (embed-pool-shim →
  tony-omen ollama; see ops-embed-pool-degraded-to-single-upstre-ba85be).
  `server_ms_max` per row isolates the pure search share.
- **Cost**: both arms are self-hosted — marginal $0. mddb embed burns
  tony-omen GPU time; weaviate MiniLM is CPU on idc02.
- Known-item proxy: relevant = the single source doc per query; recall@5
  measures "can the system surface the doc this query was written from".
