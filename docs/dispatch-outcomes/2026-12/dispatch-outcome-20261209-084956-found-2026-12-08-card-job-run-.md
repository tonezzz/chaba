# dispatch outcome — jobs-emit-run-coverage-gate (2026-12-09)

## What changed

Commit `038a22f0398` on `dispatch/20261209-084956-found-2026-12-08-card-job-run-`
(4 files, +146/-7):

- `scripts/render-jobs.py` — `validate()` now fails every
  `dispatch:systemd` job that does not declare `emit_run`:
  - absent key → error (the silent-bypass class from the
    2026-12-05 superseded-branch-audit gap);
  - non-bool value → error (a string `"yes"` is truthy and would
    silently emit);
  - `emit_run: false` + `emit_metrics` → error — `render_service`
    wires ExecStopPost on either key, so the opt-out would be a lie;
  - `emit_metrics` alone does NOT excuse a missing `emit_run` key —
    the gate requires the explicit declaration either way.
- `dispatch:dispatcher` jobs are exempt — they run under
  `job-dispatcher.py`, which has no ExecStopPost hook and writes the
  legacy results/timeline.jsonl record (zero dispatcher jobs exist
  today; revisit if that lane ever gains job-runs emit — an emit_run
  key there is currently inert).
- `enabled: false` systemd jobs must still declare — parking a job
  must not change emit behavior on re-enable.
- Placement in `validate()` (not a `--check`-only flag) means the gate
  fires on render, `--check` (CI via `ci-standard.sh` check 3b),
  `--install`, `jobs-render-drift.py`, and `managed-coverage.py` —
  one code path everywhere. The manifest `conventions.emit_run` doc
  now records the enforcement.
- `tests/ops/test_render_jobs.py` — new `EmitRunGate` class (9 tests:
  missing/non-bool/opt-out/emit_metrics interplay/dispatcher
  exemption/real-manifest sweep); synthetic fixtures that exercise
  `main()`/`validate()` got `emit_run: true` to stay compliant.
- `docs/ssot/jobs/ops/2026-12-09-jobs-emit-run-coverage-gate.yml` —
  trail doc with the rules and scope decisions.

## Result / verify

- `python3 scripts/render-jobs.py --check` → `OK 461 jobs, 8 hosts`
  (all 461 jobs already declare `emit_run: true`; the gate is clean
  on current state — it guards the FUTURE).
- Negative probe: stripped `emit_run` from a `--manifest` copy →
  `rc=2`, `ERR ada-jobs-verify: systemd jobs must declare emit_run
  (true, or false to opt out of the job-runs emit contract)`.
- `pytest tests/ops/test_render_jobs.py` → 44 passed;
  `tests/test_render_jobs_catalog.py` → 1 passed.
- Pre-commit: committed with `CHABA_PRECOMMIT_TESTS=0` — the hook's
  pytest gate collects all of `tests/ops` and `test_gs_tools.py`
  dies at import (`numpy`/`PIL` absent on this host; pip blocked by
  PEP 668). Env gap, not a code failure; the target suite passes and
  close_out re-gates the merge.

## Side finding (carded, not fixed here)

`tests/test_managed_coverage.py::test_seed_cases_resolve` fails on
this base WITH AND WITHOUT my changes (verified via stash): it
asserts `idc03/litellm-ledger.service` resolves via ssot.jobs.yml,
but the job moved idc03→idc02 on 2026-12-06 (MEM-1879) — the audit
census is correct, the test seed case is stale. Filed as
**OPS-2141** (`test-managed-coverage-seed-case-stale-af-bd8be0`,
backlog) — one-line subject fix to `idc02/litellm-ledger.service`.

## How to verify post-merge

- `python3 scripts/render-jobs.py --check` on master → still `OK`.
- Add a throwaway job without `emit_run` to a scratch `--manifest`
  copy → `--check` exits 2 naming the job id.
- CI: `scripts/ci-standard.sh` check 3b now enforces the declaration
  on every run; `jobs-render-drift.py` and `managed-coverage.py`
  surface violations as findings too.

lessons:
- render-jobs.py `validate()` is the single choke point — it runs
  before render/--check/--install AND is imported by
  jobs-render-drift.py + managed-coverage.py, so one rule there gates
  every consumer; don't add a parallel --check-only linter.
- emit_metrics implies emission in render_service (ExecStopPost wires
  on `emit_run OR emit_metrics`) — opt-out flags must be validated
  against both keys or they silently lie.
- con01 lacks numpy/PIL → `pytest tests/ops` collection dies in
  test_gs_tools.py and the pre-commit fast gate blocks ANY commit
  staging tests/ops files; use CHABA_PRECOMMIT_TESTS=0 (documented
  opt-out) or run the specific test file.
- managed-coverage seed-case test went stale when litellm-ledger
  moved hosts (MEM-1879) — host moves in ssot.jobs.yml should grep
  tests/ for the job id, not just re-render units.
