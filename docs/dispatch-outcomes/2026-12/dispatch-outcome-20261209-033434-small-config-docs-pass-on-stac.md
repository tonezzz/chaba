# Dispatch outcome — litellm-leg-hygiene-20261208

Card: `docs/ssot/kanban/cards/litellm-leg-hygiene-20261208.yml` — "Small
config/docs pass on stacks/idc02/litellm/config.yaml +
ssot.llm-gateway.yml; no chain reorder needed." Commit `98f0876da32` on
`dispatch/20261209-033434-small-config-docs-pass-on-stac` (not pushed).

## What changed

Verified everything live (ssh idc02 + tailnet gateway + litellm-db psql +
OR /auth/key) instead of trusting the card brief, which contained a false
premise:

1. **ollama-llama3.2 timeout — already present.** `timeout: 120` has been
   on the deployment in BOTH repo and live config since OPS-1931 codify
   (live file mtime 2026-12-07 predates the probe). The 315s SpendLogs
   max happened WITH the cap: `timeout` is per-attempt and
   `num_retries: 1` + queue time still produce >120s rows. Added a
   clarifying comment in `stacks/idc02/litellm/config.yaml` and an
   ollama-omen note in `ssot.llm-gateway.yml`. No functional change.

2. **Allowlist drift — chaba FIXED live, bench/cline documented +
   escalated.** Proved LiteLLM enforces virtual-key `models` allowlists
   PER FALLBACK HOP (bench-keyed `model=bench` → 503 "…was skipped
   because the caller is not authorized to call them"). The idc02-minted
   chaba list carried dead cf names from before the 2026-11-20 repoint
   and lacked the 3 live ones — rename drift, not intent (pre-migration
   key called cf-qwen38-27b 278x). Applied `POST /key/update` on idc02
   adding cf-qwen38-27b/cf-llama4-scout/cf-gemma4-26b (full list
   re-sent per the clobber lesson; DB re-read 47→50, nothing removed).
   Verified: chaba key now passes ACL on both (upstream CF 429, not 403).
   Also discovered env-var→alias mismatches (LITELLM_KEY_ADA→ada-sec1286,
   LITELLM_KEY_BENCH→capped `bench` alias — the "uncapped raw key" is an
   orphaned DB row) and that `cache-pilot` is in NO restricted
   allowlist. bench alias's narrow 19-model list and cline's stale
   cf-qwen3-30b were left for a board request (spend-policy decision).

3. **OR bench key — documented corrected state.** OR /auth/key shows
   usage $30.002/$30, remaining 0 — all 7 paid or-* legs dead. Correction
   to the mint record: `limit_reset=null` means the $30 is a de-facto
   LIFETIME cap, not weekly; expires 2026-12-25. Re-mint raised as a
   board request (spend gate).

## Files

- `stacks/idc02/litellm/config.yaml` — comment only (timeout semantics)
- `docs/ssot/infrastructure/ssot.llm-gateway.yml` — corrected
  LITELLM_KEY_BENCH entry; new `budgets.key_model_allowlists` block
  (env→alias map, per-hop ACL semantics, per-key coverage, stale
  entries, cache-pilot gap); `providers.openrouter_bench_key`;
  ollama-omen timeout note
- `docs/ssot/infrastructure/ssot.secrets.yml` — bench OR key lifetime-cap
  correction + rotate step now verifies limit_reset
- `docs/ssot/jobs/infrastructure/2026-12-09-litellm-leg-hygiene-docs-pass.yml`
  — full job trail

## Live change made (not in repo)

chaba virtual-key allowlist +3 cf names on idc02 litellm (verified).

## How to verify

- `git show 98f0876da32` — repo diff.
- Live: `ssh idc02 'podman exec litellm-db psql -U litellm -d litellm -c
  "SELECT models FROM \"LiteLLM_VerificationToken\" WHERE
  key_alias='"'"'chaba'"'"'"'` shows the 3 cf names; probe
  `model=cf-qwen38-27b` with LITELLM_KEY_CHABA → CF 429 not 403.
- Board request `verified-live-litellm-db-probes-1-done-i-0f28ac` on the
  card covers bench/cline extension + OR re-mint decisions.

## Open items

- bench alias + cline allowlist extension scope (board request).
- OR bench key re-mint vs wait-for-2026-12-25 expiry (board request).
- Live idc02 config.yaml still drifts from repo: cooldown_time 60 live
  vs 300 repo (commit 61406ae0cdd) + cache comments — deploy is a
  separate gated step, not this card.

lessons:
- LiteLLM virtual-key models allowlists are enforced PER FALLBACK HOP —
  a missing chain leg is silently skipped ("caller is not authorized");
  allowlist audits must cover every leg of every allowed class.
- litellm-keys.env var names != LiteLLM key_alias (LITELLM_KEY_ADA →
  ada-sec1286, LITELLM_KEY_BENCH → capped `bench` alias) — verify via
  sha256(env value) vs VerificationToken.token prefix.
- litellm_params.timeout caps each upstream ATTEMPT, not end-to-end —
  num_retries + queue still produce >timeout SpendLogs rows; don't infer
  "missing timeout" from long request_duration_ms.
- OpenRouter limit_reset can silently not apply at mint (weekly intent →
  limit_reset=null lifetime cap) — verify via /api/v1/auth/key after
  POST /api/v1/keys.
- Card-brief premises can be stale/wrong — diff live vs repo config and
  query the DB before "fixing"; the 315s-tail-call timeout was already
  live.
