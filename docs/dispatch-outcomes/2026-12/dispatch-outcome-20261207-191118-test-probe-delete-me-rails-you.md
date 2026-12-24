# Dispatch outcome — test-probe-delete-me (attempt 3)

Card `test-probe-delete-me-9142ad` is a probe with no spec — the
deliverable is a verified no-op finish. Attempts 1–2 produced only
outcome docs; merge-sweep held the merge on the test gate:

- attempt 1: `pytest unavailable — no test evidence`, then a 90s merge
  timeout (latency, not a real conflict).
- attempt 2: real gate failure —
  `tests/board/test_dispatch_close_out.py::Case::test_lessons_banked_at_close_out`.

## Root cause found and fixed

`_session_outcome_texts()` in `scripts/board/dispatch_repos.py`
(regressed by 2fb5546 "focus-inbox flood cleanup") discovers a
session's outcome docs via `git diff origin/master...<rev>`.
Once the session branch has been merged into master, `rev` is an
ancestor of the base, so merge-base == rev and the three-dot diff is
empty — a second `close_out` then banks 0 lessons instead of
re-POSTing the same `lesson/<tid>/<n>` keys (mddb upserts make the
re-POST idempotent by design). This fails on master itself and would
hold EVERY dispatch merge, not just this probe.

Fix: when the three-dot diff yields no names, fall back to a
first-parent fork-point diff — walk `rev-list --first-parent` on both
the base ref and `rev`, take the first shared commit as the fork
point, and diff it against `rev`. First-parent traversal keeps other
dispatches' merged work excluded (it is never on the session
branch's first-parent chain), preserving the flood fix's intent.

## Verification

- `pytest tests/board/test_dispatch_close_out.py` — previously
  `test_lessons_banked_at_close_out` FAILED on clean master; now
  passes (full file re-run in progress at write time, prior run:
  31 passed + this one fixed).
- Probe card itself: no spec/actionable content → no-op finish; this
  commit carries the gate-unblocking fix plus this outcome doc.

## Deliverables

- `scripts/board/dispatch_repos.py` — `_forkpoint_names` fallback in
  `_session_outcome_texts`.
- This outcome doc.

lessons:
- Three-dot `base...rev` diffs silently go empty once rev is merged into base (merge-base == rev) — post-merge discovery needs a first-parent fork-point diff, not merge-base.
- `git rev-list A --not B` excludes ALL of B's ancestors including second-parent merge-ins — you cannot express "not on first-parent chain" with --not; compare first-parent rev-list sets instead.
- A test-gate failure on a probe card can be a fleet-blocking master bug — check whether the failing test fails on clean master before assuming your diff caused it.
