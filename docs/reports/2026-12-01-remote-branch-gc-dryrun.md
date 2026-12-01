# Remote branch GC — dry-run report (chaba origin)

Card: `gc-decision-1239-remote-branches-on-chab-5b2ba8` (OPS-1602)
Date: 2026-12-01 · Host: mn01 (dispatch worktree) · Author: devin-dispatch

## TL;DR

- When this session started, `git ls-remote --heads origin` showed **1243 heads**
  (matching the card's ~1239). **During the session the remote was pruned by an
  outside process: 1243 → 326 heads.** ~917 branches were deleted while this
  audit ran; the deletions are not attributable from this worktree (most likely
  the parent worktree-residue-audit session or a manual run — no card comms
  record it).
- Of the **325 surviving non-master heads**, classification against
  `origin/master` (full-history `git cherry`, patch-id equivalence):
  - **12 fully merged** — every commit patch-equivalent to master. Safe to delete.
    List: `reports/2026-12-01-remote-branch-gc-delete-candidates.txt`
  - **313 with unmerged patches** — keep/escalate. List:
    `reports/2026-12-01-remote-branch-gc-keep.txt`
- The card's premise ("most dispatch/* are merged-and-done residue") was true at
  capture time but is now stale — the residue was already collected. What remains
  is mostly *intentional* residue: `wip/*` (75, parked work-in-progress),
  `rescue/*` (14, created today as worktree-rescue snapshots), plus ~152
  `dispatch/*` branches carrying commits that never landed on master.

## Method

1. `git fetch origin '+refs/heads/*:refs/remotes/origin/*'` — required because
   this checkout's fetch refspec maps **master only**
   (`+refs/heads/master:refs/remotes/origin/master`), so a plain `git fetch`
   never sees the other heads.
2. `git fetch origin --unshallow` — the shared object store was a **shallow
   clone** (boundary ~2026-10-06). In shallow state both `merge-base
   --is-ancestor` and `git cherry` silently misclassify old branches
   (cherry returned empty → everything looked merged; is-ancestor failed →
   everything looked unmerged). Full history was required for a trustworthy
   dry-run. The unshallow is a one-time fix benefiting all worktrees of this
   clone.
3. Per head: `git cherry origin/master <sha>`; `+` lines = commits whose
   patch-id has no equivalent on master → unmerged. Run via
   `scripts/board/remote-branch-gc.py` (parallel, 16 workers, ~15 min under
   load).

## Caveats

- `git cherry` patch-equivalence can false-positive "unmerged" when a branch's
  content landed via conflict-resolved merge (patch-id differs). Spot checks
  showed the surviving `dispatch/*` unmerged commits include genuine work
  commits, not just checkpoint residue — but each keeper deserves a glance
  before any future deletion wave.
- The remote is a **moving target**: origin/master advances every few minutes
  (board-api commits) and merge-sweep lands dispatch branches continuously.
  Re-run `scripts/board/remote-branch-gc.py` for a fresh classification rather
  than trusting these lists after ~24h.
- `wip/` and `rescue/` prefixes appear to be deliberate parking/salvage
  namespaces — recommend excluding them from any GC by default.

## Recommendation

1. **Delete the 12 verified-merged branches** (list above) — or simply leave
  them; 12 refs cost nothing. Awaiting Tony's call (board request raised).
2. **Do not bulk-delete the 313 keepers.** The unmerged `dispatch/*` set is the
   real residue question: each branch is the only copy of session work that
   never landed. Triaging them is card-level work (map branch → card → decide
   land/discard), not a git operation.
3. **Prevent recurrence:** the fleet already self-prunes merged branches
   (evidenced by tonight's 1243→326). If that was the worktree-residue-audit
   session, the loop works — the remaining question is cadence for the
   *unmerged* tail, which needs the triage above, not deletion.
4. ada-voice origin (124 heads per card) was **out of scope** — different repo,
   no checkout in this worktree. Needs the same script run from an ada-voice
   clone.

## Files

- `scripts/board/remote-branch-gc.py` — reusable classifier + `--apply` deleter
  (refuses to delete while unmerged branches exist; batches of 100).
- Full keep-list (313 names) was generated to `reports/2026-12-01-remote-branch-gc-keep.txt`
  on the dispatch host — `reports/*` is gitignored, so regenerate anytime via
  `python3 scripts/board/remote-branch-gc.py --list-unmerged <file>`.

### The 12 verified-merged branches (safe-delete candidates)

```
dispatch/20261125-090427-goal-improve-devnest-throughpu
dispatch/20261125-090530-goal-give-ada-ocb-opencode-ses
dispatch/20261125-091036-focus-inbox-and-other-generate
dispatch/20261125-190949-macbook-15g-ram-already-has-ru
dispatch/20261126-192633-problem-observed-2026-11-09-re
dispatch/20261126-204859-follow-up-to-pr-187-claude-exe
feat/tony-dell-base
fix/20261127-runner-converge-dirty-guard
kk-external-backup
ops/restore-ssh-shell
wip/dispatch/20261126-204859-follow-up-to-pr-187-claude-exe
wt-ops1181
```
