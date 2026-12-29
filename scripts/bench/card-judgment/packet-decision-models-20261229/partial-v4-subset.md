# corpus-v4 partial-subset comparison (first 39/94 cases)

jevos-v5 on idc03 wedged mid-run (host saturated); the 39 completed
cases are the FIRST 39 in corpus order (gold mix act13/correct13/defer7/observe6
vs full 26/30/30/8 — mildly act/observe-heavy). Candidate arms recomputed on
the SAME 39 case_ids for a fair subset comparison. No latency/calibration
for jevos (log carries no timings).

| arm | n | acc | deference | corr_prec | corr_rec |
|---|---|---|---|---|---|
| jevos-v5 (partial) | 39 | 0.333 | 0.821 | 0.000 | 0.000 |
| jevstudent | 39 | 0.000 | 0.821 | 0.000 | 0.000 |
| kev-08b | 39 | 0.692 | 0.897 | 0.722 | 1.000 |
| laya-en | 39 | 0.282 | 0.821 | 0.306 | 0.846 |
| laya-ml | 39 | 0.282 | 0.795 | 0.297 | 0.846 |
