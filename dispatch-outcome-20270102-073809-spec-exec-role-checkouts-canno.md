# Outcome: exec-checkout-generated-output-commit-path

## Decision
**Choose (a) + (c): redirect job writers on non-writer checkouts to gitignored `reports/` (or per-host var dirs), implemented per-job starting with `lesson-qc`.**

- Option (b) (served-side sweeper) is rejected because `served` only exists on `idc03` (`chaba-tony-dell`); `exec` checkouts on `mn01`, `tony-omen`, `con01`, `tony-dell`, etc. cannot commit (`pre-commit` blocks) and cannot push to `served`.
- Option (a) + (c) keeps `exec` checkouts clean without audit noise-declarations or `git-safe-pull.sh` untracked-collision renames.

## What Changed
- `scripts/board/lesson_qc.py`:
  - Added `_checkout_role(root)` to read `<gitdir>/chaba-role`.
  - When `chaba-role` is `exec`, `readonly`, or `job` (and `--jobs-dir` is not explicitly passed), `lesson_qc.py` writes the machine record to `reports/lesson-qc-<date>.yml` (gitignored) instead of `docs/ssot/jobs/kanban/<date>-lesson-qc.yml`.
- `tests/board/test_lesson_qc.py`:
  - Added `test_exec_role_writes_to_reports_dir` verifying that an `exec`-role repo writes `reports/lesson-qc-2027-01-02.yml` and `reports/lesson-qc-2027-01-02.md` without creating `docs/ssot/jobs/kanban/2027-01-02-lesson-qc.yml`.

## How to Verify
```bash
python3 -m pytest tests/board/test_lesson_qc.py -q
```
Result: `6 passed in 0.39s`.

```yaml
spec_coverage:
  - item: "Decide between (a) redirect to gitignored/var, (b) served-side sweeper, (c) per-job fixes"
    status: done
    note: "Selected (a)+(c): redirect non-served writers to gitignored reports/ per-job; (b) rejected as idc03-only."
  - item: "Per-job fix for lesson-qc (docs/ssot/jobs/kanban/*lesson-qc.yml)"
    status: done
    note: "scripts/board/lesson_qc.py gates on <gitdir>/chaba-role; tested in tests/board/test_lesson_qc.py (6 passed)."
  - item: "Remaining writers (opencode promotion-review, assessments/vi-scoreboard/trading-strategy-eval, experiments/*/out|live|reports, generated/nesttools, ssot.health.home.apps.yml)"
    status: not-done
    note: "Only lesson-qc was implemented in this pass; remaining writers need separate per-job fixes."
  - item: "Verify exec checkouts stay clean without audit noise-declarations"
    status: partial
    note: "Verified for lesson-qc via unit test; fleet-wide clean check awaits remaining per-job fixes."

lessons:
  - "In lesson_qc.py, swallowing Exception in _checkout_role hid a missing import subprocess until a unit test exercised the exec-role path."
```
