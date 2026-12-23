# Dispatch outcome — assessment-job-writes-ssot-dev-system-as-8d00e7

## What was found

The card hypothesized a scheduled dev-system assessment job on tony-macbook
writing into `chaba-wt-*` worktrees. Live verification on tony-macbook
(`systemctl --user list-timers --all`, `list-unit-files`, `crontab -l`,
grep of `~/.config/systemd/user` + `~/.local/bin` + dispatch dirs) found **no
such timer or cron entry**. The actual writer is the armed `.husky/pre-commit`
gate in every chaba checkout:

- `.husky/pre-commit` runs `node scripts/ssot-optimize.mjs --staged` on every
  commit.
- `ssot-optimize.mjs` `runDevSystemCheck()` calls
  `python3 scripts/dev-system-assess.py --metrics-only`.
- `dev-system-assess.py --metrics-only` is documented as "do not overwrite
  SSOT", but `build_assessment()` still executed `save_ssot()` whenever any
  metric changed — and branch/worktree/untracked counts almost always differ
  inside a dispatch worktree, so every commit re-dirtied
  `docs/ssot/ssot.dev-system.assessment.yml` mid-commit.

Dispatch transcripts on tony-macbook show exactly this pattern (file modified
right after session commits). This matches the known-pitfalls note that the
file is "harness noise" defeating worktree-remove's clean-tree guard.

## What changed (commit `6c9839f5b12` on `dispatch/20261201-193109-observed-2026-12-01-on-tony-ma`)

- `scripts/dev-system-assess.py`
  - `--metrics-only` now genuinely skips the SSOT write
    (`write_ssot = not check_only and not metrics_only`). Reports
    (`reports/DEV_SYSTEM_ASSESSMENT.{json,md}`) are still produced for
    `ssot-optimize.mjs` to consume — no caller changes needed.
  - Added `is_linked_worktree()` (`git rev-parse --absolute-git-dir` vs
    `--git-common-dir`): a bare `dev-system-assess.py` run inside ANY linked
    worktree (`dispatch-wt-*`, `chaba-wt-*`, eval shadow worktrees) logs
    `skipping SSOT write inside a linked worktree` to stderr and leaves the
    SSOT file untouched. Generated assessment output can now only land in a
    main checkout.
- `tests/test_dev_system_assess.py` — 3 tests covering metrics-only purity,
  linked-worktree skip, and canonical-write behavior.
- `docs/ssot/jobs/infrastructure/2026-12-01-dev-system-assess-worktree-writes.yml`
  — job trail with root cause, changes, verification, rollback.

## Verification

- `python3 -m pytest tests/test_dev_system_assess.py -q` → 3 passed.
- Live in this dispatch worktree (itself a linked worktree):
  `python3 scripts/dev-system-assess.py --metrics-only` and bare
  `python3 scripts/dev-system-assess.py` both left
  `docs/ssot/ssot.dev-system.assessment.yml` untouched.
- End-to-end proof: this session's own `git commit` ran the armed
  `.husky/pre-commit` → `ssot-optimize --staged` → `dev-system-assess
  --metrics-only` chain and the worktree stayed clean
  (`git status` empty after commit — previously this exact path produced the
  stray diff).

## Notes for the closer

- No push performed (dispatch default); branch is ready for merge-sweep.
- Existing worktrees created before this lands still carry the old script
  until they rebase/pull — residual dirties there are expected to stop once
  branches pick up `6c9839f5b12`.
- The bare-run linked-worktree guard means if a *scheduled* job is ever found
  running the script inside a worktree, it will warn on stderr instead of
  dirtying — check job logs if the canonical assessment ever looks stale.

lessons:
- `--metrics-only` flags that are documented but not honored are worse than no flag — the pre-commit ssot-optimize gate runs `dev-system-assess --metrics-only` on EVERY armed-checkout commit, turning a nightly assessment into per-commit worktree churn fleet-wide.
- When a generated file keeps re-dirtying worktrees, check `.husky/pre-commit` and `ssot-optimize.mjs` before hunting for a timer — the "scheduled job on tony-macbook" hypothesis was wrong; the writer was the commit hook itself.
- `git rev-parse --absolute-git-dir` vs `--git-common-dir` is a reliable linked-worktree test (they differ only in `git worktree` checkouts) — better than matching directory names like `chaba-wt-*`/`dispatch-wt-*`.
- Dispatch transcripts under `~/.local/share/devin-dispatch/tasks/*/transcript.json` are gold for root-causing "mystery" file mutations — prior sessions literally narrate the file changing mid-commit.
