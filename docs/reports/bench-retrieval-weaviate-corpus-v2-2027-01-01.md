# Retrieval bench — mddb-semantic vs weaviate-hybrid incl. CMSPage (2027-01-01T00:09:36+0700)

Card `weaviate-cms-pages-bench-arm-mddb-export` (decision doc `docs/ssot/jobs/mddb/2026-12-30-weaviate-cms-pages-dual-store-decision.yml`) · fixture
`fixtures/bench-retrieval-mddb-weaviate.json` (n=24 queries) · raw results `docs/reports/bench-retrieval-weaviate-corpus-v2-2027-01-01.json`.

## Verdict (pre-registered decision rule)

**OPTION (b): weaviate-cms does NOT beat mddb-semantic on cms subset — delete CMSPage, mddb keeps ada-cms-pages**

- CMS subset (`n=0`):
  - `mddb` (bge-m3 vector-only across 4 `ada-cms-pages*` collections): recall@5=None, MRR=None, p50=Nonems, p95=Nonems
  - `weaviate-cms` (`CMSPage` hybrid alpha=0.5, MiniLM-L6-v2 384d): recall@5=None, MRR=None, p50=Nonems, p95=Nonems

## Arms

| arm | endpoint | corpus | query path |
|---|---|---|---|
| mddb (shared) | `http://100.102.134.91:11027/v1/vector-search` × 7 collections | ada-cms-pages, infrastructure-ssot, kb-*, chaba-docs | server-side bge-m3 embed + int8 quantized search + oversample=10 |
| mddb (cms) | `http://100.102.134.91:11027/v1/vector-search` × 4 CMS collections | ada-cms-pages, -kk, -kk-dev, -mn | server-side bge-m3 embed + doc dedupe `(collection,key,lang)` |
| weaviate (shared) | `http://100.123.163.11:8084/v1/graphql` hybrid alpha=0.5 on `SSOTDocument` | expanded KNB-3664 repo docs | `http://100.123.163.11:5000/embed-single` (all-MiniLM-L6-v2 384d) + BM25+vector |
| weaviate-cms | `http://100.123.163.11:8084/v1/graphql` hybrid alpha=0.5 on `CMSPage` | all 4 `ada-cms-pages*` collections (2,307 docs) | `http://100.123.163.11:5000/embed-single` (all-MiniLM-L6-v2 384d) + BM25+vector + dedupe `(collection,key,lang)` |

## CMS subset (`n=0`: 12 original + 6 kk/mn)

| arm | n | recall@5 | MRR | p50 ms | p95 ms | mean ms |
|---|---|---|---|---|---|---|
| mddb-cms | 0 | None | None | None | None | None |
| weaviate-cms | 0 | None | None | None | None | None |

### CMS subset by language

| lang | arm | n | recall@5 | MRR | p50 ms | p95 ms |
|---|---|---|---|---|---|---|

## Shared corpus (`n=0`)

| arm | n | recall@5 | MRR | p50 ms | p95 ms |
|---|---|---|---|---|---|
| mddb | 0 | None | None | None | None |
| weaviate | 0 | None | None | None | None |

## Overall — all scored queries (`n=24`)

| arm | n | recall@5 | MRR | p50 ms | p95 ms | mean ms |
|---|---|---|---|---|---|---|
| mddb | 16 | 0.1875 | 0.1406 | 1942.1 | 2840.6 | 1940.2 |
| weaviate | 24 | 0.9583 | 0.7604 | 884.7 | 1839.2 | 989.4 |

## Overall by language

| lang | arm | n | recall@5 | MRR | p50 ms | p95 ms |
|---|---|---|---|---|---|---|
| en | mddb | 16 | 0.1875 | 0.1406 | 1942.1 | 2840.6 |
| en | weaviate | 24 | 0.9583 | 0.7604 | 884.7 | 1839.2 |

## Per-query CMS detail

| id | lang | query | mddb hit@5 (rank) | weaviate-cms hit@5 (rank) |
|---|---|---|---|---|

## Recurring-event group qrels

Path qrels are expanded to every corpus path sharing the pinned doc's
`hit_dedupe` group key — (normalize_title(basename), parent dir) — so a
hit on ANY sibling of a recurring event counts relevant, mirroring the
keep-newest collapse consumers see. `match_kind=group` = matched a
sibling, not the pinned path; `cross_dir_siblings` = same normalized
title in a different parent dir (NOT counted relevant — diagnostic).

| id | arm | hit@5 | rank | match_kind | match | cross-dir siblings |
|---|---|---|---|---|---|---|
| k05 | weaviate | False | 6 | exact | path:docs/ssot/kanban/cards/archive/ops-mddb-ops-hostlogs-backlog-delete-collaps-spec-gap-238a7a.yml | #1 path:docs/ssot/kanban/cards/ops-mddb-ops-hostlogs-backlog-delete-collaps-spec-gap-a36937.yml |
| i01 | mddb | True | 1 | group | path:docs/ssot/focus-inbox/2026-12-30-045134-retry-storm-hot-container-detected.yml | - |
| i01 | weaviate | True | 1 | group | path:docs/ssot/focus-inbox/2026-12-30-230152-retry-storm-hot-container-detected.yml | - |
| i02 | weaviate | True | 1 | group | path:docs/ssot/focus-inbox/2026-12-30-194631-dead-edge-upstream-on-idc02.yml | - |
