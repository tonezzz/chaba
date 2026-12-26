# Dispatch outcome — ops-dispatch-lane-health

Card: `ops-dispatch-lane-health` (OPS-0138 / OPS-0133 stall classes,
evidence chat 2026-12-19). Branch
`dispatch/25691219-110218-evidence-chat-2026-12-19-ops-0`.

## What changed

Lane-health automation in `scripts/board/` so the two observed stall
classes self-repair inside the kanban-dispatch tick instead of waiting
for a human `/card-set` / `/action`:

- `scripts/board/dispatch_repos.py`
  - `lane_envelope_queue_staged(card)` — true only for the queue-time
    classifier staging signature (free_lane + dispatch, executor/
    target_host pinned opencode/idc02, unattended, empty mcp_allowlist,
    profile in `STAGED_LANE_PROFILES`). Distinguishes classifier output
    from an author envelope contract.
  - `drop_stale_lane_envelope(a)` — canonical home of the OPS-2612 drop
    semantics.
- `scripts/board/board-api.py` — `_drop_stale_lane_envelope` now
  delegates to `dr.drop_stale_lane_envelope` (one implementation, two
  callers).
- `scripts/board/kanban-dispatch.py`
  - `lane_stall_check` (phase A, under card flock): a `queued` card
    whose `lane_envelope` has waited > `KANBAN_LANE_STALL_MIN` (default
    30m, `0` disables; age from `action.queued_at`) gets `lane stall`
    comms + ONE fallback per queue epoch — drop the staged envelope,
    pin `executor=devin`, the same end-state the manual `/card-set`
    produced on OPS-0138. Only the queue-staged classifier contract
    auto-falls-back; paid-frontier, author envelopes, exotic profiles,
    and opencode-namespace model pins park `awaiting_action`. A second
    stall on the fallback route parks once — keyed to `queued_at` via
    `action.lane_stall.qts`, so re-queue re-arms. Attempt-cap and
    runner-claimed cards untouched.
  - `_idle_manual_candidates` + `auto_queue_fire` (phase B, network):
    `idle`+`manual`+`lane_source` cards whose `classified as manual`
    comms is still the newest lifecycle event get ONE `POST /action
    do=queue` after `KANBAN_MANUAL_QUEUE_MIN` (default 15m, `0`
    disables), bounded by `KANBAN_AUTO_QUEUE_MAX` (default 1) durable
    marker comms. Board-api re-classifies under its own flock — all
    refusals (`_refuse_human_queue`, attempt caps, specless gap) still
    apply. Transport errors and `already *` races spend nothing.
- `tests/board/test_dispatch_lane_stall.py` — 20 new tests.
- Docs: `docs/kb/lane-stall-sweep.md` (operator runbook) +
  `docs/ssot/jobs/kanban/2026-12-19-lane-stall-sweep.yml` (trail).

## Result / how to verify

- `python3 -m pytest tests/board/test_dispatch_lane_stall.py` →
  **20 passed**. `test_staged_envelope_falls_back_to_devin` +
  `test_fallback_card_claims_on_devin_path` cover the OPS-0138 scenario
  end-to-end (staged envelope stalls → executor=devin fallback → card
  claims); `test_no_infinite_refire_then_parks` +
  `test_new_queue_epoch_rearms_sweep` cover the no-loop bound; the
  manual-escape tests cover the OPS-0133 path.
- Regression: `test_dispatch*.py` + `test_claim_order.py` +
  lane/routing/queue tests → **343 passed**. Two pre-existing failures
  reproduce on the base commit (verified via stash): the
  `test_author_model_pin_propagates_to_envelope` model-allowlist drift
  and 3 `test_executor_contract` devin-path tests gated by this host's
  live fleet rate-limit hold — neither is caused by this change.
- Env knobs: `KANBAN_LANE_STALL_MIN`, `KANBAN_MANUAL_QUEUE_MIN`,
  `KANBAN_AUTO_QUEUE_MAX` (all documented in the kb note).

## Notes

- No push, no deploy — merge-sweep owns close-out.
- `answers.jsonl` had no entries; no open questions were raised.

lessons:
- Index-cached `action.status` in kanban-dispatch's card index covers the FULL card corpus (idle cards are recorded, just not returned by load_dispatch_cards) — idle cohorts are cheap to find via the index without re-scanning ~900 YAMLs.
- Distinguishing classifier-staged envelopes from author envelopes needs a signature check (dr.lane_envelope_queue_staged), not just "has lane_envelope" — author contracts must park, not be voided.
- Once-per-epoch markers keyed to action.queued_at survive re-queues correctly: every ->queued writer re-stamps it, so a stale marker can't suppress a new epoch.
- POSTing through the real /action door (instead of mutating the card) keeps board-api's flock + refusal logic authoritative for auto-queue escapes.
- Live fleet state (rate-limit holds) leaks into executor-contract tests — failures there need a stash-vs-base check before being called regressions.
