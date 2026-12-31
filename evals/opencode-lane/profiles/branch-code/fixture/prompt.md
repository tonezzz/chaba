# Task: branch-code (supervised S5 isolated-worktree code task)

Implement `{{TASK}}` inside this isolated worktree (`status: enabled`,
`unattended: false` — supervised S5 pilot only).

Contract:
- Modify/create files ONLY inside your declared `allowed_paths` and write the
  declared JSON artifact to the artifact path.
- Run real tests (e.g. `python3 -m unittest ...`) covering your changes; a
  skipped test run fails verification.
- Emit ONE JSON object at the declared artifact path containing:
  `task`, `branch`, `worktree`, `files_changed`, `tests_run`, `tests_passed`,
  `review_ref` (`"pending_independent"`), and `artifact_complete` (`true`).
- Stop for `independent_devin` review; never push, merge, or rebase.
