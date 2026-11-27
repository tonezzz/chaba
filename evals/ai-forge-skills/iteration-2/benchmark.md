# Skill Benchmark: ai-forge-skills (held-out iteration)

**Model**: `opencode/big-pickle` (inline)
**Date**: 2026-11-27
**Evals**: 4, 5, 6 (3 runs each, with_skill only)

## Summary

| Metric | With skill | Baseline | Delta |
|--------|------------|----------|-------|
| Pass Rate | 100% ± 0% (9/9 runs) | not run | n/a (baseline skipped) |
| Time | 0.0s ± 0.0s (placeholder) | not run | n/a (not instrumented) |
| Tokens | 0 ± 0 (placeholder) | not run | n/a (not instrumented) |

Passed expectations by eval: eval-4 8/8, eval-5 9/9, eval-6 9/9 — 26 total
across nine runs. Zero fixture mutations.

## Notes

- Held-out iteration: evals 4–6 use fixtures and prompts not present in
  iteration 1.
- Eval-4 confirms `ansible-lint` reports 0 failures while the CoP-only issues
  exist; eval-6 tests the intentional-test-credential exception.
- Baseline runs were skipped per ocb-efficiency rule 6; these results are not
  evidence any skill beats the current surface.
- All nine repetitions (three per eval) used the same reasoning and identical
  outputs; they cannot estimate variance.
- Duration and token metrics were not instrumented; zeros in `benchmark.json`
  are placeholders, not measurements.
- No fixture or repository file was modified during any run.
- Static review: `/tmp/opencode/ai-forge-skills-iteration2-review.html`.
