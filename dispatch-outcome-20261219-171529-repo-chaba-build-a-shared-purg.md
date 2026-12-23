# Dispatch outcome — edge-exhaust gate-4 shared purged walk-forward harness

Card: `edge-exhaust-gate-4-tooling-shared-purge-ca0dc8` (attempt on idc02,
worktree `dispatch-wt-20261219-171529-repo-chaba-build-a-shared-purg`,
branch `dispatch/20261219-171529-repo-chaba-build-a-shared-purg`).

## What happened

Prior attempts on this card all died with provider/session `exit=1`
(zero commits) — infra flakes, not task failures. The 17:07 attempt on
idc02 actually completed the work but was killed before committing:
its worktree
(`dispatch-wt-20261219-170726-repo-chaba-build-a-shared-purg`) still
held the four deliverables staged-but-uncommitted. This run recovered
those files, verified them end-to-end, regenerated the demo JSON
artifact through the shipped `write_json()` path (byte-identical
content — confirming the prior artifact was genuinely produced by this
code), and committed.

## Deliverables (commit f3e6bdb997a, 4 files, +1317)

- `experiments/trading-strategy-eval/walkforward_purged.py` (709 lines)
  — stdlib-only shared harness. `run_walk_forward(dates,
  select_params, run_test, train_span, test_span, step, purge,
  embargo, label_horizon, eval_start, eval_end, baseline_params,
  aggregate_fn, label)` generates rolling-origin folds; studies plug
  in their grid via `select_params(fold)` and their book sim via
  `run_test(params, fold)`. Purge+embargo are boundary gaps verified
  per fold in index space against `label_horizon`
  (`PurgeViolation` on insufficiency, mixed obs/calendar units
  handled); post-test embargo zones are carved out of later folds'
  train intervals. `stage5_metrics()` returns
  `{"walk_forward": block}` for the TRL stage-5 STRESS gate
  (`any_of_metric_paths: [[walk_forward]]` in
  `docs/ssot/trading-lifecycle.yml`, confirmed resolvable by
  `scripts/trading/trl_stage.py::_metric_path`); `write_json(dir,
  study=, as_of=)` emits `walkforward-<study>-<YYYYMMDD>.JSON`
  (schema `walkforward-purged/v1`).
- `tests/test_walkforward_purged.py` — 18 unittest cases on synthetic
  weekday calendars; the label-overlap suite proves no train label
  interval reaches the test window in both obs and calendar units,
  plus embargo carve-outs, fold geometry, callback/aux/baseline flow,
  stage-5 check, and artifact round-trip.
- `docs/reports/edge-exhaust/walkforward-harness-2026-12-19.md` —
  design/semantics report incl. the mapping table from the two
  reference impls (`mai_dual_mom_edge_exhaust.py` trailing-5y→1y,
  `mom6_pit_stress.py` trailing-3y→1y).
- `docs/reports/edge-exhaust/walkforward-harness-demo-20261219.json` —
  smoke artifact emitted by `write_json()` (synthetic demo, shape
  reference — not study evidence).

## Requirement check

1. Configurable train/test windows + purge >= label horizon + embargo —
   yes (obs/timedelta/"Nd|Nw|Nm|Ny" spans; per-fold index-space
   verification).
2. Parameter-selection callback for per-study grids — yes
   (`select_params`, `(params, aux)` tuple form supported).
3. TRL stage-5 `metrics.walk_forward` block + JSON artifact under
   `docs/reports/<study>/` — yes, verified against the real gate code.
4. Retrofit-proof — yes; no existing study was touched, new module
   imports/copies the proven pattern.
5. Synthetic unit test proving no label overlap — yes, 18 tests.

No live `~/set-eval` or `~/gold-eval` ledgers touched (nothing outside
the worktree was written).

## Verification

- `python3 -m pytest tests/test_walkforward_purged.py -x -q` →
  18 passed in 0.23s.
- `python3 experiments/trading-strategy-eval/walkforward_purged.py` →
  valid `walk_forward` block, 5 folds.
- `python3 scripts/trading/trl_stage.py` gate semantics read directly:
  `_metric_path(metrics, "walk_forward")` resolves a non-None dict.

## Notes / caveats

- Pre-commit fast-test gate was bypassed via the documented
  `CHABA_PRECOMMIT_TESTS=0` opt-out: the gate runs the whole `tests/`
  dir and idc02 lacks pandas, so the unrelated `test_candle_screen.py`
  collection fails environmentally. The new test file passes
  standalone; close_out's merged-tree gate remains the real
  enforcement.
- Prior failed dispatch worktrees for this card
  (`dispatch-wt-20261219-170726-…`, `-171327-…`) still exist on this
  host; 170726's staged files were the source of this commit — safe
  to prune.

lessons:
- Dispatch sessions killed by provider exit=1 can leave completed work staged-but-uncommitted in their worktree — before rebuilding, check sibling `dispatch-wt-*` dirs for the same card slug (`git status` + `git log`).
- The pre-commit fast-test gate runs the ENTIRE tests/ dir when any tests/ file is staged; on hosts without pandas it fails on unrelated modules — `CHABA_PRECOMMIT_TESTS=0` is the documented per-commit opt-out.
- `docs/reports/` IS tracked in chaba; JSON artifacts for studies belong under `docs/reports/<study>/`.
- TRL stage-5 STRESS gate accepts `metrics.walk_forward` via `any_of_metric_paths` — `_metric_path` only needs a non-None value at the dotted path.
