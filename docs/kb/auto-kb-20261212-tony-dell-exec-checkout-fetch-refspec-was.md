---
category: troubleshooting
status: verified
created: 2026-12-12
source: auto-kb
---

# tony-dell exec checkout fetch refspec — master-only clone artifact, now full

## What it is

- `~/CascadeProjects/chaba` on tony-dell (role=exec) was cloned with a
  master-only fetch refspec: `+refs/heads/master:refs/remotes/origin/master`.
  This is a single-branch-clone artifact, not intentional config — it was
  already documented as a known limitation in
  `docs/reports/2026-12-01-remote-branch-gc-dryrun.md`.

## Symptom / root cause

- `git fetch origin` only ever updated `origin/master`. Non-master branches
  pushed to origin were invisible locally — e.g. `ops/kasset-set-export-runbook`
  could not be fetched/merged without an explicit
  `git fetch origin <branch>:FETCH_HEAD`. `git branch -r` showed a stale,
  partial view (~1,140 outdated tracking refs accumulated historically).

## Fix applied 2026-12-12

- `git config --unset-all remote.origin.fetch` then
  `git config --add remote.origin.fetch "+refs/heads/*:refs/remotes/origin/*"`
  — matches the `chaba-tony-dell` mirror checkout, which already runs the
  full refspec.
- Deleted ~1,100 stale `refs/remotes/origin/*` tracking refs that no longer
  matched reality, then `git fetch origin` repopulated 372 current remote
  branches (incl. 311 `dispatch/*`, 14 `wip/*`).
- Refspec lives in `.git/config`, shared by all linked worktrees of the
  clone; persists across fetch/pull. Reverts only if the repo is re-cloned
  with `--single-branch`/`--branch`.

## Dependency warning

- `scripts/ops/superseded-branch-audit.py` (daily 06:32 timer on tony-dell)
  classifies remote heads by scanning `refs/remotes/origin/*` — ANY narrowed
  fetch refspec silently shrinks its coverage to the fetched prefixes.
  Do not narrow this checkout's refspec without patching that script first
  (it would need `git ls-remote` + on-demand fetch, like
  `scripts/board/remote-branch-gc.py` already does).
- `scripts/board/remote-branch-gc.py` is refspec-safe: it uses
  `git ls-remote --heads origin` as the authoritative list and exits with a
  warning if local tracking refs are missing.
- `scripts/render-board.py` and `scripts/worktree-sync.py` use local
  `refs/heads/*`, unaffected.

## Verify

```bash
git -C ~/CascadeProjects/chaba config --get-all remote.origin.fetch
git -C ~/CascadeProjects/chaba branch -r | wc -l   # ~372 after fix
git -C ~/CascadeProjects/chaba rev-parse --verify origin/master
```

## Related Documentation

- `docs/reports/2026-12-01-remote-branch-gc-dryrun.md` — original note of the
  master-only limitation (now resolved).
- `scripts/board/remote-branch-gc.py` — refspec-safe remote-head classifier.

## Tags

- **auto-generated**: Automatically created KB entry
- **git**: fetch refspec / remote-tracking refs
- **tony-dell**: host scope
