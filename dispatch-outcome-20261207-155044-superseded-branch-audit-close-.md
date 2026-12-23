# Dispatch outcome — superseded-branch-audit-content-diff-vs-552ebf (attempt 2)

## What this run did

Attempt 1 (mn01, 2026-12-05) completed the phase-1 deliverable on
`dispatch/20261205-142932-superseded-branch-audit-close-` (commits c3c0fc7634a
+ checkpoint ba4a331bb94) but merge-sweep could not land it: the branch
conflicted with origin/master on `docs/ssot/infrastructure/ssot.jobs.yml`
(the file grew ~2600 lines since; the `merge-jobs-yaml` driver refused to
auto-merge "divergence outside jobs: entries"). Tony answered the
merge-conflict request: "resolve — let devin resolve the conflict and land
it".

This run cherry-picked both prior commits onto current origin/master and
resolved the conflict manually:

- `976e7a35a8a` — the audit itself (cherry-pick of c3c0fc7634a). For
  ssot.jobs.yml I took master's (ours) file and spliced the 7
  `superseded-branch-audit` job entries (tony_dell, tony_omen, mn01,
  idc02, idc03, con01, macbook — Sun 06:30 weekly, report-only) back in
  before `related_files:`. YAML parses clean.
- `08ea36b3e99` — prior session's dispatch-outcome doc (evidence trail).

No new code was written; the deliverable is the landed prior work.

## Deliverables (all committed on this dispatch branch)

- `scripts/ops/superseded-branch-audit.py` — content-diff audit: classifies
  every non-ancestor local branch, `origin/*` head and detached
  `dispatch-wt-*` worktree as `merged | superseded-by-content |
  genuinely-unmerged | dirty-worktree`, with upstream-commit/PR evidence.
  Proof: `git merge-tree --write-tree` tree-equality (squash-safe) +
  bounded per-commit patch-id map shared per repo.
- `tests/ops/test_superseded_branch_audit.py` — 7 tests, all pass.
- `docs/ssot/infrastructure/ssot.jobs.yml` — 7 weekly job declarations.
- `systemd/generated/<host>/superseded-branch-audit.{service,timer}` —
  rendered units for all 7 dispatch hosts.
- `docs/ssot/jobs/ops/2026-12-05-superseded-branch-audit.yml` — job spec.
- Reports land in gitignored `reports/branch-audit/latest.{json,md}`.

Phase 2 (auto-remove superseded-clean branches) remains gated on separate
approval, per card spec.

## Verification

- `python3 -m pytest tests/ops/test_superseded_branch_audit.py` — 7 passed.
- `python3 -m py_compile scripts/ops/superseded-branch-audit.py` — OK.
- `python3 scripts/render-jobs.py --host <h> --ids superseded-branch-audit --check`
  — OK for all 7 hosts (committed units match manifest).
- Live smoke on con01: `superseded-branch-audit.py --repo chaba
  --local-only --no-fetch` — 12 refs audited, wrote
  `/tmp/branch-audit-smoke/latest.{json,md}` with per-ref class/method/
  superseded_by evidence. Attempt-1's fuller mn01 run covered 493 refs,
  21 superseded-by-content candidates.

## How to verify after merge

`git log origin/master --oneline | grep superseded` should show the audit
commit; `ls scripts/ops/superseded-branch-audit.py` and
`python3 scripts/render-jobs.py --host idc03 --ids superseded-branch-audit --check`.

lessons:
- merge-jobs-yaml driver leaves UU with NO conflict markers in the working
  file — resolve by extracting stage-3 (`:3:`) added block and splicing
  into stage-2 (`:2:`) file at the right anchor, then `git add` +
  `cherry-pick --continue`.
- When re-landing a prior dispatch branch, cherry-pick each commit
  individually (not `git merge`) so the ssot.jobs.yml conflict surfaces as
  a normal content conflict you can resolve by hand.
- `superseded-branch-audit.py` on the big chaba checkout takes ~5-8 min
  even with `--local-only --no-fetch`; budget timeouts accordingly (the
  30m unit timeout is fine; a 240s smoke timeout is not).
