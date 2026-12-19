# Walk-forward harness — shared purged/embargoed utility — 2026-12-19

Card `edge-exhaust-gate-4-tooling-shared-purge-ca0dc8` (edge-exhaust
program, gate 4). Gate 4 requires purged/embargoed walk-forward +
deflated-Sharpe for every candidate. The DSR half is encoded in
`strategy-registry.json`; the walk-forward half existed only as
copy-pasted research code. This delivers the shared utility.

**Artifacts**

- `experiments/trading-strategy-eval/walkforward_purged.py` — the
  harness (stdlib only, no pandas/numpy required).
- `tests/test_walkforward_purged.py` — 18 unit tests on synthetic
  weekday calendars; the label-overlap suite is the gate-4 proof.
- `docs/reports/edge-exhaust/walkforward-harness-demo-20261219.json` —
  smoke artifact emitted by `write_json()` (synthetic demo data,
  kept as a shape reference — NOT study evidence).
- This report.

## What it does

`run_walk_forward(dates, select_params=…, run_test=…, train_span=…,
test_span=…, step=…, purge=…, embargo=…, label_horizon=…, eval_start=…,
eval_end=…, baseline_params=…, aggregate_fn=…, label=…)` generates
rolling-origin folds over the study's trading calendar and drives two
study-supplied callbacks per fold:

- `select_params(fold)` — the study's grid search on the train window
  (returns params, or `(params, aux_dict)`; aux lands in
  `fold.select_info`).
- `run_test(params, fold)` — the study's book sim on the test window,
  returning a JSON-serializable metrics dict.

`FoldSpec` hands the study `test_start`/`test_end` dates,
`train_intervals` (inclusive date pairs *after* purge/embargo
carve-outs — normally one trailing window, embargo can split it),
`train_window` (bounding box), and `.train_dates()/.test_dates()`
helpers. `baseline_params` re-runs `run_test` with fixed canonical
params on the same test windows for the `wf_vs_fixed` block.

## Semantics (the decisions that matter)

- **Units.** Every span/gap accepts int = observations on the provided
  date index (trading days — the natural unit for label horizons),
  `datetime.timedelta` = calendar days, or strings `"Nd"/"Nw"/"Nm"/"Ny"`
  (y = 365.25d, approximate — obs spans are exact).
- **Purge = boundary gap.** The last usable train date sits
  `purge + embargo` before the test start. For daily book sims whose
  labels look forward `label_horizon` bars this IS the de Prado purge:
  no training label interval `(d, d+horizon]` may intersect the test
  window. The harness *verifies the invariant per fold in index
  space* (`_label_overlap_ok`) rather than comparing config numbers —
  mixed obs/calendar units are handled correctly; a violation raises
  `PurgeViolation` naming the fold. When units are comparable a
  config-level pre-check fails fast with a clearer message.
- **Embargo, both sides.** It extends the pre-test separation beyond
  purge AND carves `(prior_test_end, prior_test_end + embargo]` out of
  every later fold's train intervals (de Prado post-test embargo).
  Under `purge >= label_horizon` the post-test zones are usually
  vacuous — the next fold's own purge already pushes its train end
  well before the prior test ended — but the mechanism is enforced
  regardless (the unit test constructs a case where it bites).
- **Folds.** Test windows of `test_span` stepping `step` (default =
  `test_span` → contiguous, non-overlapping; smaller step → overlapping
  OOS, allowed). `eval_start` anchors the grid (e.g. first Jan-1 for
  calendar-year tests like the reference impls); without it folds begin
  at the first date with a full train window. `train_span=None` gives
  an expanding window. Folds with no train room are skipped and
  counted (`skipped_folds_no_train`); a test window truncated by the
  data end is emitted with `test_truncated: true`; a window that would
  cross `eval_end` is dropped whole.
- **Aggregate.** Default `oos` = unweighted mean/min/max of numeric
  per-fold test metrics (labelled as such — NOT stitched equity).
  Studies wanting the mai_dual_mom-style continuous stitched sim pass
  `aggregate_fn` or run their own sim off `fold.params` +
  `test_start` (the `param_at(date)` schedule pattern is unchanged).

## Mapping the reference impls

| reference | harness equivalent |
|---|---|
| mai_dual_mom `task_walkforward`: test years 2021+, train trailing 5y ending prior Dec-31, argmax(train Sharpe, train ret), cost fixed | `train_span="5y"`, `test_span="1y"`, `step="1y"`, `eval_start="2021-01-01"`, `purge=<max holding>`, `embargo=5`, `label_horizon=<max holding>`; grid search inside `select_params`, `run_test` = `simulate(I, tr0, **p, end=tr1)` + `_metrics` |
| mom6_pit_stress task 3: train `[yr-3, yr)`, test `[yr, yr+1)`, argmax train total_ret | `train_span="3y"`, `test_span="1y"`, `step="1y"`, `eval_start="2017-01-01"`, `purge=<horizon>`, `label_horizon=<horizon>`; `run_test` = `sim(lb, tn, start=fold.test_start, end=fold.test_end)` |

Both references used adjacent windows (purge gap = 0 obs). That is
reproduced exactly with `purge=0, embargo=0, label_horizon=None` —
which emits an `UNVERIFIED` warning in the artifact — or upgraded to a
real purge by declaring the strategy's max label horizon. No retrofit
was done (per spec); new studies should call the harness.

## TRL stage-5 integration

`res.stage5_metrics()` returns `{"walk_forward": <block>}` — merge into
a stage-5 artifact's `metrics` and the STRESS gate's
`any_of_metric_paths: [walk_forward]` resolves (verified against the
real `scripts/trading/trl_stage.py::_metric_path`/`_check_paths`).
`res.write_json("docs/reports/<study>")` emits
`walkforward-<study>-<YYYYMMDD>.json` (`schema_version:
walkforward-purged/v1`) — folds, params, selection freq, OOS aggregate,
wf-vs-fixed, warnings. `wf.check_stage5_metrics(metrics)` mirrors the
gate check.

## Verification

- `python3 -m pytest tests/test_walkforward_purged.py` — 18 tests:
  label-overlap proofs in obs AND calendar units, mixed-unit
  enforcement, `PurgeViolation` on insufficient gap, embargo zone
  carve-outs, expanding/trailing windows, eval anchoring/clipping,
  overlapping steps, truncated-tail flag, callback/aux/baseline flow,
  stage-5 metrics + `check_stage5_metrics`, `write_json` artifact
  round-trip, `aggregate_fn` hook.
- `python3 experiments/trading-strategy-eval/walkforward_purged.py` —
  stdlib demo prints a valid `walk_forward` block (5 folds).

## Caveats for adopters

- Declare `label_horizon` honestly — it is the max forward span of any
  label a training observation can carry (longest expected holding
  period / label window). Under-declaring silently weakens the purge;
  `None` runs but stamps `UNVERIFIED`.
- Calendar `"y"` spans are 365.25d approximations and drift ~1-2 days
  per year against obs-anchored grids; use obs spans (e.g. `252`,
  `1260`) when exact trading-day windows matter.
- `params`/`select_info`/`test` dicts must be JSON-serializable for the
  artifact (write_json uses `default=str` as a safety net).
- The harness owns fold geometry and verification only — it does not
  sim strategies. Book-level studies keep their own sim in the
  callbacks (that is the retrofit-proof boundary).
