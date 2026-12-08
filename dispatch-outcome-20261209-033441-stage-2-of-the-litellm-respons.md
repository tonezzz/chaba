# Dispatch outcome — litellm-cache-stage2-chat-local

## Result: DONE + VERIFIED

Stage-2 of the LiteLLM response-cache rollout is live on idc02.
`_CACHEABLE_MODELS` in `stacks/idc02/litellm/custom_callbacks.py` is now
exactly `{cache-pilot, classify, summary, chat-local}` — `bench` stays
OUT per the 2026-12-08 readout decision (benchmark-probe duplicates would
contaminate latency/quality measurement); chat/tool-call/agent-local/
eval-judge/voice-aux remain never-cacheable.

## What changed (3 commits on dispatch branch, not pushed)

- `13e45cf8d2d` — `custom_callbacks.py` (_CACHEABLE_MODELS + docstring),
  `verify-litellm-gateway.yml` asserts/header, `ssot.llm-gateway.yml`
  `response_cache.status`/`stage2_decision` updated to stage-2 live.
- `02eba08d0b4` — verify playbook fix: Jinja `in` on strings is a bare
  substring test (quotes are syntax, not content), so the old
  `'"chat" not in line'` check false-positived on `"chat-local"`.
  Replaced per-member substring asserts with `regex_findall` member
  extraction + sorted-list equality against the exact staged set.
- `2b870c54616` — job SSOT
  `docs/ssot/jobs/infrastructure/2026-12-09-litellm-cache-stage2-chat-local.yml`
  (deploy path, evidence, ride-along, watch items, rollback, lessons).

## Deploy + verify evidence

- Preflight `litellm-idc02-migration.yml --check --diff --limit idc02`:
  only config.yaml + custom_callbacks.py would change; quadlets/units in
  sync; health 200.
- Converge applied with `-e litellm_migration_drift_ack=true`; then
  `unit-lifecycle.yml` restarted `litellm.service` (gated, card_id set);
  post-apply ActiveState=active verified by the playbook.
- **Ride-along (documented):** the converge also shipped repo-ahead
  `config.yaml` drift with zero live-only content — `cooldown_time`
  60→300 + comments from card `ada-scenario-suite-classify-empty-transc-f44475`
  (done; its job SSOT says the litellm config change awaits "the idc02
  deploy path whenever ops picks it up" — this was that path) plus two
  stale comment hunks. Revert path noted in job SSOT if ever needed.
- `verify-litellm-gateway.yml --limit idc02 -e litellm_drift_ack=true`:
  **PASS** — "LiteLLM gateway invariants satisfied on idc02; 13 keys
  matched the SSOT budget contract"; config+callbacks in sync, staged
  set assert green, cache plumbing present.
- Live probe (from idc02, LITELLM_KEY_CHABA, identical chat-local prompt
  x2): call1 8.95s miss, call2 0.137s with **identical response id**
  `chatcmpl-6ac440a8-…` — cache hit. SpendLogs: miss 8775ms then
  `cache_hit='true'` at `request_duration_ms=4`.
- Post-restart SpendLogs audit (`startTime > 2026-12-08 20:44 UTC`):
  chat-local 1 miss + 1 hit; bench `cache_hit=False`; cf-* legs
  `cache_hit=False`; **zero hits on never-cache aliases** — gate held.
- No stale/wrong-answer reports observed (probe returned coherent output;
  organic soak watch noted in job SSOT).

## Not done (per spec)

- ttl untouched at 300s — InMemoryCache ttl wiring still unverified
  (readout saw hits after >300s gaps). Watch item carded in job SSOT.
- bench stays out; revisit only with benchmark-aware/per-request opt-in.

## How to verify

```
scripts/ansible-run.sh playbooks/verify-litellm-gateway.yml --limit idc02 -e litellm_drift_ack=true
# on idc02:
runuser -u tony -- podman exec litellm-db psql -U litellm -d litellm -c \
  "SELECT model_group, cache_hit, count(*) FROM \"LiteLLM_SpendLogs\" \
   WHERE \"startTime\" > now() - interval '24 hours' GROUP BY 1,2 ORDER BY 1,2"
# (note: startTime is UTC — use UTC literals, not now()-relative local time)
```

Rollback: remove `"chat-local"` from `_CACHEABLE_MODELS`, converge
`litellm-idc02-migration.yml --limit idc02 -e litellm_migration_drift_ack=true`,
restart `litellm.service` via `unit-lifecycle.yml`.

lessons:
- Jinja2 `in` on strings is a bare substring test — `'"chat"' in s` ignores the quote chars and matches `chat-local`; assert set membership via regex_findall + sorted-list equality, never substring-match quoted aliases.
- LiteLLM_SpendLogs."startTime" is UTC while idc02 psql now() is +07 — UTC literals required in window queries.
- ansible ad-hoc on idc02 runs as root (ansible.cfg become=True); user quadlet podman needs `runuser -u tony --` (+XDG_RUNTIME_DIR=/run/user/1000).
- ansible `-a` args are Jinja-templated — `{{.Names}}` go-template braces in podman --format break ad-hoc; avoid them.
- litellm-idc02-migration.yml converge ships ALL repo-ahead config.yaml drift, not just your file — audit `git log`/owning cards for pending undeployed changes before drift_ack converge.
