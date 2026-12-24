# Dispatch outcome — kanban-selftest-71c594 (run 9, tony-dell)

## Self-test verdict: PASS

Full loop verified live on this very dispatch:

- **Queue/re-arm**: Tony `do=retry` 2026-12-05 13:50 re-armed the card
  (attempts reset, `last_failure` kept as the stale cap note).
  idc02 deferred (load/core 2.93 > 1.5), idc03 deferred (2.11 > 0.7),
  tony-dell claimed 13:51, dispatch started 13:52.
- **Heartbeat**: `GET /queue` on board-api shows tony-dell heartbeat
  age ~89s (stale_after 900s) with this unit
  `devin-task-25691205-135209-kanban-selftest-created-via-us` active
  for this card.
- **Comms round-trip**: start + progress comments posted via
  `POST /comment` returned `{"ok": true}` and are visible on the card.
- **No `spec:` block** — verified by live evidence per the known
  pitfall, same as runs 1–8.

## Bug found & fixed (the run's value-add, same pattern as runs 6–8)

**Verified cards could never be re-queued once `action.attempts` hit
the cap.** `drain_verified` (merge-sweep auto-close) sets
`status=done`/`column=done` but leaves `attempts` spent. Every
subsequent `queue` — `/action do=queue` or an answered request via
answer-sweep — hit the attempt-cap guard *before* `verified` was
popped, so the card parked `failed` until a manual `do=retry`. On this
card that produced ~20 refused re-queues between 2026-12-03 and
2026-12-05 ("queue refused — attempt cap reached (2/2)") on work that
had already merged and verified twice.

Fix — a verified card's attempts belong to the cycle that already
delivered; re-queueing it is new work and gets a fresh budget (same
semantics as `do=retry`):

- `scripts/board/board-api.py` `do_action` queue: reset
  `attempts = 0` when `action.verified is True`, before the cap check.
- `scripts/board/answer-sweep.py` `apply_verb` queue: same parity
  reset (keeps the two queue doors in lockstep per run-7's contract).
- `scripts/board/board-api.py` `do_create` re-spawn
  (`on_exists=queue`): pop `verified` + `claim.session` and reset
  attempts on verified cards — it claimed "same re-arm semantics as
  /action do=queue" but skipped the delivered-cycle reset, so a stale
  `verified` could survive into a new dispatch and read to merge-sweep
  as a regressed delivered card (verified+running → close decision
  instead of the merge lane).

Non-verified capped cards still park at cap on plain queue — the
2026-11-24 churn guard is unchanged; `do=retry` remains the re-arm.

## Tests

- New: `test_queue_on_verified_card_gets_fresh_budget`
  (test_stalled_claim_lifecycle.py),
  `test_queue_on_verified_card_resets_attempts` (test_answer_sweep.py),
  `test_create_requeue_verified_card_resets_delivered_cycle`
  (test_queue_starvation.py).
- Gate set (merge-sweep, close-out, claim-order, queue-time-classify,
  runner-agent lane/reconcile, worktree-gc, push-guard, board-api
  mutations/liveness/action-persistence, kanban-act, answer-sweep,
  wiki-extension, stalled-claim-lifecycle, queue-starvation):
  **396 + 115 passed, 0 failed**.
- Full `tests/board/` sweep: one unrelated environmental failure —
  `test_control_pane_projection.py` needs the gitignored generated
  `stacks/web/public/apps/board2/index.html`; fixed locally by running
  `scripts/render-board2.py` (8/8 pass after). Not caused by this
  change; dispatch worktrees simply lack the rendered artifact.

## Verify

- Card comms show this run's start/progress/final entries; `/queue`
  lists the unit under tony-dell.
- `git show` on the dispatch branch: 4 files, +~60 lines, 3 new tests.
- Repro of the old bug: queue a card with
  `action.verified=true, attempts=2, status=done` → pre-fix it parked
  "attempt cap reached"; post-fix it queues with `attempts=0`.

## Notes / follow-ups

- `action.last_failure` still carries the stale "attempt cap reached"
  string while `status=running` — cosmetic; `do=retry` keeps it as the
  prior-failure record by design.
- The `do_create` re-spawn door still has NO attempt-cap guard for
  non-verified cards (pre-existing): a capped card re-spawned queues,
  then parks at claim. Left unchanged — whether re-spawn should act as
  a re-arm (fresh budget) or refuse at cap is a design call.

lessons:
- Verified/auto-closed cards keep `action.attempts` at cap forever —
  every queue door must treat `verified` as a new work cycle (reset
  attempts) or re-queueing delivered work parks until manual do=retry.
- board-api has THREE queue doors (do_action queue, answer-sweep
  apply_verb, do_create on_exists=queue) — fixes must be applied to all
  of them; the re-spawn door had drifted on verified/claim.session pops.
- tests/board/test_control_pane_projection.py fails in fresh dispatch
  worktrees until `scripts/render-board2.py` generates the gitignored
  board2/index.html — environmental, not a regression.
