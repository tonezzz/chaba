# dispatch outcome — lib-bench-fleet-library-eval (BEN-2520)

Productized the ad-hoc GPU-pilot benchmark into a repeatable
library-evaluation harness and ran it fleet-wide twice (idle +
contended) as the first end-to-end validation of the new harness.

## What changed (2 commits on dispatch branch)

`2df3066` — harness productization:
- `ansible/lib-bench/lib_bench.py`: hard-coded kernel functions ->
  `KERNELS` registry (id -> fn, fixture assets, parity spec);
  `gate_parity()` emits a pass/fail verdict per kernel into the
  results JSON; results now record `loadavg`, `cpu_model`,
  `mem_total_kb`, `stress_workers`, `reps` (the run-1 lesson: a
  contended run must never pass as idle); new `--stress N` spawns N
  CPU burners for the whole run; numpy-scalar JSON fix.
- `ansible/lib-bench/lib_bench_report.py` (new): results ledger —
  scans fetched per-host JSONs, picks latest run per host, re-derives
  parity gates for pre-gate run-1 files, emits SUMMARY.md +
  ledger.json, `--snapshot` into `docs/reports/lib-bench/<ts>/`.
- `ansible/playbooks/lib-bench.yml`: `lib_bench_stress` /
  `lib_bench_kernels` vars; ledger-snapshot instructions in header.
- `docs/kb/lib-bench.md` (new): runbook — layout, v1 kernels, timing
  protocol, parity gates, run commands, how to add a kernel.

`de44065` — run-2 fleet results:
- `docs/reports/lib-bench/2026-12-19-run2-idle/` and
  `2026-12-19-run2-stress/`: per-host JSONs + auto SUMMARY.md +
  ledger.json + hand-written verdicts.

## Run-2 findings (new evidence, all parity gates PASS)

Idle (stress=0, load1 2–5): xgboost-cpu fastest GBDT on all 3 hosts
(1.6–1.9x vs sklearn-HGB); xgboost-cuda fastest on omen (0.25s).
Replicates run-1b cleanly.

Contended (stress=8 burners): the run-1 pathology quantified —
xgb-cpu 72–119s = 300–600x slower than idle; sklearn-HGB degrades
gracefully (2.2–5.4s); **xgboost-cuda on omen (0.75s) beats even idle
HGB** — GPU offload is immune to CPU oversubscription. knn: faiss-cpu
still wins (margin narrows on macbook); data_load: polars ~2x (pandas
took macbook under noise); rolling: bottleneck 8–22x.

Wiki lesson filed: `lesson-eba2d10704e4`
(Education:Library-Benchmarking-Under-Contention).

## How verified / how to re-verify

- Local: `~/.venvs/lib-bench/bin/python ansible/lib-bench/lib_bench.py
  --assets ansible/lib-bench/assets --out /tmp/x.json --reps 3
  [--stress 8]` on tony-omen — idle + stress runs write valid JSON.
- Report: `python3 ansible/lib-bench/lib_bench_report.py
  --results-dir <dir-of-host-jsons> --snapshot <outdir>`.
- Fleet: playbook ran via `scripts/ansible-run.sh pb
  /tmp/libbench-run/playbooks/lib-bench.yml --limit
  tony-dell:tony-macbook:tony-omen -e lib_bench_apply=true
  [-e lib_bench_stress=8]` from the tony-dell controller (vault
  password only exists there; /tmp/libbench-run on dell holds the
  staged playbook+scripts — safe to delete). Note: once merged, run
  the in-repo `ansible/playbooks/lib-bench.yml` directly — the /tmp
  copy was only needed because this branch isn't merged yet.

## Notes / leftovers

- Results fetch path is still `~/lib-bench/results/<host>.json`
  (latest-only per host); snapshot between runs when comparing modes
  — documented in the playbook header and kb doc.
- Non-goals respected: no production code swaps, no GPU beyond the
  proven gbdt-cuda cell, no new deps on production checkouts (bench
  venv is dedicated `~/.venvs/lib-bench`).

lessons:
- ansible vault_password_file is required at config load even for
  playbooks that use no vault vars — non-controller hosts (omen) can't
  run repo playbooks; run fleet ansible from tony-dell.
- To run an unmerged playbook fleet-wide: stage playbook + its
  playbook_dir-relative assets into /tmp/<dir>/{playbooks,lib-bench}
  on the controller and pass the absolute playbook path to
  scripts/ansible-run.sh — playbook_dir resolution just works.
- lib_bench results JSON is latest-only per host — snapshot
  (lib_bench_report.py --snapshot) between idle/stress runs or the
  second run overwrites the first.
- numpy bool_/float64 scalars are not json-serializable — cast or use
  a default= handler when writing bench results.
