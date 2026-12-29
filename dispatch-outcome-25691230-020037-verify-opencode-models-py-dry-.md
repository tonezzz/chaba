# Dispatch outcome — litellm-verify-probe-key-budget-ada-sec1286

Card: `litellm-verify-probe-key-budget-ada-sec1286` (attempt 2, tony-dell)
Date: 2026-12-30

## Verdict

Already fixed upstream by P1 (commit `164cdc2bea7`, merged to master,
present in this worktree) and **verified live**. This run confirmed the
fix end-to-end and added a 5-line docstring note so future `--dry-run`s
don't re-trigger the same confusion. One commit on the dispatch branch:
`75964c68b6a`.

## Which slot supplied ada-sec1286 (root cause)

On idc02, three env slots hold the **same** virtual key (sha256
`52c23bc213`, values never printed):

- `~/.config/opencode-serve.env` → `LITELLM_KEY`
- `~/.config/secrets/litellm-ada.env` → `LITELLM_KEY`
- `~/.config/secrets/litellm-keys.env` → `LITELLM_KEY_ADA`

Per `ssot.llm-gateway.yml` `key_model_allowlists.env_var_to_alias`,
`LITELLM_KEY_ADA` → alias **`ada-sec1286`** ($30/30d, budget tier
`sec1286-ada-20261201`, unrestricted models — the shared
interactive/eval ADA role).

The old `verify-opencode-models.py` key fallback (`KEY_FILES` order,
serve.env first) resolved one of these → every litellm/* probe
authenticated as ada-sec1286. That key is budget-capped product
spend; once interactive/eval traffic pushed it over $30/30d, LiteLLM
returned HTTP 422 `budget_exceeded` for **every** model on that key —
all-fail probe output, hence ocb-model-verify/ocb-models-status looked
inconclusive. Underlying key budget is owned by card
`budget-watch-ada-sec1286` (review) — out of scope here.

## The fix (already landed, now verified)

- `verify-opencode-models.py` precedence: `VERIFY_LITELLM_KEY` /
  `LITELLM_PROBE_KEY` env → `~/.config/secrets/litellm-probe.env`
  (`VERIFY_LITELLM_KEY_FILE` override) → legacy `KEY_FILES`.
  `probe_key_source` is reported in the JSON summary and the MDDB doc
  header, so key regressions are observable.
- Dedicated virtual key `litellm-probe` ($2/30d, unrestricted, declared
  in `ssot.llm-gateway.yml` `key_contract`) minted 2026-12-28, stored
  `idc02:~/.config/secrets/litellm-probe.env` (0600). Its key hash
  (`5228355dfe`) differs from every product key slot.
- Fleet topology: **idc02 is the sole active prober**
  (`--probe-all-routes`, hourly :20+jitter); tony_dell/idc03/con01/
  tony_omen run `--from-mddb idc02` consumers; daily 06:30
  `opencode-models-verify-publish` on idc02 upserts the
  `ocb-models-status` wiki page.

## Live verification (2026-12-30 ~01:24 +07)

- idc02 `opencode-models-verify.service` last run: rc=0,
  `probe_key_source: file:.../litellm-probe.env`, `gateway_ok: true`,
  `probe_mode: active`, mddb 200. Counts: ok=52 fail=43 key_denied=8
  skip=12 off=0.
- Latest MDDB `ocb-model-verify` doc for idc02: **zero** rows containing
  `422`/`budget`. The 43 fails are genuine upstream signal — cf-*
  models HTTP 429 (Cloudflare free-tier rate limits), cache-pilot 503,
  chat-local TimeoutError, or-gemini-2.5-flash 404 — exactly what the
  job exists to surface.
- Direct spot probe on idc02 via the resolved creds: `gemini-3.5-flash-
  lite` → ok; `or-free-nemotron-nano`, `gemini-3.5-flash` → TimeoutError
  (upstream, not budget).
- tony-dell consumer run 01:24: `probe_mode: from-mddb:idc02`, rc=0,
  mddb 200 (its `probe_key_source: legacy:...` is cosmetic — litellm
  probes are not sent in consumer mode).
- `pytest tests/devnest/test_verify_opencode_models.py`: 13/13 pass.

## Change made

`scripts/devnest/verify-opencode-models.py` docstring: notes that
`litellm-probe.env` is provisioned only on idc02 and `--dry-run` should
run there — on consumer hosts the legacy fallback resolves a
budget-capped product key (ada-sec1286) and litellm/* probes aren't sent
anyway (`--from-mddb`). Prevents re-filing this card from a manual
dry-run on the wrong host.

## How to verify

- `ssh idc02 'journalctl --user -u opencode-models-verify.service -n 60'`
  → `probe_key_source: file:/home/tony/.config/secrets/litellm-probe.env`.
- MDDB `ocb-model-verify` latest idc02 doc → no 422/budget rows.
- `ssh idc02 'cd ~/CascadeProjects/chaba && python3 scripts/devnest/
  verify-opencode-models.py --dry-run'` → litellm/* rows fail only on
  genuine upstream errors, never `Budget has been exceeded`.

spec_coverage:
  - item: "Dig into which env/key slot supplies ada-sec1286"
    status: done
    note: "3 slots share one key value on idc02 (opencode-serve.env:LITELLM_KEY, litellm-ada.env:LITELLM_KEY, litellm-keys.env:LITELLM_KEY_ADA); alias ada-sec1286 per ssot.llm-gateway.yml env_var_to_alias; verified via sha256 equality, no secrets printed"
  - item: "why budget exceeded"
    status: done
    note: "ada-sec1286 = shared interactive/eval ADA key, $30/30d cap; product traffic exhausted it so LiteLLM 422'd every probe regardless of model"
  - item: "fix probe key/budget or key selection so model verification is trustworthy again"
    status: done
    note: "fixed upstream in 164cdc2bea7 (dedicated litellm-probe key + idc02-centralized probing); verified live today — 0 budget/422 rows; docstring note added in 75964c68b6a"

lessons:
  - "verify-opencode-models key resolution is observable via probe_key_source in the JSON summary + MDDB doc header — check it before trusting fail counts"
  - "litellm-probe.env exists ONLY on idc02; --dry-run on consumer hosts still falls back to legacy product keys (cosmetic — they run --from-mddb and never probe litellm)"
  - "three env slots on idc02 hold the SAME ada-sec1286 key value (serve.env, litellm-ada.env, LITELLM_KEY_ADA) — hash-compare secret files to map slots without printing values"
  - "consumer hosts' probe_key_source shows 'legacy:...' even though litellm probes aren't sent — don't misread it as a regression"
