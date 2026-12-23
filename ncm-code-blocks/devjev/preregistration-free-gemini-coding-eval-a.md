# Pre-registration: Free Gemini text/code models for coding eval (Option A)

**Status:** FINALIZED DRAFT (pending RUN GATE approval). **No run yet. No retune, no adoption, no routing, no spend.**  
**Date:** 2026-12-03  
**Owner:** DevJev/jevteam lead session  
**Related:** `ncm-code-blocks/devjev/devjev-concept.md`, `ncm-code-blocks/devjev/preregistration-p0-p1.md`

## RUN GATE — do not execute API calls until all checked

- [ ] User gives explicit "run pilot" approval in chat (this message is not that approval).
- [ ] Key eligibility verified: selected key is Ansible-managed, **not leaked/compromised**, correct project/tier/quota, terms acceptable. **Note:** `ssot.secrets.yml` marks `gemini-ada` (GEMINI_API_KEY_FREE) as `LEAKED 2026-09-21` with rotate steps — verify rotation/status before use; do not assume usable.
- [ ] Quota/tier snapshot captured (redacted) from AI Studio/rate-limit dashboard before run.
- [ ] Benchmark frozen (commit/hash), budget caps confirmed, artifact paths confirmed.
- [ ] No paid fallback path: key/endpoint/model must be free-tier only; any paid fallback = FAIL/STOP.

## 1) Question

Can approved **free-tier Gemini text/code API capacity** (standard generateContent / coding-capable text models, **not** Gemini Live realtime audio WS) provide useful coding assistance under a no-spend, no-paid-fallback, no-adoption evaluation?

## 2) Scope / Non-goals

- In scope: small, versioned, deterministic coding benchmark; explicit quota/rate-limit observation.
- Out of scope: production routing/adoption; Gemini Live; any paid fallback; any secret exposure; training/fine-tuning; retuning after seeing results.

## 3) Secrets / Key handling (Ansible-managed, required)

All secrets **must** be managed via Chaba Ansible secrets system. No ad-hoc plaintext keys in chat, command lines, committed files, logs, or artifacts.

- **Manifest:** `chaba/docs/ssot/infrastructure/ssot.secrets.yml` (metadata only; no values).
- **Declared end-state converge:** `ansible/playbooks/secrets-converge.yml` (controller `tony-dell`, per ansible-first).
- **Surgical env-key edits:** `ansible/playbooks/env-key-set.yml` (only where appropriate).
- **Ansible-first guardrails:** locate existing playbook; confirm target from SSOT/inventory; `--check --diff --limit <host>` before change; explicit approval for disruptive/service-restart/edge/DNS/firewall/package changes; no blanket fleet runs; no secrets in chat/cmdlines; record rollback/evidence.
- **Runtime:** inject key via Ansible-managed env/slot. Artifacts record only key **alias/id** (e.g. `gemini-ada` / `GEMINI_API_KEY_FREE` slot name), never value. Temp key files, if any, 0600, scoped, deleted immediately after use.

## 4) Proposed pilot arms (finalize before run)

| Arm | Type | Candidate | Notes |
|---|---|---|---|
| `baseline-local` | local/no-key | `kkmac-qwen38b` (reference) or existing verified local baseline | Only comparable if same coding benchmark used; otherwise report separately. |
| `gemini-free-text` | free Gemini text/code | Candidate: `gemini-3.5-flash-lite` via `GEMINI_API_KEY_FREE` free-tier alias (`gemini-3.5-flash-lite-free` in litellm config) or direct API equivalent | **Verify exact model ID, endpoint, quota, tier, terms before run.** No paid fallback. |

## 5) Benchmark / Tasks (proposed pilot)

Small pilot, frozen before first result. **No retune after seeing results.**

- **Size:** 5 tasks pilot (expand only by pre-registered addendum before seeing expanded results).
- **Task type:** deterministic coding micro-tasks from existing repo context (bugfix/test-fix/small refactor) with explicit verifier command and pass condition.
- **Record per case:** task id, prompt hash, repo commit/snapshot, model, key alias (not value), request/response metadata (redacted), verifier command, exit/pass, latency, errors.
- **Held-out:** pilot cases fixed before run; no cherry-picking.

**To finalize before run:** exact task list, commits, verifier commands, artifact path.

## 6) Metrics / Gates

| Metric | Gate / Note |
|---|---|
| Task pass@1 (deterministic verifier) | Primary |
| Format/tool-call/patch applicability | Required for agentic coding use |
| Latency p50/mean | Report only |
| 429/quota/auth/timeout/error rate | Any paid fallback = FAIL/STOP |
| Quota/budget consumed | Stay within cap; stop on cap |
| No-spend proof | **Unproven unless billing/ledger evidence**; do not claim no-spend without evidence |
| Reproducibility | Required before any adoption consideration |

**Hard FAIL/STOP:** paid fallback/key used; secret exposed; benchmark changed after first result; retuning after results; quota/billing uncertainty hidden as "free".

## 7) Budget / Safety caps (proposed pilot)

- Max 5 cases, max 2 attempts/case, max 15 total API requests.
- Max ~10 minutes wall-clock for API phase.
- Stop immediately on 429/quota exhaustion burst, billing/payment/quota uncertainty, or fallback-to-paid signal.
- No production routing; no adoption; no lane/config changes.

## 8) Artifacts

- Prereg (this file): `ncm-code-blocks/devjev/preregistration-free-gemini-coding-eval-a.md`
- Results: `/tmp/opencode/free-gemini-coding-eval-a-pilot-20261203.json`
- Report: `/tmp/opencode/free-gemini-coding-eval-a-pilot-20261203.md`
- Redacted quota/tier snapshot: `/tmp/opencode/free-gemini-coding-eval-a-quota-snapshot-20261203.txt`

## 9) Decision rule

No adoption/routing/promotion. After run, report only what was measured. Any next step requires gates pass, reproducibility, no-paid proof or explicitly accepted uncertainty, and user approval.
