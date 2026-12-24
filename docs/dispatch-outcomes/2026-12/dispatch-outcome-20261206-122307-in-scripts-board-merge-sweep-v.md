# dispatch-outcome — merge-sweep-zero-commit-gate-v2

Card: `merge-sweep-zero-commit-gate-v2` — merge-sweep verified gate:
require a non-empty diff vs dispatch base OR an explicit `no-op:
<reason>` marker in card comms; zero-commit + no marker = gate failure
with retry hint, not silent review-strand. Pytest coverage added.

## What changed

- `scripts/board/merge-sweep.py`
  - New `noop_reason(card)`: scans card comms newest-first for a
    line-opening `no-op: <reason>` marker (case-insensitive, allows
    markdown `-`/`*`/`>`/`#` prefixes, requires a non-empty reason),
    bounded by the latest `started devin-task-` comms line so a prior
    attempt's marker can't excuse a later empty run.
  - `verify_gate()`: when `produced_work` proves the delivery empty
    (`ok_b is False` — head == base tip, old base commit, or empty
    diff), a declared no-op now satisfies gate (b); the remaining
    checks still apply — nonzero/missing exit evidence holds or fails
    exactly as before, `auto_done_when` still gates. `ok_b is None`
    (can't reconstruct the diff) is deliberately NOT rescued.
  - The `zero_commit` failure `why` now carries an explicit retry
    hint ("land a deliverable, or post 'no-op: <reason>' ..."), which
    propagates to `action.last_failure` → RETRY_RAILS for the next
    session and to the card comms note via `fail_attempt`.
- `scripts/board/dispatch_task.py` — TASK_RAILS (single source for
  both dispatch lanes) now tells sessions upfront that a
  line-opening `no-op: <reason>` comms entry is the gate's accepted
  no-work deliverable.
- `tests/board/test_merge_sweep.py` — 6 new cases covering: marker
  verifies + auto-closes an empty session; stale-attempt marker does
  not excuse the current run; mid-line `no-op:` quotes never
  self-match (the gate's own retry-hint shape); marker does not
  excuse a nonzero unit exit; retry hint lands in last_failure +
  comms; marker grammar shapes.
- `docs/ssot/jobs/board/2026-12-06-merge-sweep-zero-commit-noop-gate.yml`
  — job trail.

## Result

Legit empty dispatches (spec already satisfied, investigation found
nothing to change) can now declare `no-op: <reason>` and verify
instead of burning the attempt cap; undeclared empty finishes still
fail the gate, requeue/fail honestly, and teach the next attempt the
escape hatch. Evidence pattern: the 2026-12-05/06 'no delivered work
— nothing committed' comms events (kkmac-ollama-04017-upgrade,
dispatch-zero-commit-sessions-epidemic, audit-dev-kanban-cms-report).

## Verify

```
/tmp/ptv/bin/python -m pytest tests/board/test_merge_sweep.py -q
# 54 passed (48 baseline + 6 new)
/tmp/ptv/bin/python -m pytest tests/board/test_build_task_regressions.py \
    tests/board/test_kanban_dispatch_rails.py -q   # 13 passed
```

Adjacent sweep: test_worktree_gc + test_stalled_claim_lifecycle +
test_runner_agent_primer + test_dispatch_close_out → 117 passed, 8
failed — all 8 are `test_dispatch_close_out` cases failing on
'pytest unavailable — no test evidence' (system python3 has no
pytest on this host; `dr.close_out`'s test gate fail-closes).
Confirmed identical on the pristine tree via `git stash` —
environmental, unrelated.

## Notes for reviewers

- The marker is line-anchored on purpose: merge-sweep's own failure
  notes quote `'no-op: <reason>'` mid-sentence inside the retry hint
  and must never satisfy the gate they describe.
- A no-op session that is actually *blocked* should still raise a
  board request: verified + open request holds in review
  (`close_hold_reason`), so the card surfaces for the human instead
  of auto-closing.

lessons:
- runner_for resolves the host from the 'started devin-task-<id> on
  <host>' comms line — test fixtures that add that line must use
  ms.HOST or the probe goes remote and the card strands as
  session_gone.
- The chaba-pytest-suite venv (~/.venvs/chaba-pytest) does not exist
  on tony-macbook; /tmp/ptv/bin/python -m pytest works for board
  tests, but dr.close_out's inner test gate shells to system
  python3 -m pytest and fail-closes — 8 test_dispatch_close_out
  failures here are environmental, not regressions.
