# Dispatch outcome — edge-exhaust gate-4 shared purged walk-forward harness (attempt 2, verify)

Card: `edge-exhaust-gate-4-tooling-shared-purge-ca0dc8`
(worktree `dispatch-wt-25691220-090507-repo-chaba-build-a-shared-purg`,
branch `dispatch/25691220-090507-repo-chaba-build-a-shared-purg`,
host tony-dell).

## What happened

This card's deliverable was **already built and merged to master** by
the 2026-12-19 17:15 dispatch (commits `f3e6bdb997a` harness +
`f70106c2177` outcome doc, both ancestors of `origin/master`). Every
dispatch attempt after that merge — ~15 runs across 12-19 17:07 →
12-20 08:41 — died with provider/session `exit=1` in ~4s wall clock
(zero commits each), which merge-sweep correctly flagged as
"likely provider/session error". Tony kept re-arming retries; this
run is another stale retry of already-merged work.

This session therefore did **verification, not re-implementation**:
confirmed every spec item against the merged code and re-ran the
test suite. No source files were changed; the only commit is this
outcome doc.

## Verification performed (this run)

- `git merge-base --is-ancestor f3e6bdb997a origin/master` → merged.
- `python3 -m pytest tests/test_walkforward_purged.py -v` → **18/18
  passed** (0.18s) on this host.
- `python3 experiments/trading-strategy-eval/walkforward_purged.py`
  → emits a valid `walk_forward` block, `n_folds: 5`.
- `docs/ssot/trading-lifecycle.yml` stage-5 STRESS exit gate carries
  `any_of_metric_paths: [[walk_forward]]` (line ~189) — the harness's
  `stage5_metrics()` output resolves that path.
- Reference impls re-checked: `mai_dual_mom_edge_exhaust.py`
  `task_walkforward` = test years 2021+, train `[Y-5, Y-1]` trailing
  5y → next-1y; `mom6_pit_stress.py` task 3 = `yr in 2017..2025`,
  train `[yr-3, yr)` → test `[yr, yr+1)` trailing-3y → next-1y. The
  harness's span/callback parameters map 1:1 (mapping table in the
  design report).
- Deliverable files present and tracked: `walkforward_purged.py`
  (709 lines), `tests/test_walkforward_purged.py` (243 lines),
  `docs/reports/edge-exhaust/walkforward-harness-2026-12-19.md`,
  `docs/reports/edge-exhaust/walkforward-harness-demo-20261219.json`.
- No live `~/set-eval` or `~/gold-eval` paper ledgers touched —
  nothing outside this worktree was written.

## Deliverables (already on master)

- `experiments/trading-strategy-eval/walkforward_purged.py` —
  stdlib-only `run_walk_forward(dates, select_params, run_test,
  train_span, test_span, step, purge, embargo, label_horizon,
  eval_start, eval_end, baseline_params, aggregate_fn, label)`.
- `tests/test_walkforward_purged.py` — 18 synthetic-data tests proving
  no train/test label overlap in obs AND calendar units.
- `docs/reports/edge-exhaust/walkforward-harness-2026-12-19.md` —
  design/semantics report + reference-impl mapping.
- `docs/reports/edge-exhaust/walkforward-harness-demo-20261219.json` —
  `write_json()` smoke artifact (shape reference, not study evidence).
- Prior outcome doc: `dispatch-outcome-20261219-171529-repo-chaba-
  build-a-shared-purg.md` (root).

spec_coverage:
  - item: "configurable train/test windows with purge gap >= max label horizon and embargo"
    status: done
    note: "walkforward_purged.py run_walk_forward — obs/timedelta/'Nd|Nw|Nm|Ny' spans; per-fold index-space _label_overlap_ok verification, PurgeViolation on insufficiency; pre+post-test embargo zones. Verified: tests TestLabelOverlap/TestEmbargo 7/7 pass."
  - item: "parameter-selection callback so each study plugs its own grid (refs: mai_dual_mom 5y->1y, mom6_pit_stress 3y->1y)"
    status: done
    note: "select_params(fold)->params|(params,aux) + run_test(params,fold); mapping table in walkforward-harness-2026-12-19.md matches both reference impls (re-grepped source this run)."
  - item: "standard metrics block compatible with TRL stage-5 artifact schema (metric path walk_forward) AND JSON artifact under docs/reports/<study>/"
    status: done
    note: "stage5_metrics() -> {walk_forward: block}; trading-lifecycle.yml stage-5 any_of_metric_paths [[walk_forward]] confirmed; write_json() emits walkforward-<study>-<YYYYMMDD>.json schema walkforward-purged/v1 under docs/reports/<study>/."
  - item: "retrofit-proof: refactor NOT required; new code may import/copy proven logic"
    status: done
    note: "No existing study modified — new standalone module; both reference impls untouched (verified git show f3e6bdb997a touched only the 4 new files)."
  - item: "unit test on synthetic data proving no train/test label overlap"
    status: done
    note: "tests/test_walkforward_purged.py — 18 tests, label-overlap proofs in obs + calendar units; re-ran this session: 18/18 pass."
  - item: "Report docs/reports/edge-exhaust/walkforward-harness-<date>.md"
    status: done
    note: "docs/reports/edge-exhaust/walkforward-harness-2026-12-19.md present on master."
  - item: "Do NOT touch live ~/set-eval or ~/gold-eval paper ledgers"
    status: done
    note: "No writes outside the worktree; nothing under ~/set-eval or ~/gold-eval was read or modified."

## Recommendation for the board

The card spec is fully satisfied on master. The repeated post-merge
failures were provider flakes, not work gaps — no further dispatches
of this card are needed. If merge-sweep's verified gate needs a
fresh signal, this outcome doc + the 'no-op' comms line below is it;
otherwise the card can be moved doing→done/review by the operator.

lessons:
- A card whose deliverable merged hours ago can keep burning dispatch attempts on provider exit=1 flakes — before rebuilding, `git log --all --grep` / `git branch -a --contains` the suspected commit and check sibling dispatch-outcome docs; a verify-only pass + outcome-doc commit is the correct close.
- merge-sweep's "zero-commit" gate accepts either real commits OR a card comms line starting 'no-op: <reason>' — post the marker even when the work is already upstream.
- chaba pre-commit fast-test gate runs the whole tests/ dir when tests/ files are staged; on hosts missing pandas use CHABA_PRECOMMIT_TESTS=0 (documented opt-out) — tony-dell has pandas so it was not needed here.
