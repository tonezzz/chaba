# BGE cutover probes — 2026-12-19 (card bge-cutover-three-probe-eval)

Three cheap probes before the retire/overflow/cutover decision on
mddb-embed `:11028` (idc02, bge-m3 shadow bank). Recommendation at the
bottom. **No production config was changed — recommendation only.**

## Verified live state (2026-12-19 ~23:00 +07) — the card premise is stale

Probes surfaced a fact that reframes the whole decision:

- **Production embed path is already bge-m3, not Gemini.**
  `GET :11023/v1/stats` → `"provider":"bge-m3"`, `indexed:true`,
  `pendingEmbeddings:0`, `failedEmbeddings:0` (fresh stats). The
  leader's `MDDB_EMBEDDING_*` envs are commented out in
  `stacks/idc03/mddb/mddb.container` (2026-12-07 storm shutdown), yet
  `mddb_embedding_provider_configured=1` and index-embed failures log
  `ollama API error (status 504): {"error":"no upstream answered in
  time"}` — a string that exists **only** in `embed-pool-shim.py:410`.
  Provider config is persisted (mddb.db) and points at the shim.
- **embed-pool-shim :11436 upstreams are pure ollama/bge-m3** (omen
  primary + defer tier); the gemini proxy is NOT in the pool — the
  wrong-space hazard noted 2026-11-18 is closed by construction.
- **gemini-ollama-proxy :11435 is idle**: `/health` → `ok_total:2`,
  `or_calls_today:0`, `paid_calls_today:0`, `free_keys:6`. There is no
  Gemini embed traffic to budget.
- `:11027` cms and `:11028` embed banks: `MDDB_EMBEDDING_MODEL=bge-m3`
  in their container files — confirmed.
- `:11028` still live: `mddb-embed.service` active on idc02,
  `embed-lane-banks.timer` firing hourly (`--budget 600`).
- `bge-rerank.service` on omen is **CPU-forced**
  (`CUDA_VISIBLE_DEVICES=-1` drop-in): `/health` → `device:"cpu"`,
  `served:95`. The 1.1–1.4 s `rerank_ms` soak numbers were CPU numbers.
- omen GPU at probe time: 0% util, 2333/4096 MiB used (llama pins only).

Consequence: the Nov bge-m3 migration + the 2026-12-07 embed shutdown
already moved production dense retrieval to bge-m3. What production
serves today is the **dense-only BGE arm** (the ~MRR .767-class arm on
the old judged set) — the reranker that reached parity (.938) lives
only in the shadow/eval path, not in `memory_search`.

## Probe 1 — DISTILLED-BGE: PASS on recorded evidence (with caveats)

The distillation pilot already ran 2026-11-08 — as a **linear
closed-form map** BGE-M3 1024d → Gemini 768d on 8,109 doc pairs, not a
fine-tuned checkpoint (full FT was judged unnecessary). Recorded on
card `embed-space-eval` comms 2026-11-08:

- mean cosine to Gemini teacher = **.9493**
- expanded-qrels (the same `qrels-bge-hybrid.json` 48-query judged set):
  distilled **r@5 .235 / MRR .871** (EN .216/.848, TH .283/.929)
- vs baselines: BGE dense .224/.767, Gemini .244/.893,
  top-10 rerank .262/.938

**Gate check: MRR .871 ≥ .85 → PASS.** BGE geometry is near-isometric
to Gemini's; the gap is bridgeable without a reranker.

Caveats the execution card must carry:

- The map targeted **Gemini space** — production banks are now bge-m3
  space, so this exact arm does not plug into today's indexes. What it
  proves is that a cheap projection/distillation closes most of the
  dense gap; a same-space variant (symmetric projection stored as bank
  vectors, or a real fine-tune) is unproven.
- **Artifacts**: teacher vectors preserved at
  `idc03:~/data/embedeval-distill/` (`docs.jsonl`, `queries.jsonl`,
  `vec-gemini.jsonl` 24.6 MB, `vec-gemini-queries.jsonl`, 31 MB total,
  saved 2026-11-25). The map weights and `qrels-bge-hybrid.json` were
  in `/tmp/embedeval` — **gone fleet-wide** (verified idc03 today).
  Re-running the judged eval needs BGE re-embed of the docs (local
  ollama, cheap-ish) + re-judging ~4.8k candidates with Gemini (not
  cheap). Accept the recorded number or budget a fixture rebuild.

## Probe 2 — TEI-RERANK-LATENCY: GPU leg measured; TEI-GPU is architecturally blocked

Prior art (already on file):
`reports/tei-rerank-eval-2026-12-08.md` (quality: tei-bge nDCG@10 .752
vs vector .539, ADOPT-WORTHY) and `reports/tei-rerank-latency-2026-12-09.md`
(depth knee = 20; TEI cuda image **cannot serve** bge-reranker-v2-m3 —
candle CUDA lacks the XLM-R cross-encoder arch; transformers fp16 is
the only GPU path; CPU legs are tens-of-seconds — not interactive).

New measurements this dispatch (omen GTX 1650, near-idle, fp16,
`gpu-probe.py`-style, 32 short pairs @ max_len 320 — optimistic vs
real 320-token doc pairs, see caveat):

| model | ms/pair (idle GPU) | vs contended 12-09 | vs live CPU soak |
|---|---:|---:|---:|
| bge-reranker-v2-m3 fp16 | **45** | 96 | ~110–140 effective |
| bge-reranker-base fp16 | **13** | — | — |
| jina-reranker-v2-base-multilingual | not measured — needs `einops` in the omen ml-venv (no pip); ~278M params ⇒ expect ~13–20 ms/pair | | |

Extrapolation to the ~500 ms voice budget (dense fetch ~200–390 ms warm
+ rerank):

- v2-m3 @ depth-10 ≈ 450 ms rerank → **~650–840 ms total — borderline,
  likely over**; @ depth-5 ≈ 225 ms → fits.
- bge-reranker-base @ depth-10 ≈ 130 ms → **comfortably inside budget**,
  *if* quality holds — unmeasured (needs the judged fixture, which is
  gone; see below).
- TEI-on-GPU: **not available** for this model without an ONNX export —
  the "idle GPU TEI" leg of the probe is answered: use
  `bge-rerank-server.py`/transformers, not a TEI cuda quadlet.

Depth (top-5 vs top-10): the Nov ablation on saved GPU ranks gave
top10 .262/.938 > top20 .251/.892 > top30 .263/.887 > top50 .260/.869
(deep pools dilute); the Dec-9 offline rescore gave the nDCG knee at
depth 20. **top-5 candidate depth was never scored** — at depth 5 the
reranker orders only 5 candidates and the output top-10 needs a dense
tail; quality is unknown. The saved per-pair scores
(`evals/tei-rerank-latency-2026-12-09/out/`, gitignored) and the
`/tmp/embedeval` pools/qrels are gone, so rescoring needs a fixture
rebuild (dense pools are re-fetchable from live banks; qrels need
re-judging).

## Probe 3 — FREE-LANE-OVERFLOW: MOOT — there is no Gemini lane to overflow from

The open design in `embed-free-lane-daily-budget` assumed Gemini
free-lane was the production embed path. Verified today: **zero Gemini
embed traffic** (proxy `ok_total:2`). All three planes embed bge-m3 via
the local pool — bulk and query embeds already share the local lane.
The card's imagined overflow ("bulk/index → local bge when Gemini
quota spent") is already the steady state.

Where the budget *would* live if a Gemini tier is ever reintroduced:

- **Proxy-side token bucket** (recommended): the 2026-11-18 work already
  implemented `FREE_GEMINI_HOURLY_BUDGET` / `FREE_GEMINI_BULK_DAILY_BUDGET`
  / `PAID_GEMINI_BULK_ALLOW` + `x-embed-lane: bulk` marking in
  `scripts/mddb/gemini-ollama-proxy.mjs` and `EMBED_POOL_LANE` in
  `scripts/nest/embed-pool-shim.py` — merged but **never deployed**
  (live proxy lacks the code; it carries the GEMINI_FREE_KEYS keyring +
  or-gw patches instead — reconcile before any deploy, per the
  11-18 change-record's `live_drift_warning`).
- mddbd-side job-type distinction is architecturally cleaner
  (`EmbeddingJob` is index-only by construction; query embeds never
  queue) but requires mddb-fork work — not justified while Gemini
  carries no traffic.
- Cross-space reroute is impossible by construction: bulk embeds
  destined for a gemini-768 bank cannot be served by the bge-m3 pool
  (wrong space = corrupt index). For any future gemini-space plane,
  overflow = OR-paid capped leg or defer-to-next-day, never bge.

## Recommendation: **RETIRE :11028** (with two follow-ups)

Rationale:

1. The embed-space cutover the card was gating **already happened
   de-facto** — production `:11023` serves bge-m3 dense via the pool.
   `:11028`'s remaining consumers are shadow/eval scripts only, and
   the shadow's original purpose (validate bge against a gemini prod)
   is obsolete — prod *is* bge now; the shadow compares bge vs bge.
2. KEEP-AS-OVERFLOW is moot — no Gemini quota exists to overflow.
3. CUTOVER-CANDIDATE is reframed: probe 1 passed on recorded evidence,
   but the distilled arm targeted gemini space and the map/qrels
   artifacts are lost; more importantly the serving gap that remains
   is **rerank**, not embed space. Dense-only bge (~MRR .767 class) is
   what prod serves today — below the old gemini bar (.893) and far
   below reranked bge (.938).

Suggested execution (separate card):

- Stop `mddb-embed.service` + `embed-lane-banks.timer` on idc02; keep
  the DB ~7 days for rollback per host-hygiene; disable/remove the
  `ADA_BGE_SHADOW_*` envs in ada-voice backends (shadow fails soft but
  would spam `status=error` against a dead plane).
- New card: **prod rerank adoption** — the real open decision. GPU leg
  now measured viable (~45 ms/pair idle v2-m3, ~13 ms/pair
  bge-reranker-base); depth-10 v2-m3 is borderline vs the ~500 ms voice
  budget, base-model depth-10 fits if quality holds. Needs a judged
  fixture rebuild (pools re-fetchable; qrels re-judge ~4.8k candidates)
  before picking model+depth. Async rerank remains the low-risk first
  wire.
- Housekeeping: `stacks/idc03/mddb/mddb.container` commented envs are
  stale vs persisted provider config — reconcile the file with reality
  (provider=bge-m3 via :11436) so the next redeploy doesn't silently
  change behavior; consider whether index embeds should keep
  requeueing against a degraded pool (devin-handoff 504/requeue churn
  seen in logs today, maxAttempts=50).

## Artifacts / how to verify

- This report: `docs/reports/bge-cutover-probes-2026-12-19.md`
- GPU probe scripts used: `evals/tei-rerank-latency-2026-12-09/gpu-probe.py`
  (+ ad-hoc `/tmp/gpu-probe-light.py`, `/tmp/gpu-probe-jina.py` on omen)
- Verify live claims:
  - `ssh idc03 'curl -s http://100.102.134.91:11023/v1/stats'` → provider bge-m3
  - `ssh idc03 'curl -s http://127.0.0.1:11435/health'` → ok_total ~2
  - `ssh idc03 'curl -s http://100.102.134.91:11436/health'` → ollama-only upstreams
  - `ssh tony-omen 'curl -s http://100.75.102.88:11555/health'` → device cpu
  - `ssh idc02 'systemctl --user is-active mddb-embed.service embed-lane-banks.timer'` → active
