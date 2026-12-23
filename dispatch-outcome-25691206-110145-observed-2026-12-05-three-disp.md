# Dispatch outcome — dispatch-auto-merge-fetch-retry (attempt 2, 2026-12-06)

## What this session did

Attempt 1 (dispatch/20261205-163206-observed-2026-12-05-three-disp,
a1669c7e8d6) implemented the full fix but its own close-out auto-merge
lost the same origin/master race this card fixes — merge-sweep reported
conflicts in `reports/SSOT_OPTIMIZATION_WARNINGS.json` and
`tests/board/test_dispatch_close_out.py`, Tony answered "resolve — let
devin resolve and land it", and a manual merge-resolution commit landed
on the old branch… but the branch was never merged to origin/master.
The retry logic is therefore NOT on master yet.

This session carried the prior branch forward:

- Merged `a1669c7e8d6` (prior attempt's resolved branch tip) into this
  worktree's branch. Single conflict:
  `reports/SSOT_OPTIMIZATION_WARNINGS.json` (generated baseline drift —
  resolved by re-running `node scripts/ssot-optimize.mjs`, which
  regenerated the warnings baseline against the merged tree).
- Re-pinned `dispatch_repos` sha256 in
  `scripts/devin/runner-tooling.manifest.json` — the prior pin
  (77d7f47d…) was computed for the pre-merge source; merged source
  hashes to e0a4ed77… (separate commit 318ff2f3e28).
- No code changes beyond the carried-forward implementation; merge-card-yaml
  union semantics untouched.

## Carried-forward change (from attempt 1, verified here)

`scripts/board/dispatch_repos.py` `close_out()`: on non-FF push
rejection of `HEAD:<base>`, loops up to `KANBAN_MERGE_PUSH_ATTEMPTS`
(default 3) — fetch origin/<base>, reset --hard the throwaway merge
worktree to the new tip, re-run `_merge_and_gate` (same `_merge_in`
conflict policy, card-union driver untouched), push again. Exhaustion or
non-trivial conflict falls back to merge-sweep with the reason in card
comms; `merge_attempts` recorded; idempotent via existing ancestor
check (second close_out → merged+noop).

Tests: `tests/board/test_dispatch_close_out.py` `_race_origin_master()`
advances origin/master deterministically inside each merge push —
covers retry-success (+idempotent re-close) and exhaustion paths.

## Verified this session

- `pytest tests/board/test_dispatch_close_out.py` — 60 passed
- `pytest test_runner_tooling_contract test_dispatch_repos_registry
  test_dispatch_runner_resilience test_dispatch_wt_sweep` — 54 passed,
  15 subtests
- manifest pin == sha256(scripts/board/dispatch_repos.py) confirmed

## How to verify

```
python3 -m pytest tests/board/test_dispatch_close_out.py -x -q
python3 -c "import hashlib,json; m=json.load(open('scripts/devin/runner-tooling.manifest.json')); print(m['tools']['dispatch_repos']['sha256']==hashlib.sha256(open('scripts/board/dispatch_repos.py','rb').read()).hexdigest())"
```

Evidence: `docs/ssot/jobs/infrastructure/2026-12-05-dispatch-auto-merge-fetch-retry.yml`
(prior outcome doc: `dispatch-outcome-20261205-163206-observed-2026-12-05-three-disp.md`)

lessons:
- A dispatch branch resolved by a human/manual merge can still never reach master — always `git merge-base --is-ancestor <branch> origin/master` before assuming prior dispatch work landed.
- `reports/SSOT_OPTIMIZATION_WARNINGS.json` conflicts resolve cleanly by re-running `node scripts/ssot-optimize.mjs` on the merged tree (it is a generated baseline).
- After ANY merge that touches scripts/board/dispatch_repos.py, re-pin its sha256 in runner-tooling.manifest.json — the carried pin was stale post-merge.
- This very card's failure mode (close-out push losing the master race) is what the carried code fixes; attempt 1 died to the bug it was fixing.
