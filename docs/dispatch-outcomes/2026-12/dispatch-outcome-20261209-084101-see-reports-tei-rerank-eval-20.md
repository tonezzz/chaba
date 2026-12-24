# Dispatch outcome — tei-rerank-adoption (latency bench)

Card: `tei-rerank-adoption` — see `reports/tei-rerank-eval-2026-12-08.md`
recommendation; scope = latency bench BEFORE any prod search-path
wiring. **No prod wiring was done.**

## What I did

1. Recovered the eval report + artifacts: the prior dispatch's merge
   was held upstream (test-gate failure), so `reports/tei-rerank-eval-
   2026-12-08.md`, `evals/tei-rerank-2026-12-08/`, its SSOT job file and
   outcome doc were still unmerged on the con01 worktree — copied them
   verbatim onto this branch so they land (identical blobs merge
   cleanly if merge-sweep later lands the original too).
2. Built `evals/tei-rerank-latency-2026-12-09/`:
   - `latency-bench.py` — scores mode (full 30 per-pair scores per
     query, resumable) + latency mode (per-depth timing), same pools/
     payloads as the eval.
   - `depth-score.py` — offline nDCG@10/MRR/P@5 rescore at depths
     5–30 from saved score vectors (no re-inference).
   - `gpu-probe.py` — standalone transformers fp16/fp32 VRAM+ms/pair
     probe (run on omen, exits; touches no units).
3. Ran the matrix: con01 TEI-CPU quadlet (48q scores @d30 + 12q
   latency @d10/d20), omen bge-rerank-server.py (12q × d10/20/30),
   omen TEI-CPU quadlet (failed to start under load), omen GPU
   (TEI-cuda image attempt + fp16 probe).

## Results (full detail: reports/tei-rerank-latency-2026-12-09.md)

- **con01 TEI-CPU** (quietest fleet host, shared load ~2–19):
  d10 p50 9.8s, d20 p50 36.7s, d30 p50 59.8s / p95 113.1s (n=48).
  CPU = async-only for search.
- **omen bge-server** (CPU-forced, host in swap-death load 25–50):
  ~30–60s flat regardless of depth — contention-dominated.
- **omen TEI-CPU quadlet**: never reached /health in 28min under
  load; stopped. GPU probe afterwards: fp16 bge-reranker-v2-m3 =
  ~1.15G VRAM, **96ms/pair under GPU contention → ~3s at d30**.
- **TEI turing/cuda image CANNOT serve this model** — candle CUDA
  backend init fails (`cannot find tensor
  embeddings.word_embeddings.weight`); GPU path = transformers
  server (bge-rerank-server.py fp16), not stock TEI cuda.
- **Depth knee = 20**: nDCG@10 0.718 vs 0.752 @d30 — keeps ~84% of
  the lift at ~2/3 pair cost; d25≈d20. d30 row reproduces the eval's
  0.7523 exactly (sanity PASS).

## Recommendation handed to the card

Serving: bge-server fp16 for GPU now / TEI-CPU for dedicated-CPU
async leg (no TEI-cuda without ONNX export). Host: omen GPU fp16 is
the only sub-5s path, gated on tei-cuda-leg-vram-budget cleanup;
con01-class CPU = async only. Depth 20. Integration: async rerank
first; sync needs GPU.

## Host state after bench (verified)

- con01: tei-rerank-bge stopped, no tei containers.
- omen: tei-rerank-cuda-bench container removed; tei-rerank-bge
  inactive/reset-failed; bge-rerank.service left active (pre-existing
  prod stopgap); VRAM back to ~2.3G used / ~1.4G free.

## How to verify

- `reports/tei-rerank-latency-2026-12-09.md` — tables + findings.
- `evals/tei-rerank-latency-2026-12-09/out/` (gitignored, on idc02
  worktree): `scores-tei-con01.json` (48×30 scores),
  `lat-*.json`, `depth-score.json`, run logs.
- `python3 evals/tei-rerank-latency-2026-12-09/depth-score.py
  --arm tei-con01` reproduces the depth table (needs
  `out/inputs/` — docs.jsonl etc. from idc03:/tmp/embedeval or the
  con01 dispatch scratch).

lessons:
- Run latency benches single-client per backend — a concurrent
  scores pass inflated d10 p50 ~3x; sequence arms on one service.
- TEI cuda/candle silently can't serve XLM-R cross-encoders — check
  backend init logs before blaming VRAM.
- omen GPU fits fp16 bge-reranker-v2-m3 in ~1.15G even with both
  llama pins resident; fp32 (~2.3G) would not.
- Pool token volume, not host class, dominates rerank latency
  variance (corr ~0.8) — report per-query spread, not just p50.
- reports/* is gitignored — force-add report files (`git add -f`);
  evals/*/out/ is ignored — keep tokens/inputs there, never commit.
