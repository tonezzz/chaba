# Dispatch outcome — dispatch-repos-ownership-and-routing-ssot (attempt 3)

## What I found

The card's substance had **already landed on master** via commit
`0ff549892f4` ("wip: salvage dispatch 213353 repo registry") — a rescue
merge picked up attempt 1's dirty-worktree files from mn01:

- `scripts/board/dispatch_repos.py` — `REPO_META` + `repo_domains()` +
  `repo_domain()` with domain/keywords/description per whitelisted repo.
- `scripts/ops/backlog-spec-enrich.py` — `repo_directory()` builds the
  spec prompt's repo pick-list from `repo_domains()`; prompt forbids
  repo-choice asks.
- `docs/ssot/infrastructure/ssot.repos.yml` — SSOT mirror + whitelist
  audit (ada-ocb/open-jev/tony-projects/trade are not git repos → not
  added; ans-fleet consolidated into chaba/ansible; devin-kb n/a).
- `tests/board/test_dispatch_repos_registry.py` — in the REPO_TESTS
  merge gate; asserts conf/builtin/REPO_META/ssot.repos.yml parity.

Attempt 2's pushed commit `47b8cf8a` was a **parallel rewrite** of the
same feature (slug domains, `repo_pick_list()`, `unclassified`
fallback). Cherry-picking it produced a file with two `REPO_META`
definitions and conflicted in 3 files. Tony answered both merge-conflict
requests: "resolve — let devin resolve the conflict and land it ★".

## What I did

Resolved by keeping master's landed implementation and cherry-picking
only attempt-2's genuinely additive deltas onto this worktree's branch
`dispatch/20261206-124216-goal-eliminate-ambiguous-which` (commit
`a4f5b2ee9d7`, pushed to origin):

- `scripts/devin/dispatch-repos.conf` — added the `ada-pi` alias line
  (→ ada-voice path, main). Attempt-2's sync_check found con01's
  installed repos.conf already carried it: the canonical file was the
  drifted side.
- `scripts/devin/devin-dispatch.sh` — no-conf bash fallback gained
  `gods-eye-view` + `ada-pi` (it was missing both).
- `scripts/devin/runner-tooling.manifest.json` — `devin_dispatch` pin
  updated to the new script's sha256 (verified by `sha256sum`);
  `dispatch_repos` pin kept at master's value (file unchanged).
- `tests/board/test_dispatch_repos_registry.py` — conf/builtin
  comparisons now canonicalize names via `dr.canon_repo()` so alias
  lines don't count as extra repos.
- `docs/ssot/infrastructure/ssot.repos.yml` — `last_updated` bump +
  `sync.alias_note` recording the drift resolution.
- Dropped attempt-2's `tests/board/test_dispatch_repo_domains.py` — it
  was coupled to the superseded rewrite (`repo_pick_list`, `bse._dr`,
  `{repo_list}` prompt slot) and would fail against the landed API;
  the registry test already covers the contract and is in the merge
  gate.

## Verification

```
/tmp/pytest-venv/bin/python -m pytest \
  tests/board/test_dispatch_repos_registry.py \
  tests/ops/test_backlog_spec_enrich.py \
  tests/board/test_runner_tooling_contract.py -x -q
# 30 passed, 15 subtests passed
```

`git diff origin/master` = the 6-file delta above; no conflict markers;
branch pushed. Merge-sweep should now land it cleanly (it is
master + 1 commit).

## How to verify after merge

- `python3 -c "import sys; sys.path.insert(0,'scripts/board');
  import dispatch_repos as d; print(d.repo_domains())"` shows the
  5-repo domain map (+ ada-pi alias when conf is installed).
- `grep ada-pi scripts/devin/dispatch-repos.conf` shows the alias line.
- Re-run the three pytest files above.

lessons:
- Salvage merges can land a dispatch's work on master while the
  original branch still exists — always `git log` the touched paths on
  origin/master before re-doing or cherry-picking prior attempt work;
  a parallel rewrite conflicts semantically even when git merges
  cleanly (duplicate REPO_META defs — the second silently wins).
- Auto-merged "clean" cherry-picks of two implementations of the same
  feature need a manual review pass: grep for duplicate top-level defs.
- runner-tooling.manifest.json pins must be recomputed with sha256sum
  against the FINAL file after conflict resolution, not picked from
  either side.
- repos.conf alias lines (ada-pi) break naive set-equality sync tests —
  canonicalize via canon_repo() before comparing.
