# Iteration 1 — eval-1 pilot

- Executor: inline in this session (`opencode/big-pickle`), with the ai-forge
  `ansible-cop-review` skill file loaded explicitly from the reference checkout.
- Runs: 3 inline repetitions, stored as `eval-1/with_skill/run-{1,2,3}/` for
  skill-creator tooling compatibility. Each `eval_metadata.json` records its
  seed. No baseline configuration was run.
- Baseline skipped per ocb-efficiency rule 6. No baseline result is claimed;
  `benchmark.json` marks every delta as `n/a (baseline skipped)`.
- Window: began 2026-11-27T07:21:34Z when the fixture copies were made;
  benchmark generated 2026-11-27T07:23:16Z. Token counts and model duration are
  not instrumented for inline work, so timing/token fields are `0.0`/`0`
  placeholders, not measurements.
- Result: 8/8 draft expectations passed in each repetition (descriptive only).
  The three outputs are identical by construction: these repetitions cannot
  estimate variance and must not be read as independent samples.
- Fixture sanity: `ansible-lint` reported 10 seeded failures in
  `bad_playbook.yml` and 0 in `compliant_playbook.yml`; all `fixture-diff.txt`
  files are empty.
- Human review: `/tmp/opencode/ai-forge-skills-eval1-review.html`
  (generated with `generate_review.py --static`).
- Grader critique: the assertions mostly reproduce `ansible-lint`, so they do
  not yet isolate the skill's unique CoP guidance. Add a CoP-only case before
  any promotion decision.
