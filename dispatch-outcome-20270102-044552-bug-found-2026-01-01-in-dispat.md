# Dispatch outcome — iteration dry-run starvation (DRYRUN_MAX)

Card: `iteration-dry-run-starvation-dryrun-max-751ad3`
Date: 2027-01-02 · Host: tony-omen · Branch: `dispatch/20270102-044552-bug-found-2026-01-01-in-dispat`

## What was found

The reported bug was **already fixed and merged upstream** — PR #707 /
commit `12c746f125a` ("fix(iteration): rotate dry-run assess window +
clean-streak escalation (OPS-3956/3957)"). `scripts/board/dispatch_iteration.py`
`_actuation_dryrun` now rotates the `would-assess-drift` assessment window
by `iteration % len(assess)` before applying the `DRYRUN_MAX` cap, so every
finding is assessed within `ceil(n/DRYRUN_MAX)` ticks instead of the
deterministic plan-order head winning forever
(`scripts/board/dispatch_iteration.py:558-565`). The production unit
(`systemd/generated/tony_dell/dispatch-iteration-dryrun.service`) runs
`--once --dry-run` with `write_ledger=True`, so `iteration_no` increments
each tick and the rotation engages.

## What this dispatch changed

The existing regression test `test_dry_run_rotates_assess_window` did
**not** actually exercise the rotation: it used the module-default
`DRYRUN_MAX=5` against exactly 5 findings, so `len(assess) > DRYRUN_MAX`
was false and every finding was assessed on tick 1 — the test would pass
even with the rotation code removed.

Fix (commit `272681b0343`): patched `di.DRYRUN_MAX` to 3 inside the test
to mirror the production env `DISPATCH_ITERATION_DRYRUN_MAX=3`, keeping
5 findings (> cap). Verified the rotation engages: per-tick assessed sets
were {h1,h2,h3} / {h2,h3,h4} / {h0,h3,h4} — union covers all 5 findings
within 3 ticks; under the old fixed-order behavior every tick would have
assessed only {h0,h1,h2}.

`DRYRUN_MAX` raise was considered and deferred: rotation already
guarantees coverage, and a higher cap increases per-tick ansible `--check`
load against the unit's `TimeoutStartSec=1800`. Revisit only if assessment
latency (currently ≤ ceil(n/3) ticks) becomes a problem.

## Verification

- `python3 -m pytest tests/board/test_dispatch_iteration.py -x -q` → **99 passed**
- Manual probe with `DRYRUN_MAX=3`, 5 drift findings, 3 consecutive
  `run_once` ticks → all 5 ids received a `would_apply.playbook` result.

## spec_coverage

- item: "rotate the assessment window per tick (hash sort or persisted cursor) so each tick assesses the next slice"
  status: done
  note: "Already merged upstream in 12c746f125a (OPS-3956); rotation by iteration_no verified live in probe."
- item: "also consider raising DRYRUN_MAX since --check playbooks are read-only"
  status: done
  note: "Considered and deliberately deferred — rotation guarantees coverage; cap stays 3 to bound per-tick ansible load."
- item: "Done when: over N consecutive ticks every would-assess-drift item gets assessed at least once (test with >MAX findings)"
  status: done
  note: "test_dry_run_rotates_assess_window now patches DRYRUN_MAX=3 with 5 findings; 99/99 tests pass; per-tick rotation probed."

lessons:
- "A regression test that doesn't exceed the constant it tests is vacuous — test_dry_run_rotates_assess_window used MAX=5 default with exactly 5 findings, so the >MAX rotation branch never ran. Patch the cap to the production env value (3) when the scenario needs >cap."
- "Module-level env-read constants (DRYRUN_MAX) can be exercised in tests via unittest.mock.patch.object on the module — no subprocess/env gymnastics needed."
