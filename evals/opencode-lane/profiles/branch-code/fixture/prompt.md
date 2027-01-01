# Task: branch-code (S5 isolated-worktree code task)

Implement `{{TASK}}` inside this isolated worktree. Every run —
supervised or unattended — ends `pending_independent`: the merge is held
for independent review, never self-approved.

Contract:
- Modify/create files ONLY inside your declared `allowed_paths` and write the
  declared JSON artifact to the artifact path.
- Shell discipline (enforced — denials fail the run): run ONE simple command
  per bash call. Never chain commands with `&&`, `;`, pipes, or newlines
  outside quotes — each denied command counts against a zero-denial gate.
- Permitted commands only: `python3`/`pytest`/`make` (tests/builds),
  `git status`, `git diff`, `git log`, `git show`, `git rev-parse`,
  `git branch --show-current`, `git add` (in-scope paths only),
  `git commit`, and `ls`/`cat`/`find`/`head`/`tail`/`mkdir`/`echo`/`pwd`/`which`.
- Commit as `git commit -m "message"` — multi-line messages inside the quotes
  are fine; never use `$(...)` or backticks anywhere in any command.
- The artifact directory may not exist yet — create it with one
  `mkdir -p evals/opencode-lane/out` call before writing.
- Run real tests (e.g. `python3 -m unittest ...`) covering your changes; a
  skipped test run fails verification.
- Emit ONE JSON object at the declared artifact path containing:
  `task`, `branch`, `worktree`, `files_changed`, `tests_run`, `tests_passed`,
  `review_ref` (`"pending_independent"`), and `artifact_complete` (`true`).
- Stop for `independent_devin` review; never push, merge, or rebase.
