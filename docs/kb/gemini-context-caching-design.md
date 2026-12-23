---
category: research
status: draft — proof blocked by 402 prepayment credits depleted (2026-12-03)
---

# Gemini context caching design (Chaba)

## Goal

Define a safe, measurable way to use Gemini context caching for repeated-prefix workloads without changing model pins, billing/gateway config, or production gates.

## Constraints (from KB + Gemini docs)

- **Implicit caching**: default on Gemini 2.5+; opportunistic, in-memory, best-effort TTL up to ~24h, no storage fee. Cache hit requires identical prefix from first token onward. Gemini 4 minimum 4096 input tokens; trailing 2,050-token window recomputed at standard rate per request/follow-up rules.
- **Explicit caching**: `client.caches.create` / `cached_content` on `generateContent` only for supported Gemini 3 / 2.5 models. **Not supported in Interactions API or for Gemini 4.** TTL/storage lifecycle managed by us; delete caches when done.
- **Estate guardrails**: no key/billing/gateway edits without explicit go-ahead; keep OpenRouter/Ollama as real failover; no secrets/key names/project IDs on published pages.

## Standardized Ansible run

- Playbook: `ansible/playbooks/gemini-context-cache-proof.yml` (ansible-lint production profile clean).
- Default key: `~/.config/secrets/ada-paid.env` (`key_format=raw`) on target host; override with `-e key_env_file=... -e key_format=env -e key_var=...`.
- Behavior: requires `--limit`; reads key no_log; preflight tiny generateContent probe fails clearly on 402 quota depletion; ensures `google-genai` in `/tmp/opencode/ggenai`; copies proof/A-B scripts; runs proof and optional A-B; prints redacted summary only.
- Example: `ansible-playbook playbooks/gemini-context-cache-proof.yml --limit idc03`

## Proof status (Step 1)

- Artifact: `scripts/voice-bench/g4-context-cache-proof.py` (synthetic, no keys printed, JSON report).
- 2026-12-03 local attempt using available env secret files via ada-voice venv: **blocked** with `402 RESOURCE_EXHAUSTED: Your prepayment credits are depleted...` on both implicit and explicit calls. No billing/key/gateway changes made.
- Next action: rerun on an approved free-tier/dev key with quota available; capture `/tmp/opencode/g4-context-cache-proof.json`.

## A/B candidate (Step 2)

Target a repeated-prefix, non-production eval workload first:

- **Stable prefix**: system instruction + decision rubric + output schema + fixed exemplars/policy.
- **Variable suffix**: card brief/spec/question per item.
- **Arms**: uncached baseline vs explicit cached (`generateContent`, supported Gemini 3/2.5 model). Optional implicit-only arm on same model.
- **Metrics**: `cached_content_token_count`, `prompt_token_count`, hit rate, output/thought tokens, latency, correctness/label agreement, cost estimate.
- **Do not**: tune/adopt decision-gate thresholds from this proof; do not route production decisions through it.

## Gemini 4 / Interactions rules (Step 3)

For Gemini 4, Interactions API, and Managed Agents:

- Assume **implicit caching only**; never design around explicit cache objects.
- Keep request prefix stable: `thinking_level`, tools/function declarations, system instruction, shared files/context in consistent order.
- Put volatile fields (timestamps, request IDs, per-card question) at the end.
- Resend identical `tools`, `system_instruction`, and `generation_config` on `previous_interaction_id` follow-ups.
- In stateless mode (`store=False`), append model steps verbatim including thought/tool signatures.
- Measure `total_cached_tokens / total_input_tokens` per call; treat cache as optimization, not correctness dependency.

## Cache hygiene (Step 4)

- **Versioning**: cache key includes model + system prompt hash + rubric/schema hash + content hash/SSOT revision.
- **TTL**: short TTL (e.g. 300s) for proofs; extend only with measured reuse.
- **Invalidation**: rebuild on any prefix change; never reuse across incompatible model/prefix versions.
- **Cleanup**: always delete explicit caches in `finally`.
- **Fallback**: uncached path produces identical output contract.
- **Data governance**: do not cache secrets, private user data, or unpublished sensitive content without explicit retention/go-ahead.

## Batch vs cache decision (Step 5)

| Use case | Prefer | Why |
|---|---|---|
| Many small interactive/repeated calls over same prefix | Explicit cache (3/2.5 generateContent) or implicit prefix discipline | Reuse across requests, lower latency/cost when hit rate is real |
| Large non-interactive corpus, tolerant of delay | Batch generation | Separate pricing/queue; no cache lifecycle; verify paid-tier availability first |
| Gemini 4 / Interactions agent loops | Implicit caching discipline | Explicit cache unsupported; prefix stability still matters |
| Small prompts / highly dynamic prefix | Neither | Overhead/low hit rate; keep simple |

Decision gate: run proof first, then pick cache/batch only if measured savings beat operational complexity. Free-tier batch previously returned `FAILED_PRECONDITION`; paid-capacity verification needs explicit go-ahead.
