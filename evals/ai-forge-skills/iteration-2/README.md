# Iteration 2 — held-out cases

- Executor: inline in this session (`opencode/big-pickle`), with each relevant
  ai-forge skill file loaded explicitly from the reference checkout.
- Held-out cases: eval-4 (`ansible-cop-review` on CoP-only rules), eval-5
  (`write-content` on RHEL/dnf with role-prefixed variables), and eval-6
  (`security-scan` with an intentional test-credential exception). None of
  these fixtures or prompts appeared in iteration 1.
- Runs: three inline repetitions per eval, stored as
  `eval-N/with_skill/run-{1,2,3}/` for skill-creator tooling compatibility.
  Each `eval_metadata.json` records its seed. No baseline configuration was
  run for any eval.
- Result: 8/8, 9/9 and 9/9 draft expectations passed — 26 passes across nine
  runs, zero fixture mutations. Descriptive only: repetitions are identical
  by construction and cannot estimate variance.
- Fixture sanity: eval-4 `ansible-lint` reports 0 failures on the role YAML
  while three CoP violations exist, confirming the case is CoP-only; eval-5
  generated task file passes `ansible-lint` (0 failures); eval-6 finds all
  three security issues and suppresses the marked test credential and clean
  control. All `fixture-diff.txt` files are empty.
- Tool notes: `pip-audit`, `gitleaks` and `trivy` remain unavailable, so eval-6
  used built-in pattern matching. Installed `ansible-lint` 26.11.0 has no
  `--syntax-check` flag.
- Missing capability: `ada-control` was removed from the tool catalog during
  this iteration; it was not used. Card updates use `mcp-debug` as before.
- Human review: `/tmp/opencode/ai-forge-skills-iteration2-review.html`
  (generated with `generate_review.py --static`).
- Grader: each case now discriminates better than its iteration-1 counterpart,
  but still needs a baseline and one more adversarial case before promotion
  (clean-role control for eval-4, trust-order choice for eval-5, unmarked
  context-sensitive secret for eval-6).
