# Dispatch Outcome: kk-mac-route-creation-queue-race-stale-executor

## Summary

Fixed the `POST /card` -> `POST /card-set` stale-executor race observed on OPS-3914 (`oc-canary-litellm-spend-20270101`) by implementing candidate fix (b) in `scripts/board/board-api.py`: when `do_card_set` modifies `task_class` or `lane` without an explicit `executor` in the `set` payload, it now re-validates the existing `executor`/`task_class` pair (`kk_mac_local` against `KK_MAC_TASK_CLASSES`, `claude` against `CLAUDE_TASK_CLASSES`, `hermes` against `HERMES_TASK_CLASSES`) and clears a now-inconsistent `executor` (and `executor_source`) stamp.

## Changes

- `scripts/board/board-api.py` (`do_card_set`): Added executor/task_class pair re-validation when `task_class` or `lane` is edited without `executor` in `set`, clearing stale `executor` and `executor_source` and logging the clear in `changed`.
- `tests/board/test_card_set_task_class.py`: Added `test_task_class_edit_clears_inconsistent_kk_mac_executor` covering the OPS-3914 sequence (`kk_mac_local` + `summary` followed by `/card-set` `task_class=report_triage`, `lane=free_lane`).

## Verification

- `pytest tests/board/test_card_set_task_class.py` — 8 passed in 0.60s.

```yaml
spec_coverage:
  - item: "Fix stale executor stamp when /card-set lands task_class/lane after /card create auto-routed kk_mac_local (candidate b)"
    status: done
    note: "scripts/board/board-api.py do_card_set re-validates executor/task_class pair and clears inconsistent executor"
  - item: "Regression test for OPS-3914 sequence"
    status: done
    note: "tests/board/test_card_set_task_class.py::test_task_class_edit_clears_inconsistent_kk_mac_executor (8 passed)"
```

lessons:
- Candidate (b) (re-validating executor/task_class on `/card-set`) preserves OPS-2688 auto-queue-at-create while preventing stale `kk_mac_local` pins from hard-sticking cards.
