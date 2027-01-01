# Dispatch Outcome: board-api-priority-edit-door

## Summary
no-op: Priority editing in `do_card_set` (`scripts/board/board-api.py`) is already implemented upstream. `priority` is admitted in `meta_keys`, validated against `PRIORITIES` (`high|medium|low`), and documented in the `do_card_set` docstring. Existing board-api tests (`tests/board/test_card_set_*.py`, `tests/board/test_board_api_action_persistence.py`) pass (38 passed in 7.25s).

## Verification
- `pytest tests/board/test_card_set_*.py tests/board/test_board_api_action_persistence.py -q` -> 38 passed.

spec_coverage:
  - item: "Extend do_card_set admitted set with priority (validate against PRIORITIES high|medium|low)"
    status: done
    note: "Already implemented in scripts/board/board-api.py (lines 5610-5662)"
  - item: "Update /card-set docstring + ssot.board-api door docs"
    status: done
    note: "do_card_set docstring already documents priority; no ssot.board-api file exists in docs/ssot/"

lessons: []
