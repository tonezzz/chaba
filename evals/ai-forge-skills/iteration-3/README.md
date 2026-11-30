# Iteration 3 — instrumented baseline comparison

- 18 CLI runs (3 seeds × 2 configurations × 3 held-out evals), all completed with no fixture mutations.
- Objective assertions: baseline 62/78 passed; with_skill 65/78 passed.
- Mean tokens per run, summed across the three evals: baseline 151413, with_skill 159356.
- Mean wall time per run, summed across the three evals: baseline 342.6s, with_skill 344.0s.
- Skill helps most on eval-4 (CoP template rules); it does not help on eval-6, where the narrower skill
  workflow misses the GitHub Actions finding that some baseline runs found.
- Promotion gate: do not promote as a general-purpose pack. Keep as reference-only; borrow checklists into
  `ansible-first` and keep board-api as the sole write door.
- Run harness: `scripts/run_cli_eval.py`; grader: `scripts/grade_iteration3.py`.
- Details: `benchmark.json`, `benchmark.md`, and per-run `grading.json`/`transcript.md`.
