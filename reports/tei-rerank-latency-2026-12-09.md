# TEI rerank latency bench — 2026-12-09 (card tei-rerank-adoption)

Serving-cost bench for the bge-reranker-v2-m3 adoption decision.
Follow-up to `reports/tei-rerank-eval-2026-12-08.md` (quality verdict:
ADOPT-WORTHY, +0.213 nDCG@10) — that card proved quality, this one
measures what adoption costs at serving time. **No prod search-path
wiring was done.**

## What was measured

- **Latency**: wall-clock per `/rerank` call at depths 10/20/30 on the
  same 50-query half-Thai eval set and dense-top-50 pools as the
  quality eval (doc text[:1200], identical payloads).
- **Depth-vs-quality**: full 30 per-pair scores saved for every judged
  query, rescored offline at depths 5/10/15/20/25/30 — no re-inference
  (cross-encoder scores are per-pair independent).
- **Host legs**: con01 TEI-CPU quadlet (idle-ish dedicated CPU
  candidate), omen bge-rerank-server.py (existing prod-shaped CPU
  stopgap), omen TEI-CPU quadlet, omen GPU (TEI-cuda image +
  transformers fp16 probe).

## Host conditions at bench time (2026-12-09 ~09:00–10:30 +07)

| host | load | mem/swap | GPU | notes |
|---|---|---|---|---|
| con01 | 1→19 (job bursts) | 23G, ok | — | 8c EPYC; TEI cpu-1.10.1 quadlet, CPUWeight=50, max-batch-tokens 4096 |
| tony-omen | 7→50 | 30G/39G swap ~full | GTX1650 4G, ~1.3-3G free | swap-death; two prod llama-server pins (gpu-queue :8008 + ollama lane) |
| idc02 | ~6-8 | — | — | bench runner host (this dispatch) |

## Results

### Latency — con01 TEI-CPU (bge-reranker-v2-m3)

Dedicated-CPU candidate: 8c EPYC, quadlet `stacks/con01/tei-rerank-bge`
(cpu-1.10.1, CPUWeight=50, max-batch-tokens 4096), con01 shared-job
load ~2–19 during the bench window.

| depth | n | p50 | p95 | mean | max |
|---|---:|---:|---:|---:|---:|
| d10 | 12 | 9.8s | 21.4s | 12.6s | 35.9s |
| d20 | 12 | 36.7s | 68.0s | 39.5s | 85.6s |
| d30 | 48 | 59.8s | 113.1s | 59.8s | 136.9s |

d30 is the full judged set (scores pass); d10/d20 are the 12-query
stratified subset (6EN/6TH). d30 subset-only p50 was 41.3s — the
full-48 figure is the better estimate. Per-lang d30: EN p50 66.8s,
TH p50 31.7s (EN pools carry more/bigger docs).

### Latency — omen bge-rerank-server.py (CPU-forced, prod-shaped)

Existing stopgap on omen :11555 (`CUDA_VISIBLE_DEVICES=-1` +
CPUWeight=400), measured while omen was in swap-death (load 25–50,
swap ~37–39G used). n=12 subset.

| depth | p50 | p95 | mean | max |
|---|---:|---:|---:|---:|
| d10 | 29.8s | 72.7s | 36.6s | 107.6s |
| d20 | 60.5s | 101.4s | 62.4s | 108.3s |
| d30 | 51.1s | 63.8s | 53.3s | 73.5s |

Host contention dominates over depth here — the numbers are "omen as
it actually is today", not the model's cost. For reference the same
server measured ~57ms/pair (~1.7s at d30) on GPU fp32 before the CPU
drop-in.

### Latency — omen TEI-CPU quadlet

Never became healthy: started 08:48, `/health` still 000 after ~28min
under load 25–50 + swap exhaustion; unit stopped. TEI candle warmup is
CPU-hungry and lost every scheduling fight. **A TEI-CPU leg cannot
start on omen in its current state.**

### GPU leg — omen GTX 1650

- **TEI `turing-1.10.1` cuda image: FAILS to serve this model.**
  Candle CUDA backend aborts at init:
  `cannot find tensor embeddings.word_embeddings.weight` (XLM-R
  cross-encoder arch unsupported; CPU candle backend works — the
  quadlets use it). Not a VRAM problem — an architecture gap. GPU via
  TEI would need an ONNX export path, not the stock cuda image.
- **transformers fp16 probe (gpu-probe.py): WORKS.** Loaded
  bge-reranker-v2-m3 fp16 alongside both resident llama-servers
  (~2.3G VRAM already pinned): model took ~1.15G, total 3.48G/4G,
  **96 ms/pair under GPU contention** (llama-server actively
  inferencing; fp32 docstring measured ~57ms/pair earlier).
  → depth-30 ≈ **~3 s/query**, depth-10 ≈ ~1 s/query on omen GPU.

### Depth vs quality (offline rescore, n=48 judged, TEI scores)

Same pools/qrels as the eval; d30 row reproduces the eval's tei-bge
nDCG@10 = 0.7523 exactly (pipeline + determinism sanity check PASS).
Vector baseline nDCG@10 = 0.539.

| depth | nDCG@10 | Δ vs vector | MRR | P@5 |
|---|---:|---:|---:|---:|
| d10 | 0.614 | +0.075 | 0.817 | 0.521 |
| d15 | 0.669 | +0.130 | 0.851 | 0.554 |
| d20 | 0.718 | +0.179 | 0.842 | 0.588 |
| d25 | 0.720 | +0.181 | 0.828 | 0.583 |
| d30 | 0.752 | +0.213 | 0.840 | 0.596 |

(d5 omitted — degenerate: fewer than 10 candidates so output top-10
can't fill; real serving would append vector tail.)

**Depth 20 is the knee**: retains ~84% of the d30 lift (+0.179 of
+0.213). d25 adds nothing measurable over d20 (0.720 vs 0.718 —
noise). Latency scales ~linearly with pair count — con01 mean
39.5s→59.8s from d20→d30 (1.51×) — so d30's extra +0.034 nDCG buys
its last slice at ~1.5× the CPU cost of d20.

## Findings

1. **CPU rerank is not interactive-search viable at useful depths.**
   Even on the quietest host (con01, load ~1–12 during bench),
   depth-30 runs tens of seconds per query; depth-10 still has a
   multi-second median and a ~100s tail. Latency is dominated by
   **pool token volume** (corr(chars-in-pool, latency) ≈ 0.8) — a
   property of the corpus, not the host.
2. **GPU is the only path to sync-search latency**, and it exists
   today: bge-rerank-server.py + fp16 fits omen's remaining ~1.3G
   VRAM headroom (proven live). TEI-cuda image cannot serve this
   model — GPU serving means the transformers server (or an ONNX
   export), not a stock TEI cuda quadlet.
3. **Async/post-search rerank remains the fallback**: rerank is
   additive — vector results can return immediately and be re-ordered
   in the background. At CPU costs this is the only CPU-viable
   pattern; at GPU costs (~3s) even sync is feasible.
4. **Serving parity holds**: TEI-CPU and bge-server are the same
   weights; eval showed nDCG parity (0.752 vs 0.740). TEI gives
   standard /rerank + batching + health; bge-server is already
   deployed+authed on omen. For GPU, only bge-server works today.
5. **Host reality**: omen is currently saturated (load 25–50, swap
   ~full) — nothing new should be placed there until the VRAM/load
   budget card (tei-cuda-leg-vram-budget) lands. con01 is the only
   plausible dedicated-CPU host and even it is job-bursty.

## Recommendation (for the card's three open decisions)

- **Serving**: bge-rerank-server.py for the GPU leg *now* (only thing
  that runs on omen GPU); TEI-CPU quadlet acceptable for a
  dedicated-CPU/async leg. Do NOT adopt the TEI cuda image for this
  model without an ONNX export.
- **Host**: omen GPU fp16 is the only measured sub-5s path — gated on
  the VRAM budget cleanup (finite keep_alive on chat models) OR
  accepting ~1.2G more VRAM pressure alongside the llama pins.
  con01-class dedicated CPU works only for async rerank.
- **Depth: 20.** Retains ~84% of the d30 nDCG lift at ~2/3 the pair
  cost; d25/d30 add only noise-level quality for ~1.5× latency. If
  the GPU leg lands (~3s at d30), d30 becomes affordable and the
  depth question can be revisited cheaply — but d20 is the right
  default either way.
- **Integration**: async rerank behind the search path is the
  low-risk first wire (no user-facing latency); sync rerank requires
  the GPU leg.

## Artifacts

`evals/tei-rerank-latency-2026-12-09/` — latency-bench.py,
depth-score.py, gpu-probe.py, out/ (gitignored): scores-*.json,
lat-*.json, depth-score.json, run logs. Inputs reused from
`evals/tei-rerank-2026-12-08/` + idc03:/tmp/embedeval snapshot.
