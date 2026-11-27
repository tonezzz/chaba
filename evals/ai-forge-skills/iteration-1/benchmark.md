# Skill Benchmark: ai-forge-skills

**Model**: `opencode/big-pickle` (inline)
**Date**: 2026-11-27
**Evals**: 1, 2, 3 (3 runs each, with_skill only)

## Summary

| Metric | With skill | Baseline | Delta |
|--------|------------|----------|-------|
| Pass Rate | 100% ± 0% (9/9 runs) | not run | n/a (baseline skipped) |
| Time | 0.0s ± 0.0s (placeholder) | not run | n/a (not instrumented) |
| Tokens | 0 ± 0 (placeholder) | not run | n/a (not instrumented) |

Passed expectations by eval: eval-1 8/8, eval-2 8/8, eval-3 7/7 — 46 total
across nine runs. Zero fixture mutations.

## Notes

- Baseline runs were skipped per ocb-efficiency rule 6; these results are not
  evidence any skill beats the current surface.
- All nine repetitions (three per eval) used the same reasoning and identical
  outputs; they cannot estimate variance.
- Duration and token metrics were not instrumented; zeros in `benchmark.json`
  are placeholders, not measurements.
- Eval-1 assertions mostly reproduce `ansible-lint`; eval-2 repeats its own
  fixture checklist; eval-3 maps to the skill's known-vulnerable tables. Add
  held-out cases before any promotion decision.
- No fixture or repository file was modified during any run.
- Static review: `/tmp/opencode/ai-forge-skills-review.html`.
