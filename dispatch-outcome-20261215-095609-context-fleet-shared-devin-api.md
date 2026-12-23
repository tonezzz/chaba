# Dispatch outcome — decision-paid-frontier-fallback-policy-w-6cb5ea (OPS-2523)

Attempt 2 (attempt 1 died to a provider rate-limit exit=1 at 09:23 — the
very failure mode this card is about).

## What was done

Verified the dispatch lane/quota mechanics before raising the decision
request, per the prior attempt's stated plan. Findings (full trail:
`docs/ssot/jobs/board/2026-12-15-paid-frontier-fallback-verification.yml`,
committed on `dispatch/20261215-095609-context-fleet-shared-devin-api`):

1. **Spec premise correction**: `lane=paid_frontier` is only a
   classification label. Executor-unset paid_frontier cards still run
   `executor=devin provider=devin` — proven live by OPS-2459/OPS-2490
   comms — spend Devin quota, and stay inside the devin-family
   rate-limit brake. The paid route (opencode + `litellm/or-claude-fable-5.1`)
   additionally requires a fable-admitting task profile AND a complete
   `action.lane_envelope`.
2. **No unattended paid path exists today**: staged profiles
   (ops-readonly/ssot-research/storage-dryrun) don't admit fable;
   branch-code is `status:disabled`; branch-code-supervised-pilot is
   `unattended:false`, S5-only, idc02-pinned. `lane_envelope_fallback`
   explicitly refuses paid_frontier ("the paid route needs a human").
   `/card-set` admits only lane|executor|model|tags — it cannot set
   `agent_profile`/`lane_envelope`, so even spec option B's manual
   re-lane cannot reach the paid route.
3. **Deeper stall cause found**: provider rate-limit deaths burn the
   2-attempt dispatch cap (`KANBAN_MAX_ATTEMPTS` default 2). The ~30min
   claim cooldown stops new claims but can't save in-flight units —
   OPS-2449/2460/2448 parked in backlog overnight on exactly this, and
   this card's attempt 1 died the same way.
4. **Cost surface**: fable $10/$50 per Mtok, ~$0.05–0.30/contained task;
   OR key weekly-capped ($10/wk), litellm proxy $120/30d, per-alias
   budgets exist; no per-day token cap mechanism for the lane today.

## Result

- Raised board request `paid-frontier-fallback-policy-verificati-3c0193`
  on the card with four corrected options; recommended ★ = "attempt-burn
  fix + status quo" ($0 spend, fixes the actual overnight park mechanism;
  card the unattended paid-lane build separately if holds stay painful).
- Options preserve the spec's A–D mapping but flag that A/C need a
  prerequisite build (unattended fable profile + envelope staging +
  daily spend cap) and B can't reach the paid route via /card-set.
- Awaiting Tony's answer via `requests:` — nothing else to implement
  until he picks.

## How to verify

- `GET https://idc03.taila0626a.ts.net:10000/cards` → card
  `decision-paid-frontier-fallback-policy-w-6cb5ea` → `requests` block +
  comms trail.
- Code refs: `scripts/board/runner-agent.py` (ratelimit_record ~5190,
  claim defer ~5710, opencode route ~4623), `scripts/board/dispatch_repos.py`
  (LANE_MODELS ~357, lane_envelope_fallback ~1097),
  `scripts/board/board-api.py` (do_card_set ~3768),
  `evals/opencode-lane/profiles/*/profile.yml`,
  `docs/ssot/infrastructure/ssot.llm-gateway.yml`,
  `docs/ssot/infrastructure/ssot.devnest-lanes.yml`.

lessons:
- lane=<name> on a kanban card is a classifier label, not a route — paid_frontier cards with no executor/profile/envelope silently run executor=devin provider=devin. Check "ran under executor=" comms before assuming a lane spent its namesake provider.
- /card-set only edits lane|executor|model|tags — it cannot stage agent_profile or lane_envelope, so "re-lane via /card-set" cannot reach executor-bound lanes.
- Provider rate-limit exit=1 consumes the 2-attempt dispatch cap; the claim cooldown only gates NEW claims — in-flight units still die and park cards (OPS-2449/2460/2448, this card attempt 1).
- paid_frontier has no unattended fable path: staged profiles exclude or-claude-fable-5.1, branch-code is disabled, supervised-pilot is unattended:false — "the paid route needs a human" is enforced in lane_envelope_fallback.
