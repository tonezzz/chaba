# Dispatch outcome — kanban-dispatch claim/start/merge race fixes (audit 2026-12-15)

Card: `kanban-dispatch-claim-cycle-race-fixes-w-cfa54a`
Scope: `scripts/board/kanban-dispatch.py` claim/start/merge cycle — findings S1, S2, S4, S5, S10.

## What changed

### S1 — start_pending phase-B write-back ownership guard
`start_pending()`'s `apply()` now re-reads the card under the flock and bails
`"claim moved on — write-back skipped"` unless `action.status == 'starting'`
and `action.runner == HOST` — the same guard `_lane_defer_revert` already had.
The ~120s unlocked `devin-dispatch start` window can no longer stamp
running/task_id onto a card that was held/retried/reclaimed meanwhile.

### S2 — devin-dispatch start crash paths
`sh([DISPATCH, "start", ...])` is wrapped in try/except (timeout/OSError no
longer kills the whole drain pass). On crash or rc!=0/empty stdout:
- `_recover_task_id(cid, started)` scans
  `~/.local/share/devin-dispatch/tasks/*/{meta.json,prompt.txt}` for files
  newer than launch start that name this card — a post-mkdir crash leaves a
  LIVE session whose id we never saw; recovering it avoids the double-launch
  the audit described.
- Unrecoverable crashes (no task dir = nothing launched) go through
  `_start_crash_revert()` → `_fail_or_requeue` (auto-retry under cap, parked
  failed at cap) instead of IndexError/uncaught kill, and the devin-lane
  lease is released via `devin_lane_release(cid, ok=False)` outside the card
  flock. rc==0 + recovered id proceeds as a normal dispatch.

### S4 — merge_pending_one write-back ownership guard
`apply()` now early-returns `"claim moved on — merge write-back skipped"`
unless `status == 'done'` and `merge_pending` is still set — a mid-merge
`do=retry`/hold re-queue can no longer be overwritten by this attempt's
verified/merge stamp.

### S5 — starvation tier survives own writes
- `dispatch_repos.stamp_queued(action)` sets `action.queued_at` (epoch) on
  every transition into `status=queued`; `claim_sort_key`'s starvation tier
  now measures queue age from `queued_at` (fallback `updated` for
  pre-stamp cards) instead of `card.updated`, which every defer-note/comms
  write was bumping — chronically-deferred cards can finally reach the
  starve tier.
- `stamp_queued` call sites: kanban-dispatch (`requeue_dead`,
  `_fail_or_requeue`, `maybe_auto_rearm`, `_lane_defer_revert`,
  `merge_pending_one` requeue), board-api (`do_action` queue + retry,
  `do_finish` requeue, `do_create` queue paths), answer-sweep
  (queue/defer + retry verbs; inline fallback when `dr` is unavailable),
  merge-sweep (`fail_attempt` requeue).

### S10 — duplicate `_blocker_released` + run-level mutex
- Removed the verbatim duplicate `_blocker_released` (was defined twice).
- Added `_run_mutex()`: non-blocking `flock` on
  `/tmp/kanban-dispatch-run-<uid>-<host>.lock` (override:
  `KANBAN_DISPATCH_RUN_LOCK`) at the top of `main()`; the loser prints and
  exits 0. A manual run overlapping the timer can no longer both phase-A
  claim the same 'starting' card.

## Tests

- New `tests/board/test_claim_cycle_races.py` — 19 tests covering all five
  findings (ownership guards, crash/recovery paths, queued_at starvation,
  run mutex, stamp coverage). Added to `REPO_TESTS['chaba']` merge-gate list.
- `test_dispatch_close_out.py` MergeRetry fixtures updated to carry the
  `merge_pending: true` marker the S4 guard requires (matches the real
  `finish_one` precondition).
- Test-isolation fix (pre-existing flake, exposed by this work):
  `runner-agent.py` does `os.environ.setdefault("BOARD_API", "https://idc03…")`
  at import; any kanban-dispatch module loaded afterwards in the same pytest
  process binds the LIVE board-api and its `/devin-lane` semaphore. Pinned
  `DEVIN_LANE_ON = False` in `test_dispatch_runner_resilience.py`,
  `test_queue_starvation.py` (2 classes), `test_executor_contract.py`
  (KanbanDispatchContractTest).

## Verification

- `pytest tests/board/test_claim_cycle_races.py` — 19/19 pass.
- `pytest` over the 14 claim-cycle-adjacent files listed above —
  **390 passed, 16 subtests passed** (6m20s).
- Happy path unchanged: guards only fire when the card moved on; stamps are
  additive fields; mutex only serializes concurrent passes.

## Notes / follow-ups

- `action.queued_at` is new card-schema surface — readers that whitelist
  action keys are unaffected (it's inside `action`, same as `attempts`).
- `_recover_task_id` keys off `DISPATCH_DIR` env (same default devin-dispatch
  uses) and the `kanban card '<cid>'` prompt rail — a prompt-format change
  would degrade recovery to the safe requeue path (meta.json card field is
  the backup probe).

lessons:
- runner-agent.py leaks `BOARD_API=https://idc03…` into os.environ at import — any test loading kanban-dispatch afterwards hits the LIVE /devin-lane semaphore; pin `DEVIN_LANE_ON=False` (module attr) in every kanban-dispatch test class that calls main().
- devin-dispatch `start` systemd-runs the unit BEFORE echoing the task id — a timeout/crash after mkdir leaves a live session recoverable only via the task dir's prompt.txt/meta.json.
- `claim_sort_key` starvation must measure queue-entry time (`action.queued_at`), not `card.updated` — every comms/defer write bumps `updated` and silently resets starvation.
- Write-back guards belong INSIDE the flock'd apply(): re-read the card and verify the exact state this pass set (status + runner/merge_pending) before stamping — the launch/merge window is unlocked and minutes long.
- A non-blocking flock at main() entry (`KANBAN_DISPATCH_RUN_LOCK` override) is enough to serialize manual+timer passes; the loser exits 0 so cron/timer semantics are unchanged.
