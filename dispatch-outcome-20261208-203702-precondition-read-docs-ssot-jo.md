# Dispatch outcome — litellm-cache-readout-24h

## What changed

- `docs/ssot/jobs/infrastructure/2026-12-07-litellm-cache-prod-enable.yml`
  - added `readout_24_48h` with the SpendLogs measurement, latency/load
    estimate, TTL anomaly, corruption check, and the stage-2 decision.
  - updated `status` and `followups` to reflect the completed readout.
- `docs/ssot/infrastructure/ssot.llm-gateway.yml`
  - updated `response_cache.status`.
  - added `response_cache.stage2_decision_2026_12_08`.
- Created follow-up card `litellm-cache-stage2-chat-local` (SYS-2111,
  backlog) for the gated chat-local deploy.
- Posted progress + final comms on `litellm-cache-readout-24h`.

## What was found

Window: enable completed 2026-12-07 ~14:51 +07; readout at ~30h
post-enable (inside the 24-48h band). Source: `LiteLLM_SpendLogs` on
idc02 via `podman exec litellm-db psql -U litellm -d litellm`; alias
correlated via request metadata/tags + `api_key` ->
`LiteLLM_VerificationToken.key_alias` because `SpendLogs.model` is the
deployment model, not the alias.

- classify: 248 calls / 162 hits / 12 keys = 65.3% hit.
- summary: 264 calls / 153 hits / 27 keys = 57.9% hit.
- combined: 512 calls / 315 hits = 61.5%.
- never-cache aliases stayed at zero hits: chat-local 834/0, bench
  245/0, cache-pilot 1/0 — `_ResponseCacheGate` held.
- Card-window subset since 2026-12-08 14:00 +07: classify 60/34
  (56.7%), summary 78/22 (28.2%); since-enable is the decision window.
- Hit rows route in ~0-3ms vs miss p50 ~2-3s and miss avg ~9-12s;
  estimated router-side latency avoided ~315 hits x ~10.6s ≈ 56min over
  ~30h. Upstream calls avoided = 315; spend avoided ~$0 (local/$0 legs).
- Duplicate batch keys are near-100% hits; pure-miss keys are unique
  prompts.
- TTL anomaly: hit keys show `misses_after_first=0` and hits after
  >300s gaps (up to ~6h) — effective retention exceeded documented
  `ttl=300`. LiteLLM 1.112.2 `InMemoryCache.get_cache` does evict expired
  keys, so treat `ttl=300` as configured intent, not a proven bound.
- No stale/wrong-answer reports found in card comms, focus-inbox, or
  digest/classify-output greps since enable.

## Decision recorded

- EXPAND stage-2 to `chat-local` ONLY — highest-volume $0 batch lane
  (~834 calls/30h, ~211 would-hit repeats ≈ 25% at 300s exact-match),
  cache_ok safety class, idempotent-ish adopters.
- HOLD `bench` — ~83% apparent duplicate rate is over only ~8 keys and
  reflects repeated benchmark/probe prompts; caching would contaminate
  latency/quality measurement.
- NO `ttl` change — observed hits persist beyond 300s, so ttl is not the
  binding constraint; verify LiteLLM `InMemoryCache` ttl wiring first.
- Not a hold: stage-1 is healthy and earning.

## How to verify

- `python3 -c 'import yaml; yaml.safe_load(open("docs/ssot/jobs/infrastructure/2026-12-07-litellm-cache-prod-enable.yml")); yaml.safe_load(open("docs/ssot/infrastructure/ssot.llm-gateway.yml"))'`
- `curl -sS 'https://idc03.taila0626a.ts.net:10000/card/litellm-cache-readout-24h?fields=comms'`
- `curl -sS 'https://idc03.taila0626a.ts.net:10000/card/litellm-cache-stage2-chat-local?fields=id,title,column,spec'`
- Job SSOT section: `readout_24_48h`; gateway SSOT section:
  `response_cache.stage2_decision_2026_12_08`.

## Notes

- No deploy and no push performed; SSOT records the decision only.
- `.dispatch-scratch/` SQL was used for queries but intentionally not
  committed; the job SSOT describes the reproducible SpendLogs path.

lessons:
- LiteLLM_SpendLogs.model is the deployment model, not the alias — correlate per-alias cache audits via request metadata/tags and api_key -> LiteLLM_VerificationToken.key_alias.
- LiteLLM 1.112.2 InMemoryCache ttl=300 did not bound observed retention in prod (hits after >300s gaps, up to ~6h) — verify the ttl kwarg path before tuning the number.
- chat-local is the volume lane for cache value; classify+summary readout alone understates the win — weigh would-hit repeats on the high-volume $0 batch alias.
- bench duplicate rate can be a benchmark-probe artifact (~8 keys, ~83%) — do not cache benchmark lanes without a benchmark-aware or per-request opt-in design.
- board-api POST /card accepts {id,title,column,priority,tags,spec} and returns the card ref — use it to card follow-ups durably from dispatch sessions.
