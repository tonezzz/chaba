# Dispatch outcome — dispatch-auto-merge-fetch-retry (2026-12-05)

## What changed

`scripts/board/dispatch_repos.py` `close_out()` — the dispatch close-out
merge step. On a rejected `HEAD:<base>` push it now loops up to
`KANBAN_MERGE_PUSH_ATTEMPTS` (default 3) total attempts: fetch
`origin/<base>`, `reset --hard` the throwaway merge worktree to the new
tip, re-run `_merge_and_gate` (same `_merge_in` conflict policy — the
card-union driver for `docs/ssot/kanban/cards/*.yml` is untouched), and
push again. This replaces the previous single resync retry that let
OPS-1803/MEM-1812/OPS-1825 strand until merge-sweep.

- Result gains `merge_attempts`; comms notes say "merge push needed N
  attempts" on success-after-retry, and "push rejected after N
  attempt(s) — left for merge-sweep: <err>" on exhaustion.
- Conflicts/gate failures on any attempt return the same
  `conflicts`/`shadows`/`test_failures`/`error` keys as before —
  non-trivial conflicts still fall back to merge-sweep with the reason
  logged.
- Idempotent: a second close-out sees the landed head via the existing
  ancestor check → merged+noop, no double-merge.
- `scripts/devin/runner-tooling.manifest.json` pin bumped for
  dispatch_repos (pin contract gate requires it).

## Tests

`tests/board/test_dispatch_close_out.py`: new `_race_origin_master()`
helper wraps `dr.sh` to advance origin/master before each merge push —
deterministic non-FF rejections. Two new tests: retry-succeeds (+second
close_out is merged+noop) and exhaustion (merge_attempts ==
AUTO_MERGE_PUSH_ATTEMPTS, error names merge-sweep, branch still pushed).

Verified: 56/56 close-out tests, 48 merge-sweep, 15 tooling-contract,
46 stalled-claim, 16 worktree-gc — all OK (pytest-capable interpreter on
PATH; mn01 system python3 has no pytest so the fail-closed merge gate
holds merges there by design).

Evidence: `docs/ssot/jobs/infrastructure/2026-12-05-dispatch-auto-merge-fetch-retry.yml`

## How to verify

```
PATH=<pytest-venv>/bin:$PATH python3 -m unittest \
  discover -s tests/board -p test_dispatch_close_out.py
```

Or wait for the next real dispatch close-out race — card comms will show
"merge push needed N attempts" instead of "auto-merge not done: push:".

lessons:
- mn01 system python3 has no pytest — run board tests with a pytest venv on PATH or the merge test gate fails closed and 8 close-out tests go red for environmental reasons.
- Editing scripts/board/dispatch_repos.py requires bumping its sha256 in scripts/devin/runner-tooling.manifest.json in the same commit (pin_contract_gate + test_runner_tooling_contract enforce it).
- Deterministic non-FF testing: wrap dispatch_repos.sh and advance origin/master inside a `push ... HEAD:<base>` call — real git, no mocks of the merge itself.
