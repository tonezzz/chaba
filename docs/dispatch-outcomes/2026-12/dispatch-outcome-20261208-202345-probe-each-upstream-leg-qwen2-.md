# Dispatch outcome — litellm-gateway-flap-20261207 (2026-12-08)

Card: `litellm-gateway-flap-20261207` — probe each upstream leg, check idc02
litellm logs for fallback-chain behavior, caller timeout/batch guidance for
mining-sized prompts.

## What was done

- Probed every upstream leg **directly** (tailnet api_base ports from
  `stacks/idc02/litellm/config.yaml`) and **through the gateway**
  (`100.102.134.91:4000`, BENCH + CHABA virtual keys).
- Pulled per-leg ground truth from `LiteLLM_SpendLogs` on idc02
  (litellm-db postgres) — 24h stats + the 2026-12-07 flap window hourly.
- Checked litellm journal/systemd on idc02 (OOM-flap evidence; journal
  retention only reaches 2026-12-07 16:51 +07 — flap window is SpendLogs-only).
- Ran a real mining-sized smoke (~5.6k chars, 400 tok) on `summary`.
- Wrote full findings to
  `docs/ssot/jobs/infrastructure/2026-12-08-litellm-leg-probe-flap.yml`.

## Leg health right now (2026-12-08 ~20:45 +07)

| leg | state | evidence |
|---|---|---|
| qwen2.5:7b @ ollama-tonydell (:11451) | HEALTHY (dell awake; dies on sleep by design) | direct chat 9.5s; chat-local 200/8.5s; 414 ok/24h avg 15.3s |
| qwen3:8b @ ollama-kkmac (:11447) | HEALTHY — best leg | direct 1.4s; summary/classify/bench/agent-local all green |
| colab-gemma3 (:11448) | DEAD (conn refused; ephemeral) | 146/146 fail/24h; standalone probe -> 500 ~2.5s |
| llama3.2:3b @ ollama-omen (:11452) | DEGRADED | trivial chat 77s via gw; omen has qwen3:14b resident + 83C; 24h avg 30s max 315s |
| cf-qwen38-27b / cf-gpt-oss-120b | INTERMITTENT | free neurons rate-limit; ~30-80% fail (16-21s fails), 0.5-3s when up |
| or-free-* (OR_API_KEY) | DOWN | `:free` daily cap `free-models-per-day-high-balance`, resets 07:00 +07; gemma31b 252/252 fail |
| or-* paid (OR_BENCH_API_KEY) | DOWN | key exhausted $30/$30 (limit_remaining=0 verified via OR API) |
| gemini-3.5-flash-lite paid | MOSTLY OK, burst timeouts | flap window: 9783 ok avg 2.3s vs 2622 fail avg 49.7s |
| idc03-ollama :11450 embed gate | DENIED | load_per_core 9.52 vs 1.5 — chronically gated |

## Fallback-chain behavior (verified live + SpendLogs)

- or-free-* -> `summary` escape works: probes returned 200 served by
  qwen3:8b@kk-mac after ~150-300ms OR failures.
- Every failed upstream attempt logs a SpendLogs row under the original
  model_group — per-leg health is auditable post-hoc.
- Standalone deployments without `fallbacks` entries hard-fail
  (colab-gemma3 -> 500; or-gemini-3.1-pro-preview -> caller error).
- num_retries=1 / allowed_fails=2 / cooldown 60s; stacked 50s upstream
  timeouts can eat a caller's whole 300s before reaching local legs.
- Response cache serves repeat classify/summary prompts in ~0-300ms —
  identical-probe results can be cache hits, not upstream truth.
- litellm OOM-flap confirmed: NRestarts=9, OOM kills 2026-12-07
  19:07/19:18/19:29 +07, stable ~5h since 2026-12-08 15:53.

## Mining-prompt guidance (deliverable)

- Lane: `summary`/`classify`, NEVER `chat-local` for >~2k chars —
  chat-local legs are all timeout:120-capped and qwen7b@dell is ~20tok/s;
  30k-char prompts cannot finish -> guaranteed caller timeout.
- Batch: --chars <=3000, --batch 2, prompt <=~8k chars (~1.7k tok);
  caller timeout >=300s; max_tokens >=128-256 on qwen3 reasoning legs.
- Verified: 5.6k-char mining prompt on `summary` -> 200 in 13s
  (qwen3:8b@kk-mac, 11.4s upstream).

## Notable follow-ups (in job SSOT, not changed)

- ollama-llama3.2 deployment lacks `timeout:` -> observed 315s tail calls.
- bench/chaba key allowlists 403 several deployment names + cf-qwen38-27b
  (key_model_access_denied) — possibly intentional, worth documenting.
- OPENROUTER_BENCH_API_KEY exhausted — all paid or-* legs dead until
  rotate-or-key.sh; spend-policy state, not a bug.
- Effective $0 chain today: kk-mac qwen3 -> gemini-*-free -> flaky cf ->
  dell qwen7b -> slow omen llama3.2.

lessons:
  - LiteLLM_SpendLogs on idc02 litellm-db is the per-leg audit trail: model_group=requested alias, model=actual upstream per attempt; fallback attempts log as separate rows — query it before trusting journal (idc02 journal retention only ~28h).
  - Probing the gateway with a repeated trivial prompt returns response-cache hits (~0ms) on classify/summary — vary prompt text or check cache_hit before concluding a leg is fast.
  - Virtual-key allowlists differ: LITELLM_KEY_BENCH (this host's litellm-keys.env) is NOT the uncapped raw key — it 403s ollama-*/chat-local/cf-qwen38-27b/or-free-gemma31b/or-free-nemotron-nano; LITELLM_KEY_CHABA covers job classes + ollama-* but not cf-*.
  - qwen3:8b legs are reasoning models — max_tokens<=16 returns empty content with finish_reason=length; use >=128 for real probes.
  - or-free-* legs silently degrade to `summary` (200 OK served by qwen3:8b) when OR :free daily cap hits — a 200 does NOT mean the requested leg served; check the response `model` field or SpendLogs.
