# lib-bench — fleet library-evaluation harness (BEN-2520)

Repeatable benchmark for chaba hot kernels: every candidate library
gets the same real-data matrix, timing protocol, and parity gate, on
every bench host. Born from the OPS-2518 ad-hoc GPU pilot (xgb vs
sklearn-HGB); productized 2026-12-19 after run-1/run-1b.

## Layout

- `ansible/lib-bench/lib_bench.py` — bench runner + kernel registry
  (`KERNELS`: id → fn, assets, parity spec). Runs on each host inside
  `~/.venvs/lib-bench` (uv py3.12), writes
  `~/lib-bench/results/<host>.json`.
- `ansible/lib-bench/lib_bench_report.py` — results ledger: scans the
  fetched JSONs, picks latest run per host, re-derives parity gates
  for pre-gate files, emits SUMMARY.md + ledger.json, optionally
  snapshots into `docs/reports/lib-bench/<ts>/`.
- `ansible/lib-bench/assets/` — pinned fixture matrices (npz/csv).
  Committed on purpose: every run must score identical data.
  `extract_assets.py` is provenance-only — refresh deliberately.
- `ansible/playbooks/lib-bench.yml` — fleet runner (gated on
  `lib_bench_apply`, default `--check`-safe).

## Kernels (v1)

| id | question | impls |
|---|---|---|
| gbdt_fit | GBDT fit+predict on 1260×30 walk-forward matrix | sklearn-HGB, xgboost-cpu, xgboost-cuda (NVIDIA-gated) |
| knn_predict | kNN query 8000×6 / 400q | sklearn-NN, numpy-brute, faiss-cpu |
| data_load | CSV ingest + frame op | pandas, polars |
| rolling_feats | rolling mean/std, 11k series | pandas, bottleneck, numpy-cumsum |

## Timing protocol

- warmup rep separated, then `--reps` (default 5) timed reps;
  reported median + min + all samples.
- fit+predict end-to-end, including host↔device transfer where
  relevant (xgb-cuda cell).
- Results record `loadavg`, `cpu_model`, `stress_workers`, `reps` —
  **a contended run must never be read as idle** (run-1 false verdict).
- `--stress N` (or playbook `-e lib_bench_stress=N`) spawns N CPU
  burners for the whole run → contended timings. Run both modes before
  declaring a winner: run-1b showed xgb-cpu is ~1.9× faster than HGB
  idle but 50× slower under oversubscription.

## Parity gate

Speed without parity is useless. Each kernel declares a gate in the
registry; `parity_gate.pass` lands in the results JSON and the report
marks FAIL loudly. Current gates: gbdt spearman ≥ 0.6 vs baseline,
knn maxabsdist ≤ 1e-4, data_load rel-mean-diff ≤ 1e-9 + row count,
rolling maxdiff ≤ 1e-2.

## Running

```bash
# check mode (read-only plan)
cd ~/CascadeProjects/chaba/ansible   # or any checkout's ansible/
ansible-playbook -i inventory/hosts.yml playbooks/lib-bench.yml \
  --limit tony-dell:tony-macbook:tony-omen --check --diff

# real run (mutating: venv ensure, bench, fetch)
scripts/ansible-run.sh playbooks/lib-bench.yml \
  --limit tony-dell:tony-macbook:tony-omen \
  -e lib_bench_apply=true            # add -e lib_bench_stress=8 for contended

# ledger snapshot into the repo (from a checkout root)
ansible/lib-bench/lib_bench_report.py \
  --results-dir ~/lib-bench/results \
  --snapshot docs/reports/lib-bench/$(date +%F)-runN
```

Single-host smoke: `--limit tony-omen` (venv+deps already exist there).

## Results so far

- `docs/reports/lib-bench/2026-12-15-run1/` — run 1 (contended dell)
  + run-1b (clean dell). Verdicts: faiss-cpu (knn), polars (load),
  bottleneck (rolling) adopt; gbdt = sklearn-HGB robust default,
  xgb-cpu batch-only on quiet hosts, xgb-cuda ≈ tie → GPU not for
  tabular fits.

## Adding a kernel

1. Write `bench_<id>(assets)` returning `{"impls": {name: bench(...)},
   <parity metric fields>}`.
2. Register in `KERNELS` with `assets`, `title`, and a `parity` spec
   (see `gate_parity` for types).
3. Add fixture(s) under `assets/` + a row in the playbook's copy loop.
4. Run `--limit tony-omen` first, then fleet.
