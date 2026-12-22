# Dispatch outcome — ops-mddb-cms-vector-search-latency-recall-20261222

## Summary

Investigated :11027 vector-search latency and verified oversample=10 recall.
**The ~2.9s is almost entirely the server-side query embed, not mddb-cms
search.** With `queryVector` (skipping embed) the same searches run
50–370ms; the text-query path pays a synchronous embed through
embed-pool-shim :11436 whose pool is currently degraded to a single live
upstream (tony-omen, ~2.3–4.5s/embed). oversample=10 is confirmed live on
all 21 non-skip collections and buys ~+9.7pt recall@5 over the default —
the fleet mitigation still holds.

NOTE: the card `note:` (and therefore the dispatch prompt's done
conditions) is **truncated at capture** — it ends mid-sentence at
"...mddb-cms rescore/disk I/O ac". I worked from the title + visible item
1 + the two-part title ("latency" + "verify oversample=10 recall").

## Latency breakdown (measured live, 2026-12-22 ~07:00-07:20 +07)

Pipeline for `POST /v1/vector-search {query}` (source-verified on
mddb-fork origin/main @ f080ccb1+, deployed image 2.19.14-vectorskip):

1. `SearchLimiter.Acquire` — `MDDB_SEARCH_MAX_CONCURRENT=4`, 2s queue cap
   → 503 SEARCH_BUSY. **Embed happens inside the slot** (handler wraps
   embed+search), so a 3.5s embed occupies 1/4 of search capacity.
2. Query embed — `CachingProvider` (model+text key, 1024 entries, 1h TTL)
   → ollama provider → `MDDB_EMBEDDING_API_URL=http://100.102.134.91:11436`
   (embed-pool-shim) → upstream race. Cache hit ≈ 2ms; miss = full embed.
3. Quantized int8 scan for `topK × oversample` candidates
   (oversample=10, topK=10 → 100 candidates; floor 20, cap topK×10).
4. `rescoreFromDisk` — one batched BoltDB `vectors`-bucket read of the
   candidates' float32 vectors → exact rescore + resort (diskOnly mode).
5. Chunk dedup + doc fetch from bolt.

Measured numbers:

| probe | result |
|---|---|
| embed shim :11436 direct (n=8) | min 2299ms, p50 3508ms, max 4162ms |
| tony-omen :11434 direct | 1377–1888ms (the embed floor today) |
| idc02 :11434 | connection refused — ollama inactive |
| con01 :11434 | 2859–19645ms |
| :11027 vector-search `queryVector` chaba-docs (181 chunks) | 20–260ms |
| :11027 vector-search `queryVector` ada-cms-pages (5980) | 50–90ms |
| :11027 vector-search `queryVector` infrastructure-ssot (76202) | p50 ~300ms, max 374ms |
| oversample A/B infra-ssot (per-request) | ov=3 ~281ms vs ov=10 ~238ms — **no measurable latency cost** |
| :11027 vector-search text query | 2.1–5.7s ≈ embed + ~0.05–0.3s search |
| repeat identical query (embed cache hit) | stats.durationMs ~2ms, wall ~60ms |

**Verdict:** server-side mddb-cms search (quantized scan + diskOnly
rescore + doc fetch) is 50–370ms even on the largest collection.
oversample=10→100 candidates costs nothing measurable (one batched bolt
read). The breaker risk is entirely the embed leg: p50 ~3.5s today vs
`ADA_CMS_PLANE_TIMEOUT_S=2.5s`. Every Ada CMS vector-search sends text
`query` (no queryVector path in mddb_client.py), so every call pays a
cold embed — the mddb embed cache only helps exact repeats.

## oversample=10 recall — verified

- **Config:** all 21 non-skip collections carry `retrieval.oversample=10`
  + `quantization=int8` + `diskOnlyVectors=true` (checked every
  `/v1/collection-config`); job-runs stays float32 (ALWAYS_SKIP honored).
- **Live behavior:** topK=10 → `plan.candidates=100`; per-request
  `oversample` field overrides correctly (0→profile, 3→30, 5→50, 10→100).
- **Recall A/B** (golden_eval.py --skip-doccos, n=69 golden set, same day):
  - oversample=10 (live profile): **r@5=0.6135, r@10=0.6208, mrr=0.6111**
  - oversample=3 (per-request):    r@5=0.5169, r@10=0.5242, mrr=0.5512
  - Δ ≈ **+9.7pt r@5/r@10, +6pt mrr** — mitigation is real and holding.
    Residual vs float32 pre-pilot baseline (0.6473) ≈ 3pt — the known
    irreducible int8 candidate-gen loss at the oversample=10 cap.
    Largest swings: infrastructure-ssot r@5 0.143→0.429, ada-cms-pages
    0.60→0.87 going ov3→ov10.
- Artifacts (gitignored `data/`): `data/mddb-recall/oversample10-verify-20261222.json`,
  `data/mddb-recall/oversample3-verify-20261222.json`.

## Root cause of the latency/breaker risk — embed pool degraded

embed-pool-shim `/health`: only **tony-omen** (`100.75.102.88:11434`)
wins — 58.9k wins, last_ms ~2.3–3.5s (SSOT claims ~0.3s warm). All
deferred legs dead-marked: **idc02 ollama inactive** (drift vs
ssot.embed-pool.yml `enabled:true`), con01 flapping ~3–20s, tony-dell
`:11446` ssh-tunnel dead (2066 consec fails), kk-mac offline, idc03
nest-bridge `:11440` dead (no workers, by design).
`embed-upstream-watch` reports 0 findings — it only watches PRIMARY
upstreams by design, so the whole overflow tier can be dead silently.

Filed follow-up: **`ops-embed-pool-degraded-to-single-upstre-ba85be`
(MEM-2965, queued)** — restore idc02 ollama / dell tunnel, or raise
`ADA_CMS_PLANE_TIMEOUT_S` to ~6s interim, or extend the watch to overflow
legs.

## Changes (dispatch branch)

- `scripts/mddb/spike-cms-bge/golden_eval.py` — `GOLDEN_OVERSAMPLE` env
  override sends per-request `oversample` on the prod arm (enables the
  same-set A/B recall runs above; the second run rides mddb's server-side
  embed cache so it costs ~20s not ~5min).
- `docs/ssot/jobs/mddb/2026-12-22-11027-vector-search-latency-oversample.yml`
  — full job trail with pipeline source references and numbers.

## How to verify

```
curl -s http://100.102.134.91:11027/health                     # healthy
curl -s http://100.102.134.91:11436/health | jq .stats         # pool state
python3 scripts/mddb/spike-cms-bge/golden_eval.py --skip-doccos \
  --out /tmp/recall.json                                        # ~4min, n=69
GOLDEN_OVERSAMPLE=3 python3 scripts/mddb/spike-cms-bge/golden_eval.py \
  --skip-doccos --out /tmp/recall-ov3.json                      # ~30s (cache)
```

spec_coverage:
  - item: "Profile :11027 vector-search latency breakdown (embed-pool-shim :11436 vs mddb-cms rescore/disk I/O ac[ross query phases — TRUNCATED in card note])"
    status: done
    note: "full breakdown measured: embed 2.1-5.7s dominates; quantized scan+diskOnly rescore+doc fetch = 50-370ms via queryVector probes; oversample cost ~0; embed cache hit ~2ms. Job trail: docs/ssot/jobs/mddb/2026-12-22-11027-vector-search-latency-oversample.yml"
  - item: "verify oversample=10 recall (from card title; note truncated so further items may exist)"
    status: done
    note: "config verified on all 21 collections; candidates=100 confirmed live; golden-set A/B ov10 r@5=0.6135 vs ov3 r@5=0.5169 — mitigation holds, ~3pt residual vs float32 baseline"
  - item: "(possible unseen done-conditions — card note truncated at capture)"
    status: not-done
    note: "note field ends mid-sentence; if the card had items 2+, they were lost at capture — title's two asks both covered; follow-up card MEM-2965 carries the embed-pool fix"

lessons:
  - "/v1/vector-search accepts queryVector — passing a precomputed embedding isolates mddb server-side search from the embed leg; the cheapest way to split 'slow embed' from 'slow search' on any mddb plane."
  - "mddb embeds text queries synchronously inside the handler AND inside the SearchLimiter slot (MDDB_SEARCH_MAX_CONCURRENT=4, 2s queue cap) — a slow embed both inflates latency and burns search concurrency; searchStats.durationMs includes embed time."
  - "mddb CachingProvider keys embeddings by (model, text) with 1h TTL — identical repeat queries cost ~2ms server-side; golden-set A/B runs at different oversample are nearly free after the first pass."
  - "embed-pool-shim dead-marks flapping upstreams but embed-upstream-watch only checks PRIMARY legs — an all-overflow-dead pool is invisible to monitoring; check /health stats.consec per upstream, not just the watch's '0 findings'."
  - "oversample is a per-request field too (0=profile) — recall A/B needs no config PUT; ValidateOversample caps at 10."
