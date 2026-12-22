# dispatch outcome — port render-board._task_id_for prefix-extension to merge-sweep

Card: merge-sweep-tid-truncation-strands-cards
Run: 20261207-121341-port-render-board-task-id-for- (mn01)
Result: **no-op — already fixed upstream.**

## What was found

The spec was already fully implemented on `origin/master` by the earlier
same-day dispatch (commit `d3950ca230e`, "merge-sweep: extend
comms-truncated task ids to the full run id", 2026-12-07 11:27, card
comms line at 11:27 reports the same). This run's worktree HEAD ==
`origin/master` (`6b25a32aee7`) with zero commits ahead — the card was
re-dispatched at 12:12 before merge-sweep drained it.

Verified each spec element against the landed code:

- `scripts/board/merge-sweep.py` `_comms_task_id` (lines ~1406-1429):
  collects candidate `devin-task-<id>` tids from comms newest-first,
  deduped, takes the newest, extends with the longest same-run variant
  that `startswith()` it. Docstring cites the OPS-1898 truncation case
  and the never-prefix-match invariant — render-board parity.
- `task_id_for` calls `_comms_task_id` (line ~1445) in place of the old
  first-match scan.
- `main()`'s inline `by_tid` comms scan (line ~2206) now shares the same
  `_comms_task_id` helper — no duplicated inline regex scan remains.
- `tests/board/test_merge_sweep.py` carries both regression tests:
  `test_task_id_extends_comms_truncated_tid` (truncated newest mention
  extends to the full id on the 'started' line) and
  `test_task_id_truncated_tid_does_not_cross_attempts` (a truncated
  newest mention never borrows an older attempt's longer id).

## Verification

- `python3 -m unittest tests.board.test_merge_sweep` — 56/56 pass,
  including both new regression tests.
- `git merge-base --is-ancestor d3950ca230e HEAD` — fix is in this
  worktree's history; `git rev-list --count origin/master..HEAD` = 0.
- Card comms confirm the 11:27 devin run reported FIXED in d3950ca230e
  and the 12:12 claim is this (duplicate) dispatch.

## Deliverable

Only this outcome doc is committed on the dispatch branch — the code
change itself is already merged. A `no-op:` comms marker was posted to
the card per the zero-commit gate contract.

## How to verify

```
git log --oneline origin/master -- scripts/board/merge-sweep.py | head -3
# expect d3950ca230e at top
grep -n "_comms_task_id" scripts/board/merge-sweep.py
python3 -m unittest tests.board.test_merge_sweep -v | tail -5
```

lessons:
- A card re-dispatched while its fix sits unmerged-but-on-master still
  lands as a clean no-op: check `git merge-base --is-ancestor <fix-commit>
  HEAD` and card comms before touching code — this was attempt 2 of the
  same card.
- The dispatch worktree HEAD can equal origin/master exactly (0 ahead /
  0 behind) when the branch was created after the fix merged — the
  zero-commit gate then needs the `no-op:` comms marker, not a diff.
