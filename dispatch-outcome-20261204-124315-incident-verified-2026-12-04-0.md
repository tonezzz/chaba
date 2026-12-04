# Dispatch outcome — litellm-fallback-reorder-free-legs-20261204 (ADA-1720)

Card: `litellm-fallback-reorder-free-legs-20261204` (incident ADA-1720)
Branch: `dispatch/20261204-124315-incident-verified-2026-12-04-0` — commit `001709af010` (NOT pushed; dispatcher merges)
Date: 2026-12-04

## What changed

`stacks/idc03/litellm/config.yaml` — `router_settings.fallbacks` rewritten so
degraded traffic tries $0-capable legs before paid `or-*` legs. No
model_list/deployment changes; eval-judge, consult-*, image, vision,
embedding untouched per DO-NOT.

`docs/ssot/infrastructure/ssot.llm-gateway.yml` — job_classes chains +
real_name_deployments mirrored to the new order; added missing
`agent-local`/`eval-judge` entries for completeness (trimmed to fit the
350-line bloat gate).

`docs/ssot/jobs/infrastructure/2026-12-04-litellm-fallback-reorder-free-legs.yml`
— new job record with per-class ordering rationale.

## Per-class ordering decisions

- **Agentic** (tool-call, agent-local, gemini-3.5-flash-lite, chat):
  paid/free/or-gemini quality order kept; cf-qwen38-27b + cf-gpt-oss-120b
  inserted before the first paid `or-*` leg because the HARD GATE passed —
  both returned valid `tool_calls` (get_weather, city=Bangkok) through the
  gateway. `ollama-qwen7b` sits between or-* and the colab/llama3.2 tail.
  `or-free-*` excluded from agentic chains (unproven tool-calls, shared
  account-wide daily cap).
- **Batch** (summary, classify, bench, voice-aux): $0 leads —
  google-free → cf-* → ollama-qwen7b → pinned `or-free-*`
  (disable_fallbacks) → pinned paid gemini → or-gemini → colab/llama3.2
  tail.
- **chat-local**: stays $0-only per free-lane contract; added cf-* and
  pinned or-free-* only — no paid legs.
- **Dead real-name chains** (gemini-2.5-flash, gemini-2.5-flash-lite):
  $0 legs inserted before the paid or-* leg.

Key implementation detail: LiteLLM 1.105 resolves fallbacks recursively,
so `or-free-*` and `gemini-3.5-flash-lite` legs are pinned
`disable_fallbacks: true` — bare legs would expand their own `[summary]`
/ class chains mid-chain. `summary` stays bare inside `chat` + `or-free-*`
chains intentionally as an escape hatch.

## HARD GATE result (posted to card comms)

cf-qwen38-27b and cf-gpt-oss-120b both PASS tool-call eval through the
gateway (valid `finish_reason: tool_calls`). They are proven-$0 for
agentic chains.

## Deploy + verify

- Deployed via `stacks/idc03/litellm/deploy.sh` — config.yaml scp'd to
  idc03, litellm.service restarted; `/health/liveliness` OK.
- Deployed-vs-repo hash identical pre- and post-deploy
  (`dc97dc21…` → `d41cd5d4…` on both sides — no drift).
- Post-deploy probes (master key, `x-litellm-model-group` header):
  `summary`, `classify`, `bench`, `voice-aux`, `agent-local`,
  `gemini-3.5-flash-lite`, `gemini-3.5-flash-lite` real-name all served
  by `cf-qwen38-27b`; `chat` landed on `gemini-3.5-flash-free`;
  `chat-local` on local ollama qwen7b. Ledger confirmed cf-* successes.

## Live leg state at probe time (context, not changed by this card)

- `gemini-3.5-flash-lite` paid: OK (credits restored); later probes of
  `gemini-3.5-flash` (different model) 402 again — prepaid credits
  fluctuating.
- `gemini-3.5-flash-lite-free`: 429 daily cap, ~2h retry; no fallbacks
  entry of its own (pre-existing, leg-only — logs noise on direct call).
- `or-free-*` all four: OK; `ollama-qwen7b`/`ollama-llama3.2` OK;
  `ollama-qwen38b-kkmac` admission_denied (auto-recovers);
  `colab-gemma3` dead; `eval-judge`/`consult-*`/`gemini-3.5-flash` 402
  (fail-closed by design for eval-judge).

## How to verify

```
curl -s http://100.102.134.91:4000/health/liveliness
# on idc03: sha256sum ~/.config/litellm/config.yaml == repo file
# probe any reordered group via gateway with a key, check
# x-litellm-model-group response header for the serving leg
```

Helper scripts used: `/tmp/litellm-leg-probe.sh`, `/tmp/chain-probe.sh`
(on idc02; key from `~/.config/secrets/litellm.env` LITELLM_MASTER_KEY).

## Follow-ups worth noting (not carded here)

- `gemini-3.5-flash-lite-free` has no `fallbacks` entry — direct calls
  429 with "no fallback model group". Harmless (leg-only) but noisy.
- `gemini-3.5-flash` paid legs 402 — prepaid credits depleted again
  despite earlier "restored" probe; OR bench key also near cap.
- ssot.llm-gateway.yml sits at the 350-line bloat threshold after this
  change — next addition will need a split or baseline refresh.

lessons:
- LiteLLM 1.105 resolves fallbacks recursively — a bare leg naming a model with its own `fallbacks` entry expands that whole subtree mid-chain; pin `disable_fallbacks: true` on legs you want terminal.
- The pre-commit SSOT optimize gate blocks on >350-line files as NEW debt even when similar debt exists in baseline — trim to threshold rather than refreshing reports/SSOT_OPTIMIZATION_WARNINGS.json.
- Deployed-vs-repo config drift check (sha256 live vs repo before edit) is cheap and caught nothing this time — do it every gateway deploy.
- or-free-* legs share one account-wide OR :free daily cap — they are depth, not capacity; never let them lead agentic chains.
