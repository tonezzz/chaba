# Embed rerank bench — 2026-12-20 (card prod-rerank-adoption-decision)

Decision + first implementation step for prod rerank adoption, per
`docs/reports/bge-cutover-probes-2026-12-19.md` probe-1 caveats. Prod
`memory_search` serves dense-only bge-m3; the reranker that hit
MRR .938 lived only in shadow/eval and its fixture was lost.

**DECISION: ADOPT-ASYNC — `BAAI/bge-reranker-v2-m3`, depth 30
(fallback depth 50 for max quality), async-refine pattern.**
Sync rerank is rejected on measured latency: even the small model at
depth-5 costs ~750 ms p50 on the only available GPU — over the ~500 ms
voice budget before dense fetch is even counted. Async hides the whole
cost: return dense now, swap in the reranked list when it lands.

## Fixture rebuild (step 1)

The `/tmp/embedeval` pools/qrels are gone fleet-wide. Rebuilt at the
declared path **`idc03:~/data/embedeval-rerank/`** (mirrored inputs +
all score artifacts in `evals/embed-rerank-bench-2026-12-20/`):

- `queries.jsonl` + `docs.jsonl` — preserved survivors from
  `idc03:~/data/embedeval-distill/` (48 judged queries: 34 EN / 14 TH;
  5,890-doc snapshot across 22 collections).
- `pools-dense.json` — dense top-50 per query re-fetched **live** from
  the prod banks: `:11023` (ada-ha-bank-*, provider=bge-m3) and
  `:11027` mddb-cms (ada-cms-pages, infrastructure-ssot, documents,
  kb-*, chaba-*). Per-collection routing — half the corpus is NOT on
  :11023. 48/48 queries, pool=50, ~780 raw hits/query, 0 errors.
- `qrels-dense.json` — Gemini re-judging of **all 2,400 dense-pool
  candidates** (the complete reachable space for any depth ≤50;
  ~9 relevant/query mean). Same rubric as `bge-hybrid-judged.py`.
  Deviation vs the lost fixture: dense-only candidates (no BM25 union)
  — correct scope for a rerank decision since no arm can surface
  non-pool docs.

## Quality (step 2 — scores on omen GTX 1650, fp16, max_len=320, real doc text[:1200])

All 2,400 pairs scored per model; depth rescored offline
(`depth_score.py`). n=47 queries with ≥1 judged-relevant doc.

### nDCG@10 (overall; EN/TH splits in `depth-score.json`)

| arm | d5 | d10 | d15 | d20 | d30 | d50 |
|---|---:|---:|---:|---:|---:|---:|
| vector (dense) | — | — | — | — | — | **0.488** |
| v2-m3 | 0.521 | 0.527 | 0.600 | 0.615 | 0.674 | **0.712** |
| base | 0.509 | 0.501 | 0.536 | 0.557 | 0.605 | **0.636** |

MRR: vector 0.710 → v2-m3 d50 **0.834**, d30 0.822; base d50 0.764.
P@5: vector 0.477 → v2-m3 d50 0.634, d30 0.600.

Paired bootstrap ΔnDCG@10 vs vector (2000 resamples):
v2-m3 d50 **+0.223** [+0.143, +0.310]; v2-m3 d30 +0.185 [+0.099, +0.269];
v2-m3 d10 +0.039 [+0.002, +0.071]; base d50 +0.148 [+0.058, +0.231];
base d30 +0.117 [+0.029, +0.209].

**Depth is the surprise**: shallow rerank buys almost nothing on this
fixture (d10 +0.04) — the relevant docs sit deeper in the dense pool
and only surface at d30+. This inverts the Nov ablation (which peaked
at top-10 on different pools/qrels). Any adoption MUST rerank deep.

## Latency (omen GTX 1650, fp16, batch=16, real 320-token docs; p50 of 16 queries)

| depth | v2-m3 | base |
|---:|---:|---:|
| 5 | 2,546 ms | 749 ms |
| 10 | 5,053 ms | 1,445 ms |
| 20 | 9,859 ms | 2,829 ms |
| 30 | 14,862 ms | 4,303 ms |
| 50 | 24,428 ms | 6,949 ms |

Per-pair: ~490 ms (v2-m3), ~140 ms (base) at real doc lengths.
**The probe-2 "45 ms/pair" figure was measured on 32 short pairs —
real memory docs at max_len=320 cost ~10× more.** Sync rerank is dead
on this hardware at every depth; even CPU bge-server was ~76 s/query
at d30 (Dec-8 eval). No sync candidate fits ~500 ms.

## Async-refine assessment

Async costs zero critical-path latency: `memory_search` returns the
dense top-10 immediately (today's behavior), a background job reranks
the deep pool, and the refined ranking replaces/augments the result
on the next turn or an explicit refresh. At observed rates a voice
session issues a handful of searches/minute — omen's GPU (currently
~0% util, v2-m3 fp16 ≈2.3 GB fits in the 4 GB card alongside the llama
pin, bench peaked 3.7 GB) absorbs d30 reranks (~15 s each) trivially.
Quality delivered = the d30/d50 rows above — the full +0.19–0.22
nDCG@10 win, not the d10 sliver.

Depth pick for async: **d30 recommended** (0.674 ndcg, ~60% of the d50
gain at ~60% of the GPU time); d50 if GPU contention proves a
non-issue (0.712, ~24 s/query background). Both far exceed the d10
floor — do NOT ship shallow rerank.

## What was rejected and why

- **Sync v2-m3 any depth**: d5 = 2.5 s p50 — 5× over budget.
- **Sync base any depth**: d5 = 749 ms p50 — still over, and base tops
  out at +0.15 nDCG vs v2-m3's +0.22.
- **KEEP-DENSE-ONLY**: not forced — async delivers the quality win at
  no user-visible latency. Dense-only remains the correct fallback
  inside the async pattern (rerank timeout/error → serve dense).

## Follow-up

Implementation card filed: **prod-rerank-async-wire** — wire
async-refine into the memory_search path (dense-now + background
deep-rerank + refined-swap), including a GPU-enabled rerank leg on
omen (bge-rerank.service is currently CPU-forced by drop-in), auth,
queue/throttle, TTL, dense fallback.

## Artifacts / verify

- Fixture (canonical): `idc03:~/data/embedeval-rerank/` —
  queries.jsonl, docs.jsonl, pools-dense.json, qrels-dense{,-seen}.json,
  fetch.log, judge.log.
- Committed: `evals/embed-rerank-bench-2026-12-20/` — fetch_pools.py,
  judge.py, score_pairs.py, depth_score.py, debug_q28.py, pools/qrels/
  scores/latency/depth-score JSONs. docs.jsonl + queries.jsonl NOT
  committed (memory-bank text; live at the idc03 path).
- Reproduce: fetch pools → judge → `score_pairs.py scores|latency` on
  omen → `depth_score.py --scores scores-v2m3.json --scores
  scores-base.json`.
