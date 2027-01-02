---
category: troubleshooting
status: verified
created: 2026-12-07
updated: 2027-01-02
source: auto-kb
---

# git-safe-pull untracked-collision scan — repo-sync death spiral

## What it is

`chaba-repo-sync.service` on tony-macbook timed out every cycle
(`TimeoutStartSec=300`) and the exec checkout fell 861 commits behind
`origin/master`, growing each cycle — a death spiral with no alert.

## Root cause (verified 2026-12-07)

`_resolve_untracked_collisions()` in `scripts/git-safe-pull.sh` ran
`git ls-files --error-unmatch` + `git show` **per ancestor path per
incoming path**. With an ~800-commit backlog (~41k incoming paths) that
is ~10^5 git process spawns — it never finished inside the 5-minute
timeout, so the checkout fell further behind every run.

## Fix (commit 78f9577f8c4, card OPS-2040)

- Batch-read `git ls-files -o -z` **once** into a bash associative array
  (covers ignored files too — same conservative coverage as the old
  per-path checks); ancestor checks are now pure shell lookups.
- Added `--no-renames` to the `git diff --name-only` incoming-path walk.
- Result: catch-up pull completed in ~23–40s.

## Reusable pattern

**Never spawn git (or any subprocess) per-path inside a loop over a
large path set in shell sync scripts** — batch into memory first. The
same class applies to any "walk ancestors per file" logic.

## Residuals / gaps

- Killed git ops left ~20 stale `tmp_pack_*` files (~3.4 GB) in
  `.git/objects/pack` — cleaned manually; no auto-cleanup exists yet.
- Detection gap: a oneshot unit failing every cycle produced no alert —
  exec-checkout staleness is invisible until someone looks.

## References

- Fix: commit `78f9577f8c4` (`scripts/git-safe-pull.sh`)
- Card: OPS-2040 (`safe-pull-untracked-scan-wedge`, done)
- Related (different root cause): `auto-kb-20261126-verified-root-cause-when-a-served-chaba-checkout-i.md`
