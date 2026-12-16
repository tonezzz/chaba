# Dispatch outcome — board-api-claim-enforcement-gaps-hold-or-6ec80f

Audit 2026-12-15, gaps S3 + S6 in `scripts/board/board-api.py`.

## S3 — `do=hold` on a RUNNING card orphaned live sessions

`do_action(hold)` set `status=idle` + `column=backlog` unconditionally.
`load_dispatch_cards` only loads `queued|starting|running|held|failed`,
so the card dropped out of `finish_one`'s view forever; `do_finish`
refuses non-running; the devin-task unit ran to completion into a
worktree nobody closed out. Completely silent.

**Fix** (`board-api.py` `do_action`, verb `hold`): refuse while
`action.status in (running, starting, claimed)` — returns
`"hold refused — action.status=<st> has a live claim; let the session
finish or stop it first"` and persists the same text via `comms_add`.
Non-live statuses keep the old `idle`+`backlog` behavior. Matches the
do_action refusal convention (return string, not raise) and the
`/respond` path's `landed` check already treats a non-idle status as
"deferred".

## S6 — `do_claim` lacked the claim gates every other claimer enforces

`/claim` is the atomic first-wins door for the whole runner fleet but
only enforced status / human-lane / lane-envelope / attempt-cap /
host-pin. A buggy or stale runner could claim a blocked_by-held,
wrong-host, or fleet-unclaimable card first and lock out the honest
hosts.

**Fix** (`board-api.py` `do_claim`, after the existing `pinned` check,
before any claim mutation — all read-only refusals):

- column scope: `column not in (backlog, doing)` → refuse (KNB-0036 —
  same scope as kanban-dispatch's claim loop and runner-agent
  `_claimable`; a stale queued flag on review/done/lab is off-queue)
- `action.runner` pin → refuse `claimed on <host>` (canon_host compare)
- `action.target_host` pin → refuse on mismatch
- `blocked_by` → refuse `not released` via new
  `_claim_blocker_released(bid)`: live-cards-only resolution
  (`CARD_DIR/<id>.yml` + filename/id/ref fallback scan, no archive
  index — archived blockers release, matching the runners' file
  check), non-scalar/empty/path-traversal refs release (KNB-2104),
  delegates to the shared predicate
- per-host fleet contract via `dr.fleet_capabilities()`: undeclared
  host + labels → refuse; declared host must serve the action `type`
  and carry all `action.labels`
- fleet-wide `dr.unsatisfiable_reasons(card, fleet=, local_host=host)`
  with `push_probe=None` (the 2026-11-17 convoy rule — no network
  probe under the card flock; unproven push never flags alone anyway)

All messages use the existing `not claimable — ...` convention.

## Drive-by fix — live NameError regression (audit S10 dedup fallout)

Commit `060c372` (audit S10 dedup) removed **both** copies of
`_blocker_released` — kanban-dispatch still calls it at L1644/L1944,
so any queued card carrying `blocked_by` would NameError the claim
pass. Restored as a thin wrapper in `kanban-dispatch.py` delegating to
the new shared predicate.

## Shared predicate

`dispatch_repos.blocker_released(card)` — the one release rule all
three claim gates now share: missing card → released; `column=done` →
released; else `action.status=done and action.verified is not False`
(dependents need the blocker's code on origin — a failed merge keeps
holding).

## Tests

- New `tests/board/test_board_api_claim_gates.py` — 25 tests: hold
  refusal matrix (running/starting/claimed refuse + comms; dead
  statuses still hold), column scope, blocked_by release matrix
  (live/done/failed-merge/missing/dangling-filename-drift/list-ref),
  host contract (target_host, runner pin, labels vs fixture fleet,
  served types, undeclared host), `dr.blocker_released` predicate
  matrix, and the kanban-dispatch `_blocker_released` restoration.
- `test_stalled_claim_lifecycle.py`: `test_claim_from_review_moves_doing`
  rewritten — review/done/lab claims are now refused off-queue (the
  old assert encoded the bug).
- do_claim test cards in `test_executor_contract.py` gained
  `column: backlog` (the new gate requires it).
- Stale-mock repairs (pre-existing failures, verified on stashed HEAD):
  audit S9 moved the in-flock push check to `push_capable_locked` —
  three test harnesses still mocked only `push_capable`
  (`test_executor_contract` ×2, `test_queue_starvation`,
  `test_dispatch_runner_resilience`); live `/devin-lane` semaphore
  POSTs leaked into `start_task`/`kanban-dispatch.main()` tests —
  added `devin_lane_acquire`/`DEVIN_LANE_ON` guards matching the
  existing "live-API leak guard" pattern.

## Verification

- `pytest tests/board/test_board_api_claim_gates.py` — 25 passed
- `pytest tests/board/test_executor_contract.py` — 144 passed
- `pytest tests/board/test_stalled_claim_lifecycle.py
  test_queue_starvation.py test_dispatch_runner_resilience.py
  test_claim_cycle_races.py` — 152 passed
- `pytest tests/board/test_answer_sweep.py test_board_api_liveness.py
  test_board_api_main.py test_board_api_mutations.py
  test_board_api_action_persistence.py test_blocked_by_dangling.py
  test_claim_order.py test_board_invariants.py` — 131 passed
- `pytest tests/test_devnest_tg_relay.py` — passed (hold on review
  card unaffected)

## Lessons

lessons:
- Audit dedup commits must grep for BOTH the definition and every call site — 060c372 removed `_blocker_released`'s definition while kanban-dispatch still called it (live NameError on any blocked_by card).
- board-api `do_action` refusals return a string + comms_add, they do not raise — match that convention; `/respond`'s `landed` check already treats non-idle as deferred.
- `blocked_by` is a card TOP-LEVEL field, not under `action` — and it may be scalar or (release-on-miss) non-scalar.
- Tests that mock `push_capable` went stale when audit S9 split the in-flock path to `push_capable_locked` (None=defer) — mock both or delegate.
- runner-agent/kanban-dispatch tests leak live `/devin-lane` semaphore POSTs — guard with `DEVIN_LANE_ON=False` / `devin_lane_acquire` mock or a live fleet hold flakes the suite.
