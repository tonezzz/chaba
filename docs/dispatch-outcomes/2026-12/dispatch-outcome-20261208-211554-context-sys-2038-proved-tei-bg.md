# Dispatch outcome — tei-reranker-eval-complete (2026-12-08)

## What was done

Completed the SYS-2038 Phase-C rerank eval end-to-end: 50 real queries
exactly half Thai (25 EN / 25 TH), four arms over dense top-50 vector
pools from the live idc02:11028 mddb bank (bge-m3 space), rerank depth
30, top-10 graded relevance.

- Eval set: 39 queries reused from the judged 2026-11 bge-m3 corpus
  (25 EN subset + 14 TH, qrels-bge-hybrid.json) + 11 new Thai queries
  mined from `experiments/query-cache-phase0/bankq-corpus-20261008.jsonl`
  with fresh live pools and union-of-arms top-10 judged by the same
  Gemini rubric on idc03 (judge-new.py). n=48 after 2 zero-relevant
  queries dropped per convention.
- Infra: omen GPU was busy (embed CUDA bench + load ~35) → TEI rerank
  quadlets run on con01 CPU (started failed units; warm tei-hf-cache,
  ~2min to healthy). bge-rerank-server.py confirmed cross-encoder
  (bge-reranker-v2-m3) at omen:11555, authed, running CPU by unit
  config (CUDA_VISIBLE_DEVICES=-1).
- All 4 arms × 50 queries completed; both TEI units stopped after eval.

## Result

| arm | nDCG@10 | Δ vs vector | TH Δ |
|---|---:|---:|---:|
| vector | 0.539 | — | — |
| tei-bge (bge-reranker-v2-m3/TEI) | 0.752 | **+0.213** CI[+0.125,+0.301] | +0.175 |
| bge-server (same weights/HF) | 0.740 | +0.201 | +0.153 |
| tei-gte | 0.653 | +0.114 | +0.056 |

Gate (≥+0.03 consistent EN+TH): **PASS decisively for
bge-reranker-v2-m3**; gte marginal on TH. TEI vs HF serving of the
same weights = quality parity. Latency on contended CPU (p50 52–112s
per 30-doc query) is the adoption gate, not quality — flagged for the
follow-up adoption card (GPU leg / dedicated CPU / depth 10–20).

## Deliverables (committed on dispatch branch)

- `reports/tei-rerank-eval-2026-12-08.md` — full report + recommendation
- `evals/tei-rerank-2026-12-08/` — queries, pools, qrels, ranks,
  latency, score-results, runner/judge/score/fetch scripts, README
- `docs/ssot/jobs/infrastructure/2026-12-08-tei-rerank-eval.yml` — trail

Verify: `python3 evals/tei-rerank-2026-12-08/score.py` needs the four
idc03:/tmp/embedeval input files (paths in evals README); metrics are
also precomputed in `score-results.json`.

## Notes / follow-ups

- Adoption (MDDB/Weaviate rerank stage or LiteLLM TEI-rerank leg) is a
  follow-up card per scope — recommendation: bge-reranker-v2-m3, TEI
  preferred, latency bench first.
- con01 TEI units left installed but inactive (idle candle backend
  burns ~200% CPU — worth a bench-only profile or disable).

lessons:
- TEI cpu-1.10.1 quadlets with `--max-batch-tokens 4096` reject a
  50-text /rerank call with 422 — client-chunk to ~8 texts/request or
  raise the flag; router queue_time can dominate wall time under CPU
  contention (check journal `queue_time=` vs `inference_time=` before
  blaming the model).
- Idle text-embeddings-router (candle) spins ~200% CPU busy-waiting —
  stop bench units when done or they silently steal cores from the
  next eval leg.
- The judged eval corpus + qrels + hits for the whole bge-m3 memory
  eval still live at `idc03:/tmp/embedeval/` — reusable for any future
  retrieval/rerank eval; bankq-corpus-20261008.jsonl in-repo has 55 TH
  queries (only 25 used here).
- bge-rerank-server.py is a cross-encoder serving bge-reranker-v2-m3
  (not a bi-encoder) and runs CPU on omen via CUDA_VISIBLE_DEVICES=-1
  — auth token lives in omen's ~/.config/secrets/bge-rerank.env.
