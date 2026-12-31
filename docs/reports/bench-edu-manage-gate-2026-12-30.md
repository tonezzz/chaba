# bench-edu-manage acceptance gate — 2026-12-30

Card: KNB-3747 (`host-igpu-efficiency-eval-report`, report-request). Two education-manager
lanes on the fixed 13-task mock corpus (`scripts/bench-edu-corpus.json`), 5 reps each,
both on `gemini-3.5-flash-lite` via `http://100.102.134.91:4000/v1`, fixed LLM judge
(litellm fallback; direct Gemini key returned `API_KEY_INVALID`).

| lane | F1 | dedupe | ops | recall | complete | p50 | draft-Q |
|---|---|---|---|---|---|---|---|
| clawbot | 1.00 [1.00-1.00] | 5/5 all reps | 5/5 all reps | 3/3 all reps | 65/65 | 4.22s [2.60-6.30] | 4.70 |
| hermes (`local-gemini-3-5-flash-lite`) | 1.00 [1.00-1.00] | 5/5 all reps | 5/5 all reps | 3/3 all reps | 65/65 | 4.58s [2.90-5.70] | 4.58 |

Gate (`docs/ssot/jobs/models/2026-11-23-ada-text-model-promotion-gate.yml`):
F1=1.0, dedupe>=4/5, ops full, recall 3/3, p50<=15s, draft-Q >=~4.7.

- **clawbot clears every axis** (draft-Q 4.70, p50 4.22s).
- **hermes clears all operational axes**, misses the quality floor by 0.12 (4.58).

Harness fixes applied in `scripts/bench-edu-manage.py`:
- canary recall tasks get `expect_topic` + seeded stratified sampling (`--sample-seed`) + non-trivial due-list checks;
- `aggregate()` recall counts only scorable tasks (`correct`/`total`/`unscored`);
- current corpus `r3-recall-none` scores `recall_ok = not slug_refs`, so 3/3 is real.

Source reports on tony-dell: `/tmp/edu-gate2.md`, `/tmp/edu-gate2-hermes.md`.

