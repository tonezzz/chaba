# lib-bench fleet results

## Run context

| host | ts | cpu | load1 | stress | reps |
|---|---|---|---|---|---|
| tony-dell | 2026-12-19T09:27:18+0700 | Intel(R) Core(TM) i7-6700 CPU @ 3.40GHz (8c) | 1.38 | 8 | 5 |
| tony-macbook | 2026-12-19T09:27:18+0700 | Intel(R) Core(TM) i7-6700HQ CPU @ 2.60GHz (8c) | 3.46 | 8 | 5 |
| tony-omen | 2026-12-19T09:27:19+0700 | Intel(R) Core(TM) i7-9750H CPU @ 2.60GHz (12c) | 5.8 | 8 | 5 |

## data_load — CSV ingest + frame op

| host | pandas | polars | winner | parity |
|---|---|---|---|---|
| tony-dell | 0.0422s | 0.0373s | **polars** | pass |
| tony-macbook | 0.0468s | 0.0539s | **pandas** | pass |
| tony-omen | 0.0526s | 0.0296s | **polars** | pass |

Fastest impl speedup over baseline (pandas) — tony-dell: 1.13x; tony-omen: 1.78x.

## gbdt_fit — GBDT fit+predict (walk-forward matrix)

| host | sklearn-HGB | xgboost-cpu | xgboost-cuda | winner | parity |
|---|---|---|---|---|---|
| tony-dell | 5.342s | 72.2s | — | **sklearn-HGB** | pass |
| tony-macbook | 5.425s | 110.7s | — | **sklearn-HGB** | pass |
| tony-omen | 2.248s | 118.6s | 0.7508s | **xgboost-cuda** | pass |

Fastest impl speedup over baseline (sklearn-HGB) — tony-omen: 2.99x.

## knn_predict — kNN query (8000x6 train, 400 queries)

| host | sklearn-NN | numpy-brute | faiss-cpu | winner | parity |
|---|---|---|---|---|---|
| tony-dell | 0.0485s | 0.5922s | 0.0245s | **faiss-cpu** | pass |
| tony-macbook | 0.0324s | 0.4893s | 0.054s | **sklearn-NN** | pass |
| tony-omen | 0.0509s | 1.346s | 0.047s | **faiss-cpu** | pass |

Fastest impl speedup over baseline (sklearn-NN) — tony-dell: 1.98x; tony-omen: 1.08x.

## rolling_feats — rolling mean/std on return series

| host | pandas | bottleneck | numpy-cumsum | winner | parity |
|---|---|---|---|---|---|
| tony-dell | 0.0008s | 0.0001s | 0.0002s | **bottleneck** | pass |
| tony-macbook | 0.0044s | 0.0002s | 0.0005s | **bottleneck** | pass |
| tony-omen | 0.0016s | 0.0002s | 0.0005s | **bottleneck** | pass |

Fastest impl speedup over baseline (pandas) — tony-dell: 8.00x; tony-macbook: 22.00x; tony-omen: 8.00x.


## Verdicts (run 2, contended — 8 CPU burners, stress_workers=8)

The run-1 pathology reproduced cleanly and quantified:

- **gbdt_fit:** xgboost-cpu collapses under oversubscription —
  72s/111s/119s on dell/macbook/omen = 300–600x slower than idle.
  sklearn-HGB degrades gracefully (5.3s/5.4s/2.2s). On omen,
  **xgboost-cuda (0.75s) beats even idle HGB** — GPU offload is
  immune to CPU contention. Contended-host verdict: HGB default,
  xgb-cuda where NVIDIA exists, xgb-cpu never under load.
- **knn_predict:** faiss-cpu still wins dell+omen; on macbook
  sklearn-NN edges it (0.032 vs 0.054) — faiss advantage erodes
  under contention but does not invert meaningfully.
- **data_load:** polars wins 2/3 hosts; pandas takes macbook —
  sub-50ms timings are noise-level under stress.
- **rolling_feats:** bottleneck still dominant (8–22x).

Parity gates: all kernels PASS on both runs (spearman ≥0.6, knn
maxabsdist ≤1e-4, load rel-mean ≤1e-9, rolling maxdiff ≤1e-2).
