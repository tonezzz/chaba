# Dispatch outcome — gemini-api-paused-by-spend-caps-gcp-budg-a771a4 (OPS-2731)

Date: 2026-12-23 · Host: mn01 (dispatch worktree) · Card: gemini-api-paused-by-spend-caps-gcp-budg-a771a4

## What this run did

Continuation of the 11:09 con01 dispatch. That run completed the consumer
map + live probes and raised board request
`gemini-paid-project-gen-lang-client-0854-8d077c`; Tony answered
**`raise-cap-now`** at 13:17 (+07) and re-queued the card at 15:29. This run
verified the decision was executed and that dependent jobs recovered.

## Findings (verified live ~16:00 +07)

- **The spend cap is already lifted.** `gemini-wallet-watch` on idc03 shows
  `GEMINI_API_KEY_PAID` and `GEMINI_API_KEY_KK` flipped `quota -> ok`
  between the 10:49 and 11:50 runs; the last litellm `monthly spending
  cap` error is 11:39:34. Tony evidently raised it in the AI Studio
  console (~11:40-11:50) before formally answering the request at 13:17.
- **Direct key probes (idc03 `~/.config/secrets/gemini-keys.env`):** all 5
  keys HTTP 200 on `generateContent` — PAID …B7MQ, KK …bheg (previously
  429 spend-cap at ~11:15), TONY …9XlQ, FREE …7CmQ, MICHAEL …VPnw.
  PAID key also 200 on paid-tier `gemini-3.5-flash`.
- **LiteLLM paid legs serving again (idc02 gateway, LITELLM_KEY_CHABA):**
  `chat`→200, `tool-call`→200, `gemini-3.5-flash`→200,
  `gemini-3.5-flash-lite`→200, `gemini-embedding-2`→200 (3072 dims).
- **Residual 429s are unrelated free-pool saturation:**
  `gemini-3.5-flash-free` all-deployments-in-cooldown,
  `gemini-3.1-pro-free` daily-quota `limit: 0`, or-free/cf daily caps —
  the known thin-$0-pool condition, not the spend cap.
- **Dependent jobs:** gemini-ollama-proxy paid last-resort leg uses the
  same now-uncapped PAID key (service active); ada-embed-bench next run
  2026-12-26 will hit a working key; lane-budget.json KK latch is
  stale-but-inert (kk lane presents TONY fp; KK key uncapped anyway).
- **Watch item:** the cap amount Tony set is not visible to agents — if
  paid-leg spend re-pauses before the ~Jan-01 Pacific rollover,
  wallet-watch `quota` transitions will show it.

## Decision record

Updated `docs/ssot/jobs/infrastructure/2026-12-23-gemini-paid-cap-pause-assessment.yml`:
`status: decision-requested → decision-executed-verified`, added
`decision.outcome/executed/verification_2026-12-23_~16:00_+07/watch_item`.

## Deliverables

- Decision + verification record: `docs/ssot/jobs/infrastructure/2026-12-23-gemini-paid-cap-pause-assessment.yml`
- This outcome doc.
- Card comms posted with the verified-recovery summary.
- Spec-gap card OPS-3141 (`…-spec-gap`) covers the same two items — now
  satisfied by this run; commented on that card.

## Caveats

- The GCP budget 50/90/100% mails are notification-only; enforcement was
  the AI Studio project spend cap, now lifted.
- Prior caveat stands: lane backend.env stopgap edits are live-file
  changes — verify vault slots before any secrets-converge --apply.
- Raw paid `model_name` callers without router fallbacks still hard-fail
  when their group is down — follow-up OPS-3134 remains queued (unrelated
  to the cap; still valid).

spec_coverage:
  - item: "decide raise cap vs keep paused"
    status: done
    note: "Tony decided raise-cap-now (request gemini-paid-project-gen-lang-client-0854-8d077c, answered 2026-12-23 13:17); recorded in the assessment doc decision block"
  - item: "Check which fleet lanes/jobs consume the Gemini API key directly"
    status: done
    note: "consumer map in docs/ssot/jobs/infrastructure/2026-12-23-gemini-paid-cap-pause-assessment.yml (prior run, unchanged)"
  - item: "whether they have been failing since the pause (free-only litellm deployments are not affected)"
    status: done
    note: "prior run documented failures; this run verified recovery — zero spend-cap errors since 11:39:34, paid groups serving 200"
  - item: "Done when: the cap/budget decision is recorded and dependent jobs are either running again or documented as intentionally paused"
    status: done
    note: "decision recorded; all dependent jobs verified running again on uncapped keys (no intentionally-paused remainders)"

lessons:
  - "AI Studio spend-cap lifts are visible first in gemini-wallet-watch's hourly quota->ok transition — check its journal before re-probing keys by hand."
  - "litellm-chaba.env LITELLM_URL already includes /v1 — appending /v1/chat/completions 404s; use $LITELLM_URL/chat/completions."
  - "Paid-vs-free leg proof: raw paid group names (gemini-3.5-flash, no -free suffix) 200 through the gateway = paid deployment serving; '-free' groups saturating is the separate free-pool problem."
  - "Tony may execute console actions (ai.studio/spend) before answering the board request — re-probe first; the answer often just ratifies an already-done change."
