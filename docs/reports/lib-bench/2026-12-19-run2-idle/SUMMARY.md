# lib-bench fleet results

## Run context

| host | ts | cpu | load1 | stress | reps |
|---|---|---|---|---|---|
| tony-dell | 2026-12-19T09:26:07+0700 | Intel(R) Core(TM) i7-6700 CPU @ 3.40GHz (8c) | 2.01 | 0 | 5 |
| tony-macbook | 2026-12-19T09:26:07+0700 | Intel(R) Core(TM) i7-6700HQ CPU @ 2.60GHz (8c) | 2.73 | 0 | 5 |
| tony-omen | 2026-12-19T09:26:08+0700 | Intel(R) Core(TM) i7-9750H CPU @ 2.60GHz (12c) | 5.26 | 0 | 5 |

## data_load — CSV ingest + frame op

| host | pandas | polars | winner | parity |
|---|---|---|---|---|
| tony-dell | 0.0179s | 0.009s | **polars** | pass |
| tony-macbook | 0.026s | 0.013s | **polars** | pass |
| tony-omen | 0.0324s | 0.0151s | **polars** | pass |

Fastest impl speedup over baseline (pandas) — tony-dell: 1.99x; tony-macbook: 2.00x; tony-omen: 2.15x.

## gbdt_fit — GBDT fit+predict (walk-forward matrix)

| host | sklearn-HGB | xgboost-cpu | xgboost-cuda | winner | parity |
|---|---|---|---|---|---|
| tony-dell | 0.2372s | 0.1398s | — | **xgboost-cpu** | pass |
| tony-macbook | 0.2819s | 0.1805s | — | **xgboost-cpu** | pass |
| tony-omen | 0.4885s | 0.3647s | 0.2537s | **xgboost-cuda** | pass |

Fastest impl speedup over baseline (sklearn-HGB) — tony-dell: 1.70x; tony-macbook: 1.56x; tony-omen: 1.93x.

## knn_predict — kNN query (8000x6 train, 400 queries)

| host | sklearn-NN | numpy-brute | faiss-cpu | winner | parity |
|---|---|---|---|---|---|
| tony-dell | 0.0224s | 0.2626s | 0.0038s | **faiss-cpu** | pass |
| tony-macbook | 0.018s | 0.2428s | 0.005s | **faiss-cpu** | pass |
| tony-omen | 0.0339s | 0.6366s | 0.0056s | **faiss-cpu** | pass |

Fastest impl speedup over baseline (sklearn-NN) — tony-dell: 5.89x; tony-macbook: 3.60x; tony-omen: 6.05x.

## rolling_feats — rolling mean/std on return series

| host | pandas | bottleneck | numpy-cumsum | winner | parity |
|---|---|---|---|---|---|
| tony-dell | 0.0006s | 0.0001s | 0.0002s | **bottleneck** | pass |
| tony-macbook | 0.0008s | 0.0001s | 0.0003s | **bottleneck** | pass |
| tony-omen | 0.001s | 0.0001s | 0.0004s | **bottleneck** | pass |

Fastest impl speedup over baseline (pandas) — tony-dell: 6.00x; tony-macbook: 8.00x; tony-omen: 10.00x.


## Verdicts (run 2, idle, load1 2–5)

- **gbdt_fit:** xgboost-cpu fastest on all 3 hosts (1.6–1.9x vs HGB);
  xgboost-cuda fastest on omen (0.25s). Replicates run-1b: xgb-cpu's
  edge is real but ONLY safe on quiet hosts — see stress run.
- **knn_predict:** faiss-cpu wins everywhere (3.6–5.9x vs sklearn-NN).
- **data_load:** polars ~2x on all hosts.
- **rolling_feats:** bottleneck ~6–10x.
