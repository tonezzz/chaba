# Dispatch outcome — gemini-api-paused-by-spend-caps-gcp-budg-a771a4 (OPS-2731)

Date: 2026-12-23 · Host: con01 (dispatch worktree) · Card: gemini-api-paused-by-spend-caps-gcp-budg-a771a4

## What was found

**The paid Gemini project is still spend-capped.** Live probes (2026-12-23 ~11:15 +07, generateContent ping per key in idc03 `~/.config/secrets/gemini-keys.env`, values never printed):

- `GEMINI_API_KEY_PAID` (fp e36619371e, …B7MQ) and `GEMINI_API_KEY_KK` (fp 1396498f14, …bheg) → HTTP 429 "Your project has exceeded its monthly spending cap" — the shared billed project (gen-lang-client-0854236591 per 2026-11-24 verification) remains paused since ~Dec 1–6. It burned ~$10 within ~5 days of the Dec-01 reset; next auto-rollover ~Jan-01 Pacific.
- `GEMINI_API_KEY_TONY` (…9XlQ), `GEMINI_API_KEY_FREE` (…7CmQ), `GEMINI_API_KEY_MICHAEL` (…VPnw) → free-tier daily-quota 429s, NOT the spend cap. TONY no longer behaves as a paid-project key (SSOT attribution stale — do not rely on it as paid failover).

**Direct consumers of the capped project:** LiteLLM gateway on idc02 — every `gemini/*` paid deployment uses `GEMINI_API_KEY_PAID` (groups gemini-3.5-flash, -lite, 3.1-pro, embedding-2, image, tool-call, eval-judge, voice-aux, chat primary); gemini-ollama-proxy paid last-resort leg (idc03, mddb-gemini.env); ada-embed-bench (Sat weekly, next 12-26); `GEMINI_API_KEY_KK` has no live consumers since the 2026-12-22 kk-ha swap to the TONY key. **No host holds a live direct-Google-key `gemini-api-key.env`** — con01/idc02/omen/dell all point at the LiteLLM gateway; tony-dell's legacy file retired 2026-11-26.

**Indirect (gateway virtual keys → @paid legs):** all ada lane REST side-calls, paid-first job classes (tool-call, eval-judge, voice-aux, chat, image, embedding aliases), and scheduled jobs (backlog-spec-enrich, devin-bank-distill, devin-session-mining, news-sentiment scorer, micro-bench, report-comms-narrate). These degrade through configured router fallbacks to $0 legs **by design** — litellm journal shows 4,153 spend-cap error lines since Dec-20 but aliases still serve.

**Hard failures:** raw model_name callers of `gemini-3.1-pro`, `gemini-3.5-flash`, `gemini-3.1-flash-lite-image` get "no fallback model group was found" (~1,368 fails each since Dec-20). Follow-up card filed: OPS-3134 (queued).

**Voice lanes — all working on free-tier keys (verified live):** tony-ha + ada-ha on FREE (…7CmQ, 21 Live sessions today on tony), kk-ha on TONY (…9XlQ post-stopgap, Live connected 10:47 today), michael-ha on MICHAEL, dev lanes on FREE. lane-budget.json holds only the KK-key latch (fp 1396498f14, 2026-12-22 14:51) which auto-cleared on the key swap — kk voice is NOT blocked. ada-live-canary FREE-key connect ok hourly. Embed lane healthy (gemini-primary, circuits closed=none).

**Compounding (not Gemini-cap):** cf-* legs exhausted daily neuron allocation today; or-free daily cap; ollama legs flaky under host load; colab-gemma3 dead — the $0 pool is thin independent of this card.

## Decision

Spend/console action is Tony's gate (gemini-billing-dunning-procedure step 3). Board request raised on the card: **keep-paused-til-jan1 (recommended) / raise-cap-now / raise-and-split-projects**. Rationale for the recommendation: the $10/mo cap was Tony's own hard-stop after the 2026-10-13 prepaid depletion; all user-facing voice already rides free tier and works; gateway fallbacks absorb REST degradation; paid-project spend is currently $0; only ~8 days to rollover; if raised, ~$15–25 covers the remainder of December at the observed ~$2/day burn.

## Deliverables

- Decision/evidence record: `docs/ssot/jobs/infrastructure/2026-12-23-gemini-paid-cap-pause-assessment.yml`
- Follow-up card: OPS-3134 `litellm-router-fallbacks-for-raw-paid-ge-4e2ece` (queued) — fallbacks for raw paid model_names
- Board request `gemini-paid-project-gen-lang-client-0854-8d077c` on the card awaiting Tony

## Caveats recorded

- Lane backend.env stopgap edits are live-file changes; secrets-slot-audit checks presence/mode not content — a secrets-converge --apply could revert kk-ha to the capped KK key if vault holds pre-stopgap values. Verify vault before any converge apply.
- ssot.secrets.yml consumer attributions are stale vs live routing (documented in the job doc).

spec_coverage:
  - item: "decide raise cap vs keep paused"
    status: partial
    note: "investigation + recommendation complete; board request gemini-paid-project-gen-lang-client-0854-8d077c raised — spend decision is Tony's console gate, answer pending"
  - item: "Check which fleet lanes/jobs consume the Gemini API key directly"
    status: done
    note: "full consumer map in docs/ssot/jobs/infrastructure/2026-12-23-gemini-paid-cap-pause-assessment.yml — LiteLLM @paid legs, ollama-proxy paid leg, embed-bench, lane REST via virtual keys; gemini-api-key.env verified LiteLLM-repointed on all hosts"
  - item: "whether they have been failing since the pause (free-only litellm deployments are not affected)"
    status: done
    note: "paid legs failing since ~Dec-01 (4,153 cap errors since Dec-20) absorbed by fallbacks; hard-fail raw model_names enumerated; free-only deployments unaffected and verified serving"
  - item: "Done when: the cap/budget decision is recorded and dependent jobs are either running again or documented as intentionally paused"
    status: partial
    note: "all dependent jobs verified running (voice on free keys) or documented degraded-by-design; final cap decision awaits Tony's request answer — card correctly stays open on that item"

lessons:
  - "AI Studio 'monthly spending cap' is per-PROJECT (ai.studio/spend); the 429 body distinguishes spend-cap vs free-tier daily quota vs retired-model 404 — probe each key, don't infer project membership from SSOT (TONY key drifted to free-tier behavior since the 2026-11-24 verification)."
  - "lane_budget latch fp = sha256(api_key)[:10]; it auto-clears on env key change, so a backend.env key swap unblocks voice without touching data/lane-budget.json."
  - "Live lane backend.env GEMINI_API_KEY diverges from ssot.secrets.yml slot attribution — fingerprint-match live files against gemini-keys.env for ground truth."
  - "LiteLLM absorbs upstream failure only for model_names WITH router_settings.fallbacks entries; raw paid model_name callers hard-fail with 'no fallback model group was found' — grep that phrase in the journal to find unprotected callers."
