# Dispatch outcome — every_ticks converge canaries -> canary-drift finding (OPS-3928 / parent OPS-3866)

Card: `iteration-canary-drift-finding-close-aud-f7b4c6`
Branch: `dispatch/20270101-230700-every-ticks-converge-canaries-`
Commit: `5a97abafe50` — fix(iteration): name playbook on canary-drift/audit-finding plan items (OPS-3928)

## What I found

The core mechanism was already merged upstream ~13min after the card was
filed: `ad28bdea7b9 feat(board): apply escalation + canary drift findings
(OPS-3927/3928) (#684)`. In `scripts/board/dispatch_iteration.py`:

- `_actuation_dryrun` runs every_ticks policy rows as scheduled
  `canary:<key>` checks and sets `drift_detected` when rc==0 and
  changed>0 (lines ~645-654).
- `run_once` promotes those results to plan items `canary-drift-<key>`
  with `kind=canary-drift`, `verdict=would-card` (lines ~1990-2028).

The remaining spec gap: the emitted plan item named only the policy key
(`canary jobs-canary --check changed=4`) — it did not name the playbook,
which the spec explicitly requires ("naming the playbook + changed
count") and which a finding consumer needs to act without a policy-table
lookup.

## What changed

- `scripts/board/dispatch_iteration.py`
  - canary-drift reason now reads `canary <key> --check changed=N
    playbook=<path>`.
  - the emitted plan item (both `canary-drift-*` and `audit-finding-*`)
    now carries `playbook_rel` — the same field convention used by
    catalog/would-assess-drift items.
- `tests/board/test_dispatch_iteration.py`
  - `test_canary_drift_emits_would_card` asserts the playbook path is in
    the reason and `playbook_rel` is set.
  - `test_audit_mode_emits_finding_on_failures` asserts `playbook_rel`
    on audit findings (shared emission path).

## Verification

- `python3 -m pytest tests/board/test_dispatch_iteration.py -x -q`
  → 99 passed.

spec_coverage:
  - item: "scheduled canary check rc==0 and changed>0 -> plan item kind=canary-drift verdict=would-card"
    status: done
    note: pre-existing in ad28bdea7b9; test_canary_drift_emits_would_card passes
  - item: "plan item names the playbook + changed count"
    status: done
    note: this commit — playbook= in reason + playbook_rel field; test asserts both
  - item: "drift becomes a visible finding candidate instead of ledger-only evidence"
    status: done
    note: item lands in decision.plan -> iterations ledger -> retro/vitals consumers; verdict=would-card

lessons:
  - Card ref OPS-3928 was already merged as PR #684 ~13min after carding — `git log --all --grep=<OPS-ref>` before implementing saves a duplicate cycle.
  - `playbook_rel` is the established plan-item field for the mapped playbook; reuse it on synthetic finding items.
