# TEI reranker eval — 2026-12-08 (card tei-reranker-eval-complete)

Follow-up to SYS-2038 (`tei-hf-serving-eval`): Phase C proved TEI rerank
infra works but stopped at partial-n EN-only. This run completes the
eval: 50 real queries, exactly half Thai, four arms, top-10 graded
relevance.

**Verdict: ADOPT-WORTHY.** `bge-reranker-v2-m3` lifts nDCG@10 by
**+0.21** vs vector-only (95% CI [+0.13, +0.30], 38W/7L/3T), consistent
on EN (+0.25) and TH (+0.18). `gte-multilingual-reranker-base` is
positive but weaker (+0.11 overall, only +0.06 TH — CI barely clears
0 on the split that matters most). Both TEI-bge and the existing
bge-rerank-server serve the same weights and land within noise of each
other — TEI serving is quality-parity.

## Setup

- **Corpus/pools**: same judged snapshot as the 2026-11 bge-m3 eval —
  5,738 active docs across 23 mddb collections (ada memory banks,
  cms-pages, infrastructure-ssot, kb-*). Candidate pool per query =
  dense top-50 vector hits from the live bank `idc02:11028/v1`
  (bge-m3 space; per-collection `vector-search` merged by raw score,
  filtered to snapshot ids — identical method to
  `scripts/ada/bge-hybrid-judged.py`).
- **Queries**: 50 total, 25 EN / 25 TH.
  - 39 reused from the judged 48-query set (25 EN after dropping 9
    near-duplicate phrasings, 14 TH) — relevance from
    `qrels-bge-hybrid.json` (Gemini-judged, full-pool coverage).
  - 11 new Thai queries mined from
    `experiments/query-cache-phase0/bankq-corpus-20261008.jsonl` (real
    `ada_memory_search` calls: KK identity, flood relief, VPS plan,
    homework, washer parts, voice-over, Royal Society, pending work,
    Liam/Noel clip). Fresh dense pools pulled live; union-of-arms
    top-10 judged with the same Gemini rubric on idc03
    (`evals/tei-rerank-2026-12-08/qrels-new-th.json`). 2 of the 11
    (voice-over, Royal Society) had zero judged-relevant docs and are
    excluded from metrics per convention → n=48 (EN 25 / TH 23).
- **Rerank depth**: 30 (serving param — prod picks depth by latency
  budget; disclosed). Metrics use top-10.
- **Doc text to rerankers**: first 1200 chars (each serving truncates
  internally: TEI ~512 tok, bge-server 320 tok).

## Arms

| arm | model | serving | host | device |
|---|---|---|---|---|
| vector | — (dense order) | mddb bank | idc02 | — |
| tei-bge | BAAI/bge-reranker-v2-m3 | HF TEI cpu-1.10.1 quadlet | con01 :11441 | CPU, contended |
| tei-gte | Alibaba-NLP/gte-multilingual-reranker-base | HF TEI cpu-1.10.1 quadlet | con01 :11442 | CPU, contended |
| bge-server | BAAI/bge-reranker-v2-m3 (same weights as tei-bge) | `scripts/ada/bge-rerank-server.py`, HF transformers fp32 max_len=320 | omen :11555 | CPU (`CUDA_VISIBLE_DEVICES=-1` unit override) |

Host notes: omen GPU (GTX 1650) was busy — the embed CUDA bench
(`tei-embed-bge-m3-cuda`, card tei-cuda-leg-vram-budget) plus load
~35 — so TEI legs ran on con01 CPU per the card's fallback. con01 was
also loaded (load ~10-20; ollama + immich); latency is under realistic
shared-host contention at CPUWeight=50, and TEI logs show most of the
wall time was internal queueing, not inference. bge-server runs CPU on
omen by deliberate unit config (99-cpu-priority drop-in +
CUDA_VISIBLE_DEVICES=-1), not GPU — its numbers are the *current
production-shaped* lane.

## Results (n=48 judged queries)

### Overall

| arm | nDCG@10 | MRR | P@5 | rel@top10 |
|---|---:|---:|---:|---:|
| vector | 0.539 | 0.683 | 0.479 | 3.83 |
| tei-bge | **0.752** | **0.840** | **0.596** | 4.81 |
| tei-gte | 0.653 | 0.725 | 0.513 | 4.48 |
| bge-server | 0.740 | 0.823 | 0.592 | 4.77 |

Paired nDCG@10 Δ vs vector (bootstrap 95% CI, 2000 resamples):

| arm | mean Δ | 95% CI | W/L/T |
|---|---:|---|---|
| tei-bge | **+0.213** | [+0.125, +0.301] | 38/7/3 |
| bge-server | +0.201 | [+0.115, +0.296] | 38/7/3 |
| tei-gte | +0.114 | [+0.033, +0.191] | 28/17/3 |

### English (n=25)

| arm | nDCG@10 | MRR | P@5 |
|---|---:|---:|---:|
| vector | 0.456 | 0.562 | 0.360 |
| tei-bge | **0.705** | 0.732 | 0.464 |
| tei-gte | 0.623 | 0.643 | 0.392 |
| bge-server | 0.702 | 0.720 | 0.464 |

### Thai (n=23)

| arm | nDCG@10 | MRR | P@5 |
|---|---:|---:|---:|
| vector | 0.629 | 0.813 | 0.609 |
| tei-bge | **0.804** | **0.957** | **0.739** |
| tei-gte | 0.685 | 0.813 | 0.644 |
| bge-server | 0.782 | 0.935 | 0.730 |

TH ΔnDCG@10 vs vector: tei-bge **+0.175**, bge-server +0.153,
tei-gte +0.056.

### Latency (per query, rerank depth=30, contended CPU)

| arm | p50 | p95 | mean | max |
|---|---:|---:|---:|---:|
| vector | ~0 | ~0 | ~0 | ~0 |
| tei-bge | 111.6s | 241.3s | 122.6s | 293.3s |
| tei-gte | 52.3s | 81.4s | 49.1s | 94.4s |
| bge-server | 76.5s | 101.4s | 75.4s | 178.8s |

These are **not** production-representative: shared contended CPU,
TEI internal queue-time dominated (e.g. 106s queue vs 33s inference on
the slowest call), depth-30. A dedicated CPU lane, shallower depth
(10–20), or any GPU leg would be 1–2 orders of magnitude faster —
that is an adoption-card measurement, not this eval's.

## Recommendation

1. **Model: `BAAI/bge-reranker-v2-m3`.** Wins overall and on both
   language splits; tei-gte is a distant second (its TH lift is within
   noise of the gate). gte's multilingual branding did not beat bge on
   Thai — bge-reranker-v2-m3 is itself multilingual (XLM-R backbone).
2. **Serving: TEI preferred, bge-server acceptable stopgap.** tei-bge
   and bge-server are the same weights — quality parity confirmed
   (0.752 vs 0.740, overlapping CIs). TEI gives standard `/rerank`,
   batching, auto-truncate, health — the right long-term leg (and the
   cuda image path exists for the GPU follow-up). bge-server is
   already deployed + authed (MEM-1129 arm) — zero new infra if a CPU
   stopgap is wanted.
3. **Latency is the real adoption gate, not quality.** +0.21 nDCG is
   decisive; p50 ~76–112s/query on contended CPU is not shippable for
   interactive search. Follow-up card should bench: (a) TEI cuda
   quadlet on omen (VRAM is the constraint — 4GB card shared with
   embed pin), (b) dedicated CPU lane or CPUWeight raise, (c) depth
   10–20 vs 30 quality/latency tradeoff. Async/post-search rerank is
   also viable since rerank is additive, not blocking retrieval.
4. **Integration path:** LiteLLM TEI-rerank leg or direct
   `/rerank` call behind the same pool/shim pattern as embed — decide
   in the adoption card; do NOT wire into prod search path from this
   eval (scope was eval-only).

## Caveats

- Grading: 39 queries reuse the prior Gemini-judged qrels (same judge
  + rubric as all bge-m3 evals); 11 new TH queries judged the same way
  on the union-of-arms top-10 only (metrics only see top-10). No human
  grading — consistent with the repo's established eval method.
- tei-bge and bge-server are the *same model* — treat their two rows
  as a serving comparison, not independent evidence.
- Rerank depth 30 of a 50 pool; docs ranked 31–50 could not reach
  top-10 (minor, disclosed).
- con01 TEI latency inflated by co-tenant idle-spin (observed ~200%
  CPU on idle tei-gte) and ollama/immich load; absolute numbers are
  host-class evidence, not SLAs.

## Artifacts

`evals/tei-rerank-2026-12-08/` — queries50.jsonl, pools-new.json,
qrels-new-th{,-seen}.json, ranks-{vector,tei-bge,tei-gte,bge-server}.json,
lat-*.json, score-results.json, runner/judge/score scripts.
Inputs (not committed): docs.jsonl snapshot + bge-hybrid hits +
qrels-bge-hybrid.json live at `idc03:/tmp/embedeval/` (also
`/tmp/tei-rerank-eval/` for this run's judge state).
