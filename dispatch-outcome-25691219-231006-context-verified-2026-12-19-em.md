# dispatch-outcome — bge-cutover-three-probe-eval (2026-12-19)

## What was done

Ran the three probes and wrote the deliverable report
`docs/reports/bge-cutover-probes-2026-12-19.md` plus decision record
`docs/ssot/jobs/ada/2026-12-19-bge-cutover-probe-decision.yml`
(committed on the dispatch branch, not pushed).

## Headline findings (verified live, not from memory)

- **The card's central premise is stale**: production embed is already
  bge-m3, not gemini-embedding-2. `:11023/v1/stats` → `provider:bge-m3`,
  indexed, 0 pending/failed. The commented-out `MDDB_EMBEDDING_*` envs
  don't reflect reality — provider config persisted and points at
  embed-pool-shim :11436 (proven by the shim-unique 504 string in mddb
  logs). gemini-ollama-proxy :11435 has `ok_total:2` — no Gemini embed
  traffic exists.
- **Probe 1 (distilled-BGE)**: already ran 2026-11-08 as a linear
  closed-form map — recorded MRR **.871** / r@5 .235 on the same judged
  set → passes the ≥.85 gate. Caveats: map targeted gemini space (prod
  is now bge space); map weights + qrels lost with `/tmp/embedeval`;
  teacher vectors preserved at `idc03:~/data/embedeval-distill/`.
- **Probe 2 (rerank latency)**: TEI cuda image cannot serve the XLM-R
  reranker (candle gap — documented 12-09). New idle-GPU measurements
  on omen: bge-reranker-v2-m3 fp16 **45 ms/pair**, bge-reranker-base
  **13 ms/pair** (vs ~110–140 ms/pair effective in the CPU soak that
  produced the 1.4 s numbers — the live service is CPU-forced).
  jina untested (needs einops in the omen venv). Lighter-reranker
  *quality* and top-5-vs-10 depth are blocked: judged qrels + score
  fixtures are gone; rebuild needs re-judging ~4.8k candidates.
- **Probe 3 (free-lane overflow)**: moot — no Gemini lane to overflow
  from; all planes already on the local bge pool. If a Gemini tier
  returns, budget belongs proxy-side (code merged 11-18, undeployed).

## Recommendation

**RETIRE :11028** — stop `mddb-embed.service` + `embed-lane-banks.timer`
on idc02, keep DB ~7d rollback, disable `ADA_BGE_SHADOW_*` envs (the
shadow is now bge-vs-bge — obsolete). Execution gets its own card.

Bigger finding surfaced for follow-up: prod `memory_search` currently
serves **dense-only bge-m3** (~MRR .767 class on the old judged set) —
below the old gemini bar and far below reranked bge (.938). The real
open decision is prod rerank adoption; the GPU leg is now measured
viable. Carded as a follow-up in the decision record.

## spec_coverage

- item: "Probe 1 — locate distillation checkpoint, eval dense-only vs Gemini on 48-query judged set"
  status: done
  note: "No fine-tuned checkpoint exists — pilot ran as linear closed-form map; recorded MRR .871 on qrels-bge-hybrid already answers the gate. Artifact/qrels loss documented; reproduction cost assessed (teacher vecs preserved, re-judge not cheap)."
- item: "Probe 2 — re-measure bge-reranker-v2-m3 via TEI on idle GPU; score lighter rerankers; top-5-vs-10 depth"
  status: partial
  note: "TEI-GPU leg answered (architecturally blocked — candle CUDA gap, transformers is the GPU path). Idle-GPU ms/pair measured for v2-m3 (45) and bge-reranker-base (13); jina blocked on missing einops. Lighter-reranker QUALITY and top-5 depth could not be scored — judged fixture (/tmp/embedeval, evals out/) is gone fleet-wide; rebuild path documented."
- item: "Probe 3 — resolve free-lane overflow design; write recommendation into ssot.jobs.yml note or decision doc"
  status: done
  note: "Resolved as moot under verified live state (zero Gemini embed traffic; all planes bge-m3). Design answer (proxy-side budget, code exists undeployed) written into docs/ssot/jobs/ada/2026-12-19-bge-cutover-probe-decision.yml + report."
- item: "Deliverable docs/reports/bge-cutover-probes-YYYY-MM-DD.md with 3 probe results + clear recommendation"
  status: done
  note: "docs/reports/bge-cutover-probes-2026-12-19.md — recommendation RETIRE :11028 with execution follow-ups."
- item: "Do NOT retire or reconfigure anything — recommendation only"
  status: done
  note: "No service/config changes made; only read-only probes + one pip-less probe attempt on omen (no package installed — venv has no pip; jina leg skipped)."

## Verify

- Report + decision record committed on `dispatch/25691219-231006-context-verified-2026-12-19-em`.
- Live claims re-checkable via the commands listed at the bottom of the report.

lessons:
- "mddb provider config can persist in mddb.db — commented-out MDDB_EMBEDDING_* envs do NOT mean embeddings are off; check /v1/stats provider field and podman logs for the shim-unique 504 string 'no upstream answered in time' (embed-pool-shim.py:410) to identify the real embed path."
- "/tmp/embedeval eval fixtures are ephemeral — the Nov judged qrels + score files are gone fleet-wide; only idc03:~/data/embedeval-distill/ (teacher vectors) survived. Any eval needing re-scoring must budget a fixture rebuild (re-judge ~4.8k candidates)."
- "omen's chaba-ml-gpu-venv has no pip — transformers trust_remote_code models needing einops can't load without manual env fix; bge-reranker-base loads fine fp16."
- "GPU probe caveat: gpu-probe.py uses short synthetic pairs — 45ms/pair is optimistic vs real 320-token doc pairs; treat as lower bound."
- "The live bge-rerank.service on omen is CPU-forced by a systemd drop-in (CUDA_VISIBLE_DEVICES=-1) — /health device:cpu; the 'GPU rerank' numbers in old docs may have been transformers-probe numbers, not the service."
