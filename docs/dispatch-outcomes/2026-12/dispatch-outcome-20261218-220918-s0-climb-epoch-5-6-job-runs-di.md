# Dispatch outcome — ops-lane-gate-provider-auth-evidence

Card: `ops-lane-gate-provider-auth-evidence` — S0 climb epoch-5: 6 job
runs died ~18s on provider.auth 403 (LiteLLM per-key model allowlist —
`LITELLM_KEY_BENCH` lacks `gemini-3.5-flash-lite` access) and recorded
`wall_s~18>0` + `failure_reason=missing_artifact`, so `_executed()`
counted them as real executions → verified rate 0.286, window dead.

## What changed

Provider/routing deaths are now classified as infra, not stage
evidence — same class as the 04fcd6b admission-denial fix, one layer
down (post-admission, inside the executor):

- `scripts/devnest/shadow_eval.py`
  - `parse_opencode_events()` collects opencode `{"type":"error"}`
    events (SessionError union: ProviderAuthError / APIError /
    ContextOverflowError / ...).
  - New `provider_error_kind()` → `provider_auth` (401/403,
    ProviderAuthError), `provider_quota` (402/429), `provider_no_route`
    (404), `provider_error` (other APIError); model-behaviour errors
    return `""` and stay stage evidence.
  - `run_arm()` records `rec["provider_error"]`.
  - `bench_key(verify, model=)` — for `litellm/*` models each
    `/v1/models`-verified candidate must also pass a 1-token
    `/v1/chat/completions` probe (`_chat_ok`), closing the
    verify-then-403-at-chat gap. `load_arm_env()` passes the model
    through; `probe()` unchanged.
- `scripts/devnest/lane_gate.py`
  - `INFRA_FAILURE_REASONS` + `_infra_failure()`: provider_* reason OR
    the banked pre-classification shape (executor=opencode, wall_s>0,
    all token fields 0 — the model was never reached). Token check is
    opencode-scoped since l0/devin arms legitimately record zero
    tokens. The persisted `provider_error` metric field is audit
    metadata only — a stronger failure_reason keeps the record
    executed.
  - `_executed()` excludes infra failures; `wall_s` stays honest (the
    run really did burn ~18s of retry backoff — chose exclusion over
    falsifying wall_s=0).
  - `cmd_s0` maps `rec["provider_error"]` → `failure_reason=provider_*`
    (after tool_denial, before missing_artifact) and persists
    `provider_error` on the metric.
  - `review()` reports `infra_failures_excluded` alongside
    `admission_denials_excluded`.
- `scripts/devnest/opencode_profiles.py` — `audit_events()` collects
  the same error events + `provider_error`; `classify_failure_reason()`
  returns provider_* (after timeout, before missing_artifact);
  metric + run.json carry `provider_error`.
- `scripts/board/runner-agent.py` — closeout ledger
  `failure_reason` gets the same provider_* classification.
- `scripts/devin/runner-tooling.manifest.json` — runner-agent.py pin
  re-hashed (required by test_runner_tooling_contract).

## Verification

- 212 tests pass across the four touched suites, incl. new coverage:
  provider status mapping, banked-shape exclusion, executed-with-tokens
  still counts, provider_error-field-vs-stronger-reason precedence,
  bench_key per-model probe, audit_events error collection.
- `_chat_ok` verified live against the real LiteLLM gateway (con01):
  the chaba-env key passes `/v1/models` AND the 1-token chat probe for
  `gemini-3.5-flash-lite-free`. con01 has no BENCH candidate, so the
  403-rejection path is unit-test covered.
- Full `tests/devnest + tests/board`: 1984 passed; remaining failures
  unrelated/environmental (see trail yml `suite_status`).

## Notes / follow-ups

- Already-banked poisoned records self-heal: next `review()` excludes
  them via the zero-token rule — no ledger rewrite needed. Lane still
  needs a fresh requalification epoch after this merges + idc02 repo
  sync.
- `opencode_profiles.litellm_key()` (staged-dispatch path) is a
  separate env-only resolver with the same latent per-model risk —
  evidence exclusion covers gate poisoning; per-model probing there is
  a follow-up candidate.
- Pre-existing master bug found: `ops-readonly/profile.yml`
  `model.allowed` has a comma-joined entry
  (`litellm/gemini-3.5-flash, litellm/gemini-3.5-flash-free`) breaking
  `test_author_model_pin_propagates_to_envelope` on master — files
  identical to origin/master, unrelated to this card.

Trail: `docs/ssot/jobs/devnest/2026-12-18-lane-gate-provider-auth-evidence.yml`

lessons:
- opencode fatal provider errors land as `{"type":"error","error":{"name","data":{"statusCode"}}}` events in events.jsonl — parse them before `ev.get("part")`.
- LiteLLM `/v1/models` auth does NOT prove per-model chat access; verify with a 1-token chat/completions probe when picking run keys.
- Zero-token + wall_s>0 on the opencode executor is the provider-death signature; scope token-based exclusion to token-reporting executors or l0/devin baselines get excluded too.
- runner-agent.py is sha256-pinned in scripts/devin/runner-tooling.manifest.json — any edit needs a same-commit pin bump.
- tests/board runner-agent tests hit the LIVE fleet devin-lane semaphore on the host — run with RUNNER_DEVIN_LANE=0 when a rate-limit hold is active or they fail environmentally.
