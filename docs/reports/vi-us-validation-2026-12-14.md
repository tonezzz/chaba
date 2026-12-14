# VI-US validation — 2026-12-14

Scores: `vi-us-scores-2026-12-14.json` vs run-2 `2026-12-12-vi-score-phase0-run2.json` on the **85-name overlap**. Scorers differ (master v1/v2 vs run-2 dispatch variant, 8% flat req yield) — all comparisons directional.

## Score distributions

| Set | n | mean | median | p25 | p75 | min | max |
|---|---|---|---|---|---|---|---|
| VI-US EDGAR (new) | 85 | 62.0 | 63.3 | 57.6 | 69.3 | 31.0 | 82.3 |
| run-2 (dispatch variant) | 85 | 69.7 | 72.0 | 64.1 | 77.4 | 21.4 | 91.6 |
| VI-US v1 (same data) | 85 | 62.0 | 63.3 | 57.6 | 69.3 | 31.0 | 82.3 |
| VI-US v2 (same data) | 85 | 53.7 | 55.5 | 48.2 | 59.3 | 30.0 | 74.4 |

- Spearman rank corr vs run-2: **0.55** (n=85)
- Gate count: new=3 vs run-2=5 (run-2 gate used its own scorer semantics)
- v1-vs-v2 on identical EDGAR data: Spearman **0.897** (n=85)

## Pilot cross-check (12 hand-picked names)

| Sym | pilot v1 | build v1 |
|---|---|---|
| CAT | 71.3 | 70.0 |
| JNJ | 70.7 | 69.4 |
| V | 69.7 | 54.0 |
| WMT | 67.9 | 71.1 |
| MSFT | 67.1 | 65.7 |
| XOM | 67.0 | 65.7 |
| KO | 66.1 | 66.2 |
| HON | 59.9 | 58.6 |
| JPM | 45.8 | 54.5 |
| BAC | 45.1 | 55.5 |
| NEE | 39.1 | 37.8 |

## Reading

- rho vs run-2 in the ~0.4-0.7 band = the two instruments rank the same names similarly despite formula differences; <0.3 would mean the EDGAR mapping or the sector overrides are distorting ranking and need review before any promotion discussion.
- v1-vs-v2 spread quantifies the cyclical-penalty/mid-cycle divergence on US names — feeds the scorer-canonical decision (recommendation stands: master v1/v2 is paper-track truth; run-2 stays exploratory).

## Verdict

- rho vs run-2 = 0.55 >= 0.4
- 3 gate-pass(es) on 85 liquid US large caps — consistent with run-2's 5/84 and the pilot's 0/12: US large-cap MOS passes are rare by construction, not a pipeline defect
- GO for a future US paper-track card: the EDGAR adapter, universe builder, sector overrides and shares fallback are built and validated; promotion remains a separate decision (advisory pipeline only — no vi-score.py or paper-book changes were made).

