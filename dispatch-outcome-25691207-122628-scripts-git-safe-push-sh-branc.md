# Dispatch outcome — git-safe-push-detached-head-empty-branch

## What changed
`scripts/git-safe-push.sh` — when `git branch --show-current` is empty
(detached HEAD, e.g. dispatch worktrees), the script no longer pushes an
empty branch name (`git push origin ''`) and burns all retries on
safe-pull. It now resolves a push target and pushes `HEAD:<target>`:

1. If `@{upstream}` resolves (detached HEAD with configured upstream),
   push `HEAD:<upstream-branch>` to that upstream's remote.
2. Else use the remote's default branch via
   `refs/remotes/<remote>/HEAD` symref (e.g. `origin/master` → `HEAD:master`).
3. If neither resolves, fail fast with:
   `detached HEAD and no upstream/default-branch target resolvable —
   push manually, e.g. 'git push origin HEAD:master'` (exit 1, no
   wasted pull cycles).

Normal branch path is unchanged (`PUSH_SPEC` = branch name, same
refspec semantics as before). Header comment documents the behavior.

## Verification
Scratch-repo test (local bare "origin", no network):

- Detached HEAD, `origin/HEAD -> origin/master` symref present:
  `pushed HEAD:master -> origin (attempt 1)` — commit landed on master.
- Detached HEAD, symref deleted, no upstream: exits 1 immediately with
  the clear manual-push message (no safe-pull loop).
- Normal branch (`feat`): `pushed feat -> origin (attempt 1)` —
  unchanged behavior.
- `bash -n` clean.

## How to verify on a real detached worktree
```
git checkout --detach HEAD   # in a scratch clone/worktree
<commit something>
scripts/git-safe-push.sh     # expect "pushed HEAD:master -> origin"
```

## Card comms
Progress + outcome posted to
`git-safe-push-detached-head-empty-branch` via board-api.

lessons:
- `git branch --show-current` is empty under detached HEAD — any script
  that pushes "$BRANCH" silently degrades to `git push origin ''`.
- Detached-HEAD push target can be recovered from
  `refs/remotes/<remote>/HEAD` symref without network access.
