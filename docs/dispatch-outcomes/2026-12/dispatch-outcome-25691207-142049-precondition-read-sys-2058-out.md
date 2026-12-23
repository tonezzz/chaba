# Dispatch outcome — litellm-cache-prod-enable

Session: devin-dispatch 25691207-142049-precondition-read-sys-2058-out
Card: `litellm-cache-prod-enable` (docs/ssot/kanban/cards/litellm-cache-prod-enable.yml)
Date: 2026-12-07

## What changed

Stage-1 of the SYS-2058 staged rollout is live on the idc02 LiteLLM
gateway: `_CACHEABLE_MODELS` in `stacks/idc02/litellm/custom_callbacks.py`
is now `frozenset({"cache-pilot", "classify", "summary"})`. The classify
and summary aliases cache responses; every never-cache class
(chat, tool-call, agent-local, eval-judge, voice-aux, bench,
chat-local) stays gated off by `_ResponseCacheGate`.

Repo changes (commits `a59094d33b2` + `73e888c6e09`):

- `stacks/idc02/litellm/custom_callbacks.py` — staged set + docstrings.
- `stacks/idc02/litellm/config.yaml` — stale cache comments corrected
  (file content otherwise untouched; see drift note below).
- `docs/ssot/infrastructure/ssot.llm-gateway.yml` — `response_cache`
  section updated to reflect stage-1 enabled state.
- `ansible/playbooks/verify-litellm-gateway.yml` — retargeted
  idc03→idc02 (was stale since the 2026-12-06 backend migration), added
  asserts for the staged `_CACHEABLE_MODELS` set + cache plumbing, and
  fixed a YAML bug where a `that:` entry containing `': '` parsed as a
  mapping ("Conditional expressions must be strings").

Deploy: `litellm-idc02-migration.yml --limit idc02
-e litellm_migration_drift_ack=true` converged `custom_callbacks.py`
only — `config.yaml` was deliberately skipped because live carries
legitimate drift owned by in-flight card `llm-admission-shim-prod-wiring`
(api_base → shim `:11451`, 3 hunks). Restart via `unit-lifecycle.yml`
(`unit_name=litellm.service`, `unit_state=restarted`,
`card_id=litellm-cache-prod-enable`). Gateway healthy ~30s later.

## Result / verification

- classify replay ×2 → identical response id `chatcmpl-e1a22254…`,
  2nd call 3.4s via cache path (upstream misses on the
  ollama-qwen7b/tony-dell leg measured 8–26s). SpendLogs shows the
  `cache_hit='true'` row.
- tool-call replay ×2 → **distinct** response ids — gate holds, no
  caching on the never-cache class.
- `verify-litellm-gateway.yml --limit idc02 -e litellm_drift_ack=true`
  → **PASS** ("13 keys matched the SSOT budget contract"). The drift
  ack is required only for the shim-owned api_base drift; it is
  reported, not hidden.

## 24–48h measurement plan (open follow-up)

Query `LiteLLM_SpendLogs` on idc02 (`podman exec litellm-db psql`) for
`cache_hit`/`cache_key` rows resolving to classify/summary
model_groups — correlate via request metadata since `SpendLogs.model`
records the deployment model, not the alias. Measure hit rate per
alias + router-side latency saved (~8–26s/hit on local legs). Spend
avoided ≈ $0 (local legs are free) — the win is latency + upstream
headroom. At 24–48h decide: expand to chat-local/bench, or tune
`ttl` (currently 300s). This needs a card/timer — a dispatch session
cannot wait it out.

## Failure mode / rollback

Stale or wrong cached classify/summary output → remove the two names
from `_CACHEABLE_MODELS`, redeploy via `litellm-idc02-migration.yml` +
`unit-lifecycle.yml` restart. Config-only, ~1 min. `_CACHEABLE_MODELS={}`
is the kill-switch for all caching.

## How to verify

```
scripts/ansible-run.sh playbooks/verify-litellm-gateway.yml \
  --limit idc02 -e litellm_drift_ack=true   # expect PASS
```

Job SSOT trail:
`docs/ssot/jobs/infrastructure/2026-12-07-litellm-cache-prod-enable.yml`.

lessons:
- Ansible assert `that:` entries containing `': '` inside an unquoted
  plain scalar parse as YAML mappings, not strings — "Conditional
  expressions must be strings". Wrap such regexes in a `>-` block scalar.
- Deploy file-converge and service restart as separate gated steps:
  litellm-idc02-migration.yml skips restarts by design;
  unit-lifecycle.yml owns the bounce (pass card_id for audit).
- Live config drift can be legitimate in-flight work from a sibling
  card — check the owning card's column before "fixing" drift;
  `litellm_drift_ack=true` is the designed inspect-while-reconciling
  escape, not a bypass.
- LiteLLM_SpendLogs.model holds the deployment model, not the alias —
  per-alias cache audits need request-metadata correlation.
