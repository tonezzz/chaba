# Dispatch outcome — iteration-apply-escalation-backoff-would-bfe3d0

Card: `iteration-apply-escalation-backoff-would-bfe3d0` (ref OPS-3927, parent OPS-3866)
Date: 2027-01-01, host mn01, worktree `dispatch-wt-20270101-225449-stage-2-apply-currently-refire`
Branch: `dispatch/20270101-225449-stage-2-apply-currently-refire` @ `5faa3b25f7d`

## Summary

The card's spec was **already implemented upstream** — commit
`ad28bdea7b9` "feat(board): apply escalation + canary drift findings
(OPS-3927/3928) (#684)" merged 2027-01-01 10:53 +0700, ~13 min after this
card was auto-filed (10:40). Verified every spec element live in
`scripts/board/dispatch_iteration.py`:

- `apply-state.json` per card under `~/.local/state/dispatch-iteration/`
  (`_load_apply_state`/`_save_apply_state`), keyed by card id with
  `{applies, fails, clean}` counters (lines ~402-418, 585-622).
- `APPLY_MAX=5` (`DISPATCH_ITERATION_APPLY_MAX`) and
  `APPLY_FAIL_MAX=3` (`DISPATCH_ITERATION_APPLY_FAIL_MAX`) streak caps
  (lines ~391-392); block gate at ~605-610.
- Blocked items record `apply_blocked` reason on `would_apply` +
  `p["apply_blocked"]=True`, then promote to `would-card` for human
  triage in `run_once` (lines ~1980-1987).
- `rc==0` resets the fail streak (`st["fails"]=0`, line ~619);
  `applies` increments only on rc==0.
- Armed in production by the `dispatch-iteration-dryrun` job
  (ssot.jobs.yml, tony_dell, 30min, `DISPATCH_ITERATION_APPLY_RUNNER_TOOLS=1`).

## What this dispatch changed

While verifying, found the three Stage-2 tests were **red on any host
without the ansible binary**: `run_playbook_apply` built argv and probed
`PATH` for the ansible executable *before* consulting an injected
`runner` — unlike `run_playbook_check`/`run_playbook_audit`, which only
resolve argv inside `if runner is None`. Injected-runner calls returned
`{"error": ...}` (no `rc`), which the streak logic counts as a failure.
Test-only impact (production always passes `runner=None`), but it made
the OPS-3927 escalation logic unverifiable off the ansible controller.

Commit `5faa3b25f7d`:

- `scripts/board/dispatch_iteration.py` — moved argv construction
  inside the `runner is None` branch (matches sibling functions).
- `tests/board/test_dispatch_iteration.py` — added the two missing
  escalation tests: `test_apply_escalation_blocks_after_apply_max`
  (5 successful-but-persistent applies -> blocked + would-card) and
  `test_apply_escalation_fail_streak_resets_on_rc0` (FAIL_MAX-1 fails,
  one rc=0, FAIL_MAX-1 fails -> never blocks).

## Verification

- `python3 -m unittest tests.board.test_dispatch_iteration` —
  **99 tests, OK** (was 97 tests / 3 failures before the fix).
- `python3 -m py_compile` clean on both files.

## Notes / observations (no action taken)

- `applies` is cumulative per card id and never resets — not even on a
  clean check. That is stricter than a literal "consecutive" reading
  (a later, unrelated drift episode on the same `runner-auto-<host>` id
  inherits the old count), but it is the Tony-approved OPS-3927
  semantics and errs toward human triage. Flagging in case a future
  card wants per-episode reset on `changed==0`.
- `apply-state.json` entries are never pruned; bounded by the small
  card-id space today.

spec_coverage:
  - item: "apply-state.json tracking per card: consecutive apply count + failure streak"
    status: done
    note: "pre-existing upstream (ad28bdea7b9): a_state[cid]={applies,fails,clean} in ~/.local/state/dispatch-iteration/apply-state.json"
  - item: "Block apply at APPLY_MAX=5 applies or FAIL_MAX=3 consecutive rc!=0"
    status: done
    note: "pre-existing upstream; APPLY_MAX/APPLY_FAIL_MAX env-tunable, defaults 5/3; gate at dispatch_iteration.py ~605"
  - item: "blocked items record apply_blocked reason and surface as would-card candidate for human triage"
    status: done
    note: "pre-existing upstream: would_apply.apply_blocked + verdict->would-card at ~1982-1987"
  - item: "Reset on rc==0"
    status: done
    note: "pre-existing upstream (fails=0 on apply rc==0); now test-covered by test_apply_escalation_fail_streak_resets_on_rc0"
  - item: "(gap found during verification) stage-2 apply tests red off-ansible hosts"
    status: done
    note: "fixed in 5faa3b25f7d — runner injection honored before PATH probe; +2 tests (APPLY_MAX block, fail-streak reset)"

lessons:
  - "dispatch_iteration.run_playbook_apply used to probe PATH for the ansible binary before consulting an injected runner — sibling run_playbook_check/run_playbook_audit only build argv when runner is None. Keep the three actuation runners structurally identical."
  - "CI repo-lint only gates a subset of tests/ — test_dispatch_iteration.py is not in the pytest gate, so stage-2 apply regressions can sit red for days; run the file locally when touching dispatch_iteration.py."
  - "Card auto-filed from an OPS spec can land minutes before the implementing PR merges — check git log -S/<spec keywords> before writing code; this card was a pure verify+hardening dispatch."
