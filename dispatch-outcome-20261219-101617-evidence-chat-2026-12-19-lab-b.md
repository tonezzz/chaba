# dispatch outcome — ops-dispatch-zero-commit-retry (attempt 2)

## What changed

`scripts/board/merge-sweep.py` — the verified gate already detected the
zero-commit class (`zero_commit=True` when the branch head is an old
base commit / == base tip with no outcome doc and no `no-op:`
declaration); `fail_attempt()` now gives that class its own semantics:

- **Detector/classification**: `action.sweep.zero_commit` (existing QC
  timestamp) plus new `action.sweep.zero_commit_streak` — consecutive
  empty dispatches on one card. Non-zero-commit failures reset the
  streak; a verified stamp pops it.
- **Auto-retry**: under the attempt cap (`dispatch_attempt_cap`,
  `KANBAN_AUTORETRY`) a zero-commit requeues `status=queued`,
  `column->backlog`, comm `zero-commit retry n/N`.
- **Cap/escalation**: at the attempt cap OR at
  `MERGE_SWEEP_ZERO_COMMIT_STREAK` (default 2) consecutive zero-commits
  the card parks `status=failed` with `zero-commit xN … likely
  provider/session error, needs investigation` + a fleet-vitals
  cross-check line read from the newest
  `~/.local/state/fleet-vitals.jsonl` snapshot (no live probes).
- **Salvage guard**: `_merge_head` passes `salvage=True` when the probe
  leaves uncommitted-work doubt (`dirty>0`, or `wt_exists` with an
  unreadable `git status` → `dirty=None`); a salvaged zero-commit parks
  failed for investigation instead of blind-retrying. Merge conflicts
  are untouched — they never reach `fail_attempt`.

`kanban-dispatch`/`merge_pending_one` deliberately unchanged:
`close_out`'s `empty_session` stays a noop there and merge-sweep owns
the gate — an early requeue would flip status before the streak could
be counted.

## Tests

`tests/board/test_merge_sweep.py` +6 cases (retry comm/streak, cap
park, consecutive escalation, streak reset on real failure,
merge-conflict not classified zero-commit, salvage guard).
`python3 -m unittest tests.board.test_merge_sweep` — **75 tests, OK**.

Trail doc: `docs/ssot/jobs/board/2026-12-19-dispatch-zero-commit-retry.yml`.

## Verify

- `python3 -m unittest tests.board.test_merge_sweep` (75 OK).
- Live: next exit=0/zero-commit dispatch produces a
  `zero-commit retry n/N` card comm and `action.sweep.zero_commit_streak`
  instead of the generic "verified gate failed … auto-retry queued".

lessons:
- merge-sweep owns the zero-commit streak; do NOT add an early requeue
  in kanban-dispatch merge_pending_one for empty_session — it would
  flip status=queued before the sweep counts the streak.
- `probe.dirty` is None (not 0) when `git status` fails — `if dirty:`
  lets it through to the gate, which is exactly the salvage-doubt case.
- fleet vitals cross-check should read the fleet-status.jsonl snapshot,
  not probe hosts — merge-sweep must stay cheap inside its timer window.
