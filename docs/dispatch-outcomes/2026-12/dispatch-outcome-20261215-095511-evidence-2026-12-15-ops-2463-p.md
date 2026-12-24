# Dispatch outcome — auto re-arm retry-capped cards (OPS-2463)

Card: `dispatch-auto-re-arm-retry-capped-cards-734426` (ref OPS-2521 / evidence OPS-2463, OPS-2439)
Attempt: 2 (attempt 1 died at ~19s on a provider rate-limit, no work landed)

## What changed

Retry-cap parks used to be terminal until a human noticed: kanban-dispatch
never even loaded `action.status: held/failed` cards, and runner-agent's
per-host ledger held forever. Both now auto re-arm after a cooldown,
bounded, then escalate visibly.

### `scripts/board/kanban-dispatch.py` (global attempt cap)

- `load_dispatch_cards` now surfaces `held`/`failed` cards — they were
  invisible to every pass, which is the freeze mechanism itself.
- `_stamp_cap_park` records `action.cap_parked_at` at both park sites
  (`_fail_or_requeue`, claim-loop `held` park). Cards parked by board-api
  (`do_claim`/`do_finish`/`do_action queue` refusal) fall back to the
  newest comms timestamp — the park note IS the newest comm for them.
- New `maybe_auto_rearm` in the main loop (under the card flock):
  - cooldown `KANBAN_REARM_COOLDOWN_S` (default 10800s = 3h)
  - re-arm = exact do=retry mutation set: `status=queued`, `attempts=0`,
    `runner`/`task_id`/`verified`/`merge_pending`/`claim.session` cleared,
    `result`→`last_failure` promotion identical to board-api do=retry,
    column → backlog. No re-classify (do=retry doesn't either).
  - bounded by `KANBAN_REARM_MAX` (default 2) per *human re-arm window* —
    the window is comms-derived (`_rearm_window`): `retry requested` /
    `queued for processing` / `re-queued` texts close it, so a manual
    do=retry refreshes the budget (runner-agent `RETRY_REARM_TEXTS` parity).
  - exhausted → escalate once: `awaiting_action` + comms + `_notify("fail")`
    lifecycle alert (Telegram-routed via /publish), card stays parked.
  - `KANBAN_AUTORETRY=0` disables the sweep.

### `scripts/board/runner-agent.py` (per-host consecutive-failure ledger)

- `retry_record_failure` stamps `cap_at` when `fails` hits `RETRY_MAX`.
- `retry_gate`: inside `RUNNER_RETRY_REARM_COOLDOWN_S` (default 3h) holds as
  before; after cooldown forgives the ledger (`fails=0`, `auto_rearms+1`,
  `rearms` re-baselined, `auto re-arm N/M` comms) up to
  `RUNNER_RETRY_REARM_MAX` (default 2); then escalates once —
  `awaiting_action` comms + `_notify("fail")` — and keeps holding.
- Manual ↺ retry unchanged (existing comms-forgive path).

Per-host vs global respected: runner-agent only forgives its own ledger;
board-api `do_claim` still enforces the global `action.attempts` cap, which
the kanban-dispatch sweep owns.

## Verification

- New tests: `tests/board/test_kanban_dispatch_rearm.py` (7) and
  `RetryCapAutoRearmTest` in `tests/board/test_runner_agent_retry.py` (5) —
  cooldown hold, do=retry-semantics re-arm, bounded-then-escalate,
  human-retry budget refresh, AUTORETRY=0 off, legacy no-timestamp fallback.
- Regression run (all OK): test_stalled_claim_lifecycle,
  test_kanban_dispatch_card_index, test_kanban_dispatch_rails,
  test_claim_order, test_dispatch_close_out, test_dispatch_runner_resilience,
  test_runner_agent_lane, test_runner_agent_reconcile, test_executor_contract
  (141), test_build_task_regressions + test_queue_starvation (41, slow —
  lesson-primer corpus scan in the worktree).
- Dry-run over the live card corpus (`maybe_auto_rearm`, cooldown treated
  as served): all 28 `status=failed, attempts=2/2` cards → `auto re-arm
  1/2`, 0 escalations, 0 holds. On deploy they re-arm on the first pass
  (parks are >3h old); claims still flow through host-cap / daily-budget /
  waiting-cards gates, so the backlog drains at normal cadence. This is
  the intended un-stick — expect ~28 queued dispatch cards to drain over
  the next hours, each with at most 2 auto re-arms before escalation.

Trail: `docs/ssot/jobs/kanban/2026-12-15-retry-cap-auto-rearm.yml`

lessons:
- load_dispatch_cards' status filter IS the freeze: parked statuses must
  be in the loaded set or no sweep can ever see them.
- board-api has THREE cap-park doors (do_claim, do_finish, do_action
  queue-refusal) that don't stamp dispatcher-local fields — comms
  timestamps are the portable park-time fallback.
- runner-agent and kanban-dispatch implement the same claim gates twice —
  the auto re-arm had to land in both or the two lanes would diverge.
- test_build_task_regressions/test_queue_starvation take ~6min in dispatch
  worktrees (primer corpus scan) — don't read a 300s timeout as a failure.
