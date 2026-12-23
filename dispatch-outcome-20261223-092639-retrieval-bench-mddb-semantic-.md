# Dispatch outcome — retrieval-bench-mddb-semantic-vs-weaviat-896911

Attempt 2 on idc03 (prior attempts all died in ~3s on tony-omen —
environmental, not task). Built and ran the benchmark end-to-end.

## What was delivered

- `scripts/bench-retrieval-inventory.py` — dumps Weaviate `SSOTDocument`
  + mddb `:11027` collection inventories, computes the repo-path
  intersection (557 shared docs of 588 weaviate / ~22k mddb).
- `scripts/bench-retrieval-mddb-weaviate.py` — the bench runner:
  mddb arm = `/v1/vector-search` fan-out over ada-cms-pages +
  infrastructure-ssot + kb-* + chaba-docs (topK=15/coll, score-merged,
  chunk→doc dedupe); weaviate arm = `:5000/embed-single` MiniLM-L6-v2 +
  GraphQL hybrid α=0.5 on `SSOTDocument`. Scores recall@5/MRR, p50/p95
  latency, publishes `kind:benchmark` doc.
- `fixtures/bench-retrieval-mddb-weaviate.json` — 62 known-item
  queries (50 shared corpus EN/TH + 12 ada-cms-pages).
- `docs/reports/bench-retrieval-mddb-vs-weaviate-2026-12-23.{md,json}`
- `docs/ssot/jobs/mddb/2026-12-23-retrieval-bench-mddb-vs-weaviate.yml`
- Published `kind:benchmark` docs `bench/retrieval-mddb-vs-weaviate-
  20261223-093853` (run 1) and `-093939` (run 2) to
  `ada-ha-scenario-reports` on `:11025` (verified readable via /v1/get).

## Results (run 2 — embed pool healthy)

| subset | arm | recall@5 | MRR | p50 | p95 |
|---|---|---|---|---|---|
| shared n=50 | mddb | 0.46 | 0.39 | 184ms | 265ms |
| shared n=50 | weaviate | **0.98** | 0.94 | 260ms | 601ms |
| all n=62 | mddb (incl. cms 0.67) | 0.50 | 0.43 | 175ms | 225ms |

By lang: en mddb 0.49 / wv 0.98; th mddb 0.56 / wv 1.00 (n=9/6).

Run 1 (embed pool degraded, topK=8): mddb shared r@5 0.32, p50 2865ms —
recall is topK-sensitive (+14pt at topK=15) and mddb latency swings 15x
with embed-pool health; weaviate embed steady 0.2-0.6s.

## Verdict (for the card's "decide Weaviate's scope")

Weaviate-hybrid beats mddb-semantic on the shared repo-doc corpus
(0.98 vs 0.46 recall@5) — the BM25 leg carries keyword queries pure
bge-m3 vector search misses (spot-verified real miss). But weaviate has
NO ada-cms-pages coverage (~2k docs) nor the other mddb content
collections — it cannot replace mddb for Ada memory/CMS recall. Data
supports: mddb stays the memory plane; weaviate's validated scope is
repo-doc KB search.

## Verification

- `python3 scripts/bench-retrieval-mddb-weaviate.py --limit 3 --no-publish`
- report + raw JSON committed under docs/reports/
- benchmark docs live in ada-ha-scenario-reports (GET verified)

spec_coverage:
  - item: "~50 real queries mixed English/Thai"
    status: done
    note: "62 queries — 50 shared-corpus known-item + 12 ada-cms-pages; 9 TH / 53 EN (fixtures/bench-retrieval-mddb-weaviate.json)"
  - item: "run against (a) mddb vector/hybrid search over ada-cms-pages + kb collections and (b) Weaviate hybrid alpha=0.5 MiniLM-L6-v2"
    status: done
    note: "mddb :11027 vector-search fan-out over ada-cms-pages+infrastructure-ssot+kb-*+chaba-docs topK=15; weaviate :8084 hybrid a=0.5 SSOTDocument + :5000 MiniLM embed — scripts/bench-retrieval-mddb-weaviate.py"
  - item: "score recall@5 against judged relevant set or proxy (title-as-query/known-item) + p50/p95 latency + cost"
    status: done
    note: "known-item qrels (source doc per query); recall@5+MRR+p50/p95 per arm/lang/subset; cost noted as $0 self-hosted in report"
  - item: "emit result as kind:benchmark doc so auto-report tracks regressions"
    status: done
    note: "bench/retrieval-mddb-vs-weaviate-20261223-093853 + -093939 in ada-ha-scenario-reports, meta kind=benchmark suite=retrieval-bench"
  - item: "purpose: decide Weaviate's scope"
    status: done
    note: "verdict in docs/ssot/jobs/mddb/2026-12-23-retrieval-bench-mddb-vs-weaviate.yml — weaviate wins shared-corpus recall but lacks CMS/memory coverage; keep mddb as memory plane"

lessons:
  - "mddb :11027 vector-search is vector-only — no hybrid/BM25 leg; keyword-heavy queries are its weak spot vs weaviate hybrid"
  - "Weaviate GraphQL _additional.score returns a STRING — float() before comparing/sorting or you get TypeError mid-run"
  - "mddb end-to-end latency is hostage to embed-pool health: same fixture measured p50 184ms (healthy) vs 2865ms (degraded) 10min apart — always record embed-pool state with latency benches"
  - "chunk→doc dedupe makes recall@5 sensitive to per-collection topK: topK=8→15 moved mddb shared recall@5 0.32→0.46"
  - "weaviate embed service :5000 on idc02 (100.123.163.11) is CPU MiniLM ~0.2-0.6s/query — mn01:5000 is dead, idc02 is the live one"
