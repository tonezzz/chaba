# Dispatch Outcome: ssot-jobs-yaml-lint-at-write-door

## Root Cause
`.husky/pre-commit` already runs `yaml.safe_load` on staged `docs/ssot/.*\.yml$` files, but dispatch worktrees (`dispatch-wt-*`) inherit `core.hooksPath=.husky/_` from the parent repo while `.husky/_` is gitignored and absent in linked worktrees, so pre-commit did not run there. Meanwhile, `scripts/board/merge-sweep.py:merge_strict()` merged dispatch branches into `origin/master` without validating `docs/ssot/jobs/**/*.yml`.

## Changes
- [scripts/board/merge-sweep.py](file:///home/tony/CascadeProjects/dispatch-wt-20261231-205728-2026-12-30-31-saw-three-master/scripts/board/merge-sweep.py): Added `_check_job_yaml_valid(mwt, base_ref)` and called it in `merge_strict()` after `shadow_paths()` and before `git push origin HEAD:<base>`. Any added or modified `docs/ssot/jobs/**/*.yml` (or `.yaml`) that fails `yaml.safe_load()` aborts the merge-sweep push and returns `{"merged": False, "error": "invalid job YAML: ..."}`.

## Verification
- `python3 -m py_compile scripts/board/merge-sweep.py` passed.
- Verified `_check_job_yaml_valid()` on a temporary git repo:
  - `docs/ssot/jobs/test/broken.yml` with `title: foo: bar` (plain-scalar `: `) was rejected (`mapping values are not allowed here`).
  - `docs/ssot/jobs/test/broken.yml` with `title: "foo: bar"` was accepted (`None`).

```yaml
spec_coverage:
  - item: "Job-YAML writes get linted before they land (pre-commit and/or merge/producer gate)"
    status: done
    note: ".husky/pre-commit already lints docs/ssot/.*\\.yml$; added _check_job_yaml_valid() in scripts/board/merge-sweep.py:merge_strict() before push to origin/master."
  - item: "Verify intentionally-broken job YAML is rejected at the door, not at ci-gate"
    status: done
    note: "Verified _check_job_yaml_valid() rejects plain-scalar ': ' in docs/ssot/jobs/test/broken.yml and accepts quoted valid YAML."

lessons:
  - "Linked dispatch worktrees inherit core.hooksPath=.husky/_ from the parent repo, but .husky/_ is gitignored and absent in worktrees — merge-sweep.py is the reliable pre-master gate."
```
