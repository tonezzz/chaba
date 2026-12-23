# Async-refine rerank for memory_search

Card `prod-rerank-async-wire-memory-search-den-143170` · bench
`docs/reports/embed-rerank-bench-2026-12-20.md` (DECISION=ADOPT-ASYNC) ·
ada-voice drop: `integrations/ada-voice/` Drop 28.

## Why async

Sync rerank is measured dead on the only GPU (omen GTX 1650): v2-m3 at
depth-5 already costs ~2.5 s p50 against a ~500 ms voice budget, and the
Nov "45 ms/pair" figure was short-doc luck — real 320-token memory docs
cost ~490 ms/pair. Async hides the whole cost: `memory_search` returns
the dense top-k immediately (unchanged latency), a background job
reranks a deep pool, and the refined ranking serves the next matching
query.

## Architecture

```
memory_search(query)
  ├─ refined-cache lookup (sha1 of norm-query + bank-set + person + instance)
  │    hit + fresh → return refined hits {reranked: true, refined_age_s}
  └─ miss → dense path UNCHANGED (same fetches, same 8 s budget)
       └─ after result: rerank_refine.schedule() → asyncio task
            ├─ _bank_docs per bank (~depth-30 merged pool, ops collections skipped)
            ├─ POST {RERANK_URL}/rerank {query, docs[{id,text[:1200]}]}  (bearer)
            ├─ reorder by score → store top-limit hits, TTL 900 s
            └─ any error/timeout → log one line, store nothing (dense stands)
```

- Module: ada-voice `backend/rerank_refine.py`; wiring:
  `backend/memory_ops.py` (`memory_ops.rerank-refine.patch`).
- Key = normalized query + sorted searched-bank names + `person_entity`
  + instance — person-scoped banks never cross-serve.
- Throttle: `ADA_RERANK_MAX_INFLIGHT=1` (serialized on the shared GPU),
  `ADA_RERANK_MAX_QUEUED=8`, per-job `ADA_RERANK_TIMEOUT_S=35`, depth
  `ADA_RERANK_DEPTH=30` (bench: d30 nDCG@10 0.674 vs dense 0.488; do NOT
  ship <20 — d10 only +0.04).
- Enabled only when `ADA_RERANK_REFINE_ENABLED=1` AND `ADA_RERANK_URL`
  set — default off, so merging the drop changes nothing until env lands.

## Swap mechanism — cached-result swap (decision)

Spec offered follow-up turn injection vs cached-result swap; **chose
cached-result swap**:

- `memory_search` is stateless per call; a refined ranking is only
  meaningful for the query it was computed on. Injection would need
  provider plumbing (runner → realtime_provider `send_text_turn`) and
  risks unsolicited speech mid-conversation.
- The cache serves every caller — voice, REST, ada-ocb — with zero
  critical-path cost, and "explicit refresh" is free: after TTL expiry
  (or a changed bank set) the same query re-runs dense and re-queues a
  refine.
- Honest limitation: a *paraphrased* follow-up query misses the exact
  key and gets dense + its own refine. If miss-rate proves high, a
  follow-up card can add embedding-similarity lookup — deliberately not
  built now (needs a query-embed call per search).

## Serving leg (omen :11555)

- `bge-rerank.service` was CPU-forced by the
  `CUDA_VISIBLE_DEVICES=-1` drop-in from `tony-omen-gpu-rebalance.yml`
  (VRAM was needed for the phi3 llama pin).
- Restore GPU: `ansible-playbook playbooks/tony-omen-rerank-gpu.yml
  --limit tony-omen -e rerank_gpu_approved=true -e card_id=<card>` —
  removes the drop-in, restarts, asserts `/health device=cuda`.
- VRAM: v2-m3 fp16 ≈1.2 GiB; `scripts/ada/bge-rerank-server.py`
  `RERANK_DTYPE=auto` picks fp16 on cuda / fp32 on cpu. Bench peaked
  3.7 GB total on the 4 GB card — fits, but tight: if phi3/ollama OOMs,
  rollback = recreate the drop-in (playbook header has the content).
- Auth unchanged: `RERANK_AUTH_REQUIRED=1` + `RERANK_AUTH_TOKEN` from
  `~/.config/secrets/bge-rerank.env`; clients send
  `Authorization: Bearer <token>`.

## Env to set on ada backend units (idc03 prod, idc02 staging)

```
ADA_RERANK_REFINE_ENABLED=1
ADA_RERANK_URL=http://100.75.102.88:11555
ADA_RERANK_TOKEN=<same value as omen's RERANK_AUTH_TOKEN>
# optional: ADA_RERANK_DEPTH=30 ADA_RERANK_TTL_S=900
#           ADA_RERANK_TIMEOUT_S=35 ADA_RERANK_MAX_INFLIGHT=1
```

## Verify

1. `curl -s http://100.75.102.88:11555/health` → `device: "cuda"`.
2. Deploy ada-voice drop (staging idc02 first), set env, restart units.
3. Replay real `memory_search` queries (voice or `/api/tools/call`):
   first call returns dense hits and queues a refine; journal shows
   `rerank_refine status=ok pool=N served=M total_ms=...`; repeat the
   same query within 15 min → `reranked: true`.
4. Kill the rerank endpoint / point `ADA_RERANK_URL` at a dead port:
   dense results must be byte-identical and journal shows
   `rerank_refine status=error` — voice path never blocks.

### Lab verification — DONE 2026-12-20 (card spec-gap remainder)

Executed on the `ada-dev` lane (tony-omen :8005, ADA_INSTANCE_ID=dev,
Drop 28 applied to `~/CascadeProjects/ada-voice` working tree +
`ADA_RERANK_*` env in `ada-dev.env`):

- Serving leg: `tony-omen-rerank-gpu.yml` ran for real — drop-in
  removed (backup at
  `~/.local/share/chaba-backups/tony-omen-rerank-gpu/<ts>/override.conf`
  on omen), `/health` → `device: "cuda"`, VRAM 3493/4096 MiB.
  Unauthenticated `POST /rerank` → 401 (auth intact).
- Refine lands: `ada_memory_search("gesture pointer cursor YOLO bounding
  boxes")` → dense hit in 239 ms, then `rerank_refine status=ok
  pool=1 served=1 total_ms=686`; repeat query served the refined hit
  (`rerank_score=2.5137`, `banks_ms=0` — no dense bank fetch, plus a
  `/v1/add` use-record replay).
- Failure fallback: `ADA_RERANK_URL` pointed at a dead port + restart →
  both calls returned the identical dense hit (~90 ms,
  `rerank_score` absent) and journal logged `rerank_refine
  status=error error_type=ConnectError` — silent, non-blocking.
  Env restored + restarted; refine recovered (`status=ok total_ms=279`).
- Caveat found: `tool_runner.ada_memory_search` does not propagate the
  top-level `reranked`/`refined_age_s` flags from `memory_ops` — the
  tool output shows refined hits only via per-hit `rerank_score` and
  the `banks_ms=0` timing signature. Cosmetic; file a follow-up if the
  flag should reach the model.
