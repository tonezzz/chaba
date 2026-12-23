# lib-bench fleet results — 2026-12-15 (BEN-2520 run 1)

First fleet-wide library benchmark. Harness: `ansible/lib-bench/lib_bench.py`
via `ansible/playbooks/lib-bench.yml`, pinned fixtures in
`ansible/lib-bench/assets/`, venv `~/.venvs/lib-bench` (uv py3.12) per host.
Median of 5 reps, warmup separated, fit+predict end-to-end.

Hosts: tony-dell (i7-6700 4c/8t, **load ~30 — Phase B2 running**),
tony-macbook (i7-6700HQ 4c/8t), tony-omen (i7-9750H 6c/12t + GTX1650).

## gbdt_fit — 1260×30 matrix (30 feats, ~24% NaN)

| host | sklearn-HGB | xgboost-cpu | xgboost-cuda |
|---|---|---|---|
| tony-dell | **0.91s** | 53.6s | skipped (no NVIDIA) |
| tony-macbook | 0.33s | **0.33s** | skipped (no NVIDIA) |
| tony-omen | 0.54s | 3.83s (min 0.33) | **0.46s** |

Parity (spearman vs first impl): xgb-cpu 0.7513, xgb-cuda 0.7513 —
identical rankings across impls on every host.

**Correction to OPS-2518:** the ad-hoc bench's "xgb-cpu 2.1× faster than
sklearn-HGB" does NOT replicate under fleet conditions. xgb-cpu shows
pathological tail latency on contended hosts (dell 53s under load ~30;
omen median 3.8s vs min 0.33s — bimodal). sklearn-HGB degrades
gracefully and is the robust choice. xgb-cuda on omen ≈ HGB (0.46 vs
0.54s) — GPU still doesn't pay at this matrix size.

## knn_predict — 8000×6 train, 400 queries

| host | sklearn-NN | numpy-brute | faiss-cpu |
|---|---|---|---|
| tony-dell | 0.022s | 0.237s | **0.025s** |
| tony-macbook | 0.021s | 0.268s | **0.007s** |
| tony-omen | 0.062s | 0.730s | **0.014s** |

faiss-cpu wins everywhere (up to 30× vs numpy-brute); parity exact
(maxabsdist 0.0).

## data_load — load_matrix.csv (3.9MB, 10986 rows)

| host | pandas | polars |
|---|---|---|
| tony-dell | 0.028s | **0.015s** |
| tony-macbook | 0.027s | **0.012s** |
| tony-omen | 0.037s | **0.021s** |

polars ~1.5–2× faster on all hosts.

## rolling_feats — 10986-day return series

| host | pandas | bottleneck | numpy-cumsum |
|---|---|---|---|
| tony-dell | 0.0007s | **0.0001s** | 0.0002s |
| tony-macbook | 0.0008s | **0.0001s** | 0.0003s |
| tony-omen | 0.0014s | **0.0001s** | 0.0004s |

bottleneck ~7× faster than pandas; parity maxdiff 1.4e-4.

## Verdicts

- **gbdt_fit: keep sklearn-HGB** — robust under fleet load; xgb offers
  no reliable edge (cpu pathological on contended hosts, cuda ≈ tie on
  the only NVIDIA host). xgb stays screening-only if used at all.
- **knn_predict: adopt faiss-cpu** where neighbour search is hot.
- **data_load: adopt polars** for CSV ingest paths.
- **rolling_feats: adopt bottleneck** for rolling stats in hot loops.
- GPU role confirmed narrow: only worth it for DL (torch) workloads,
  not tabular GBDT.

## Run 1b — clean dell re-run (13:40, load ~3–5)

The run-1 dell gbdt numbers were contaminated by an unrelated
OpenMP thread storm (phaseB2 v2 sweep). Re-run with `bench_reps=7`
once the box was idle:

| impl | run-1 (contended) | run-1b (idle) |
|---|---|---|
| sklearn-HGB | 0.91s | 0.254s |
| xgboost-cpu | 53.6s | **0.134s** |

**xgb-cpu IS ~1.9× faster than sklearn-HGB on an idle dell** — the
OPS-2518 ad-hoc finding was correct after all. The real lesson is
sharper: xgb-cpu has catastrophic tail latency under thread
oversubscription (53× degradation observed) while sklearn-HGB
degrades gracefully (3.6×). Rule: xgb-cpu for batch/offline sweeps
on quiet hosts; sklearn-HGB (or capped threads) for anything running
concurrently with other work. xgb-cuda on omen remains ≈ tie —
GPU still doesn't pay for tabular GBDT.

knn/data_load/rolling verdicts unchanged on the clean re-run
(faiss-cpu, polars, bottleneck still win).

## Caveats

Dell run-1 numbers were contended — run-1b above is the clean
reference. torch absent from bench venvs (cuda cell is
xgboost-only).
