# Dispatch outcome — test-managed-coverage seed case stale after litellm-ledger move

Card: `test-managed-coverage-seed-case-stale-af-bd8be0` (ref OPS-2141)
Branch: `dispatch/20261210-101141-found-2026-12-09-during-jobs-e`

## What was wrong

`tests/test_managed_coverage.py::test_seed_cases_resolve` asserted
`idc03/litellm-ledger.service` resolves with detail containing
`ssot.jobs.yml`. After the MEM-1879 gateway/job move idc03->idc02
(2026-12-06) the subject still resolves OK but via a different path:
`stacks artifact stacks/idc03/litellm/litellm-ledger.service` — the kept
leftover file under `stacks/idc03/litellm/` (disabled on-host, still
referenced by `deploy.sh`). Reproduced on clean HEAD before editing:
`assert 'ssot.jobs.yml' in "stacks artifact stacks/idc03/litellm/..."`.

## What changed

`tests/test_managed_coverage.py` — `test_seed_cases_resolve` only:

- Jobs-rendered seed moved to the live pair: `idc02/litellm-ledger.service`
  + `idc02/litellm-ledger.timer`, both asserted OK with
  `ssot.jobs.yml` in detail (rendered-unit path (a)).
- idc03 leftovers pinned to their real post-move resolution:
  `idc03/litellm-ledger.{service,timer}` stay OK via the stacks artifact
  and explicitly assert `ssot.jobs.yml` is NOT the resolver.
- Moved idc03 units with no leftover artifact
  (`litellm-restart.timer`, `litellm-budget-watch.timer`,
  `litellm-spend-hook.service`) asserted WARN — the unmanaged tail by
  design, never FAIL.

Note on the card's optional clause ("assert the idc03 inactive-marker
entries resolve via unmanaged markers"): the idc03 entries carry
`expected_state: inactive` + MOVED notes but no `managed:false`/
`unmanaged_reason` escape-hatch fields, and the audit file is correct as
is per the card spec. Two of the moved units still have kept stacks
files (resolve OK as artifacts); the rest land in the WARN tail. The test
now pins that actual state instead of a marker path that does not exist.

## Result / verification

- `python3 -m pytest tests/test_managed_coverage.py` — 4 passed
  (was 1 failed / 3 passed before the change).
- `python3 scripts/ops/managed-coverage.py --repo . --json` confirms:
  idc02 litellm-ledger pair -> `rendered ssot.jobs.yml unit`; idc03
  ledger pair -> `stacks artifact`; restart/budget-watch/spend-hook on
  idc03 -> WARN.

## Files

- `tests/test_managed_coverage.py` (modified)
- `dispatch-outcome-20261210-101141-found-2026-12-09-during-jobs-e.md` (this file)

lessons:
- managed-coverage resolves kept-but-disabled leftover files under stacks/<host>/ as managed artifacts — a "moved" unit can stay OK on the old host via its leftover file; check the finding `detail` path, not just severity.
- ssot.audit.hosts.yml moved-unit entries use expected_state:inactive + note, not managed:false/unmanaged_reason — tests asserting the escape-hatch path will not match reality.
