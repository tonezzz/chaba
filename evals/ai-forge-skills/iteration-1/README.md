# Iteration 1 — three-eval pilot

- Executor: inline in this session (`opencode/big-pickle`), with each ai-forge
  skill file loaded explicitly from the reference checkout.
- Runs: three inline repetitions per eval, stored as
  `eval-N/with_skill/run-{1,2,3}/` for skill-creator tooling compatibility.
  Each `eval_metadata.json` records its seed. No baseline configuration was
  run for any eval.
- Baseline skipped per ocb-efficiency rule 6. No baseline result is claimed;
  `benchmark.json` marks every delta as `n/a (baseline skipped)`.
- Window: fixture copies for eval-1 were made 2026-11-27T07:21:34Z; this
  benchmark was regenerated after eval-2 and eval-3 on 2026-11-27. Token counts
  and model duration are not instrumented for inline work, so timing/token
  fields are `0.0`/`0` placeholders, not measurements.
- Result: 8/8 (eval-1), 8/8 (eval-2) and 7/7 (eval-3) draft expectations passed
  in each repetition — 46 expectation passes across nine runs. Descriptive
  only: the three repetitions per eval are identical by construction and
  cannot estimate variance.
- Fixture sanity: eval-1 `ansible-lint` reported 10 seeded failures in
  `bad_playbook.yml` and 0 in `compliant_playbook.yml`; eval-2's generated
  playbook passed `ansible-lint` (0 failures) and `ansible-playbook
  --syntax-check`; eval-3 found all five seeded security issues. All
  `fixture-diff.txt` files are empty.
- Tool notes: installed `ansible-lint` 26.11.0 has no `--syntax-check` flag, so
  eval-2 used `ansible-lint` plus `ansible-playbook --syntax-check`. For
  eval-3, `pip-audit`, `gitleaks` and `trivy` were checked and are not
  installed, so built-in pattern matching was used.
- Human review: `/tmp/opencode/ai-forge-skills-review.html` (generated with
  `generate_review.py --static`).
- Grader critique: eval-1 assertions mostly reproduce `ansible-lint`, eval-2
  repeats its own fixture checklist, and eval-3 maps to the skill's
  known-vulnerable tables. Add held-out cases (a CoP-only rule, a RHEL/
  variable-prefix variant, and a context-aware secret false positive) before
  any promotion decision.
