# Dispatch outcome — litellm-response-cache-pilot (2026-12-07)

Card: `litellm-response-cache-pilot` — pilot LiteLLM response caching on
the idc02 gateway, scoped to one cache-safe alias with per-model gating.

## What changed

- `stacks/idc02/litellm/config.yaml` — new `cache-pilot` model alias
  (`ollama_chat/llama3.2:3b` @ tony-omen `100.75.102.88:11434`, timeout
  120, no fallbacks — clean hit-rate attribution on a $0 upstream); +
  `litellm_settings.cache: true` +
  `cache_params{type: local, ttl: 300, supported_call_types: [acompletion]}`;
  + `custom_callbacks.cache_gate_handler_instance` in callbacks.
- `stacks/idc02/litellm/custom_callbacks.py` — new
  `_ResponseCacheGate(CustomLogger)` + `cache_gate_handler_instance`.
  Every model except `cache-pilot` gets `data["caching"]=False` (blocks
  cache reads) AND `data["cache"]={"no-cache":True,"no-store":True}`
  (blocks writes — `should_store_result_in_cache` only honors
  `cache.no-store`, not `caching:false`).
- `docs/ssot/infrastructure/ssot.llm-gateway.yml` — `cache-pilot`
  job_class entry; new `response_cache:` section (mechanism,
  ttl_reasoning, safety_classes, verification,
  prod_enable_recommendation, pilot_metrics); refreshed stale
  `live_audit` (backend moved idc03→idc02 2026-12-06, config
  byte-identical md5 b5069d6a…).
- `docs/ssot/jobs/infrastructure/2026-12-07-litellm-response-cache-pilot.yml`
  — full job SSOT (findings, deploy, verify, rollback, followups).

## Version/backend finding

Deployed image `ghcr.io/berriai/litellm:main-stable` = litellm
**1.112.2**. Backends: local InMemoryCache (chosen — no redis/qdrant in
stack, zero new infra, bounded ~200 items), redis, qdrant-semantic,
s3, gcs. Semantic cache SKIP — embed-backed variant could reuse
cf-embed-m3/bge-m3 but is a build, not a flag.

## Verification (live, 2026-12-07 12:04–12:07 +07)

| request | result |
|---|---|
| cache-pilot P1 (miss) | 200, 14.3s upstream, stored |
| cache-pilot P2 (identical) | **cache_hit='true'**, router 0.001s, e2e 0.42s, byte-identical response id |
| cache-pilot P3 (different prompt) | miss — new id, 57s upstream |
| ollama-llama3.2 C1+C2 (non-pilot, same upstream, identical) | both misses — fresh ids, `cache_hit` NULL |

Evidence: `LiteLLM_SpendLogs.cache_hit`/`cache_key` columns;
`/health/liveliness` 200; journal "Setting Cache on Proxy".
Deploy path: `litellm-idc02-migration.yml --limit idc02` (`--check
--diff` clean → apply) + authorized `systemctl --user restart`.

## Pilot metrics / recommendation

- Hit rate in synthetic window: 1/3 eligible = 33% (floor — real
  classify/summary lanes re-issue identical prompts and should beat it;
  real-workload observation window still open).
- Latency saved ~14s/hit; spend avoided $0 (free upstream — dollars
  only matter once paid aliases join `_CACHEABLE_MODELS`).
- Prod-enable order (in SSOT): classify+summary first → bench/chat-local
  via `_CACHEABLE_MODELS`; NEVER chat/tool-call/agent-local/eval-judge/
  voice-aux without per-request opt-in.
- Rollback: remove `cache`/`cache_params` + callbacks entry, or empty
  `_CACHEABLE_MODELS` — one config edit + restart.

## Watch items / follow-ups

- litellm.service OOM-flap is PRE-EXISTING (killed again 12:01 mid-test,
  peaks ~4.3G vs MemoryMax=5G) — wipes the in-memory cache each restart;
  card-worthy separately.
- `deploy-litellm-gateway.yml` / `verify-litellm-gateway.yml` are
  idc03-stale post-migration — cannot gate idc02 changes; retarget or
  retire.
- litellm-db postgres container showed "(starting)" ~19h.

lessons:
  - Once litellm.cache exists the router injects caching=True into EVERY call — per-model safety needs a pre-call hook setting BOTH data["caching"]=False AND data["cache"]={"no-cache","no-store"}; caching:false alone still stores results.
  - router_rust writes "caching" before **kwargs, so request-level caching:false in data wins over the injection.
  - LiteLLM_SpendLogs.model records the deployment model (ollama_chat/x), not the alias — audit cache_hit per upstream model.
  - Cache-hit proof = identical response id+created replayed; fresh upstream calls mint new ids even at temperature=0.
  - OOM-killed restarts wipe InMemoryCache mid-verification — re-check NRestarts/ActiveEnterTimestamp and re-run the hit test after any restart.
