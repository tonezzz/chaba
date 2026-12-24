# Dispatch outcome — gc-decision-1239-remote-branches-on-chab-5b2ba8

## What happened

Dry-run classification of chaba origin remote heads, per card spec. Key events:

1. Session started with 1243 remote heads (card said ~1239 — accurate).
2. This checkout's fetch refspec maps **master only** — a plain `git fetch`
   never sees other heads; needed
   `git fetch origin '+refs/heads/*:refs/remotes/origin/*'`.
3. The shared object store was a **shallow clone** (boundary ~2026-10-06).
   Both `merge-base --is-ancestor` and `git cherry` silently misclassify old
   branches in shallow state — first pass produced garbage (18 "merged" /
   1227 "unmerged", then 1241 "merged" via empty cherry output). Fixed with
   `git fetch origin --unshallow` (one-time; benefits all worktrees).
4. **Mid-audit, an outside process pruned the remote: 1243 → 326 heads.**
   ~917 branches deleted while this session ran; not attributable from the
   worktree (likely the parent worktree-residue-audit session or a manual
   run). No card comms record it.
5. Final classification of the 325 surviving non-master heads via
   `git cherry origin/master` (patch-id equivalence, 16-way parallel):
   - **12 fully merged** — safe-delete candidates (list embedded in report).
   - **313 with unmerged patches** — keep/escalate. Breakdown: 152 dispatch/*,
     75 wip/*, 20 feat/*, 18 fix/*, 14 rescue/* (created today — deliberate
     worktree-rescue snapshots), plus docs/chore/ada/ops/misc.

## Result

- **No deletions performed** (destructive remote op — card required explicit
  go-ahead). Board request `dry-run-done-remote-already-self-pruned-4a7b3a`
  raised asking whether to delete the 12 verified-merged branches.
- Card premise ("most dispatch/* are merged residue") was true at capture but
  is now stale — the residue was already collected by the outside prune. The
  real remaining question is triage of ~152 unmerged dispatch branches
  (land-or-discard per card), which is card-level work, not a git op.
- ada-voice origin (124 heads per card) out of scope — different repo, no
  checkout here.

## Deliverables (committed on this dispatch branch)

- `docs/reports/2026-12-01-remote-branch-gc-dryrun.md` — full report + the 12
  safe-delete branch names.
- `scripts/board/remote-branch-gc.py` — reusable classifier; `--apply` deletes
  merged branches in batches of 100 and refuses while unmerged exist.
- Local-only (gitignored `reports/`): `reports/2026-12-01-remote-branch-gc-keep.txt`
  (313 names) and `...-delete-candidates.txt` (12 names) on the dispatch host.

## How to verify

- `git ls-remote --heads origin | wc -l` → ~326 (was 1243 at session start).
- `python3 scripts/board/remote-branch-gc.py` → re-classifies live remote
  (~15 min under load; remote moves constantly).
- Card comms on `gc-decision-1239-remote-branches-on-chab-5b2ba8` have the
  summary + open request.

lessons:
- Job checkouts' fetch refspec may map master only — `git ls-remote` counts and local remote-tracking refs diverge silently; always `git fetch origin '+refs/heads/*:refs/remotes/origin/*'` before branch audits.
- Shallow clones make `git cherry`/`merge-base --is-ancestor` silently wrong for pre-boundary branches (empty cherry output = false "merged"); check `git rev-parse --is-shallow-repository` before any ancestry classification.
- Remote branch counts are a moving target — an outside prune deleted ~900 heads mid-audit; snapshot `ls-remote` at start AND end, and re-verify "merged" lists before acting.
- `reports/*` is gitignored in chaba — durable reports belong in `docs/reports/`; put regenerable lists in reports/ and embed small ones in the doc.
