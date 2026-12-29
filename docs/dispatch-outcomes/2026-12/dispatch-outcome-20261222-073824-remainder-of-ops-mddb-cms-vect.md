# Dispatch outcome — ops-mddb-cms-vector-search-latency-recall-20261222-spec-gap (attempt 2)

## Summary

The spec-gap remainder's only "uncovered item" was a phantom: the
parent card's `note:` was truncated mid-word at capture —
`scripts/board/board-api.py` `do_create` caps `note` at 500 chars
(`note[:500]`), and dispatch task text falls back to `title+note`
when `spec` is absent, so the cut note WAS a cut spec. The full text
is unrecoverable (first card commit `7e76287907f` already stores the
truncated form; live `/cards` returns the same; no `spec:`/`help:`
field was sent). Both visible spec items — the :11027 latency
breakdown and oversample=10 recall verification — were already
done+verified by dispatch 20261222-065946 (merged c3c29030, job trail
`docs/ssot/jobs/mddb/2026-12-22-11027-vector-search-latency-oversample.yml`);
the concrete follow-up (embed pool degraded to one upstream) is card
MEM-2965, already remediated by sibling dispatch 20261222-071108.

Rather than re-declare the phantom not-done (which re-cards forever —
this is attempt 2 after attempt 1 produced zero commits), this session
delivered the durable fix for the root cause and documented the
remainder resolution:

- `scripts/board/board-api.py` `do_create`: notes >500 chars now
  store `note[:497] + "..."` (visible marker in YAML/UI/dispatch
  prompt) plus a chaba comms warning —
  `note truncated at 500 chars (N dropped) — long spec/
  done-conditions text belongs in spec:`. Matches the codebase's own
  "over-cap is a loud 400, never silent truncation" rule for lesson
  bodies (card lesson-body-max-20000-silent-truncation-190549).
- `tests/board/test_executor_contract.py`:
  `test_create_note_truncation_is_visible` — marker, warning text,
  and short-note passthrough.
- Trail doc:
  `docs/ssot/jobs/kanban/2026-12-22-card-note-truncation-spec-gap.yml`.
- Board request raised on the spec-gap card asking Tony to confirm
  the truncated note held no done-conditions beyond the two title
  asks (recommended: none — both title asks verified done).

## spec_coverage

spec_coverage:
  - item: "(possible unseen done-conditions — card note truncated at capture)"
    status: done
    note: "unrecoverable by construction — board-api do_create caps note at 500 chars (confirmed at scripts/board/board-api.py:4575, applied at capture commit 7e76287907f; live /cards identical). Both visible items verified done by dispatch 20261222-065946 + parent closed verified; root cause fixed this branch (visible '...' marker + comms warning); Tony confirmation request raised on the card"

## Files changed

- `scripts/board/board-api.py` — do_create note truncation now visible
- `tests/board/test_executor_contract.py` — truncation test
- `docs/ssot/jobs/kanban/2026-12-22-card-note-truncation-spec-gap.yml` — trail (new)
- `dispatch-outcome-20261222-073824-remainder-of-ops-mddb-cms-vect.md` — this doc

## How to verify

- `python3 -m pytest tests/board/test_executor_contract.py::BoardApiContractTest` → 16 passed
- `git show` this branch — 4 files: board-api.py, test file, trail doc, outcome doc
- Post-deploy: `POST /card {"title":"t","note":"<600 chars>"}` → saved note ends `...`, comms carries the truncation warning. Deploy path: merge → idc03 served-checkout repo-sync → board-api restart (not done by this dispatch).

lessons:
  - "board-api do_create caps card note at 500 chars SILENTLY (note[:500]) — and dispatch_task.build_task_text falls back to title+note when spec is absent, so note-only ops cards lose spec text mid-word at capture; the fix marks the cut ('...') + warns on comms. Spec-length text belongs in spec: (12k cap)."
  - "A spec-gap remainder whose only item is 'unseen truncated text' is a phantom — verify the visible items, fix the capture-side root cause, declare done-with-note, and raise a one-click board request for human confirmation instead of looping not-done re-cards."
  - "board-api /card-set does NOT admit note — do_create is the only write path for card notes, so create-time handling covers every case."
  - "tests/board/test_executor_contract.py::BoardApiContractTest loads board-api.py as a module with CARD_DIR=tempdir — the cheap harness for do_create contract tests; test_ref_allocation.py has a pre-existing failure on clean tree (ref seq state), unrelated to board-api edits."
