# Dispatch outcome — ada-voice stranded dispatch branch 5055f33 (spec-gap remainder)

Card: `ada-voice-stranded-dispatch-branch-5055f33-spec-gap`
Branch: `dispatch/20261220-101220-remainder-of-ada-voice-strande`
Host: tony-omen

## Task

Single uncovered spec item from the parent card: **merge 5055f33 into
ada-voice main**. The earlier dispatch
(`20261220-091548-origin-branch-ada-voice-dispat`) chose the spec's
"extend sweep_stranded_branches" option and declared this item
`partial` — the new `_merge_verified_strand` lane was verified
end-to-end on live data but had not yet landed the branch itself.

## What was found

- ada-voice `origin/main` was still `f23ebd6` — unchanged since the
  earlier dispatch's survey ~1.5h prior; the merge-sweep auto-lane had
  not fired (its chaba-side change still needs to merge + deploy on
  idc03 first).
- Branch `dispatch/20261219-131111-repo-ada-voice-idc02-cascadepr` @
  `5055f33` present on ada-voice origin; exactly one commit ahead of
  merge-base `6d720f1` (origin/main~2), so a real merge commit was
  required (not ff).
- Local `~/CascadeProjects/ada-voice` on tony-omen sits on `main` at
  `c6bb041` (behind origin, plus a pre-existing dirty
  `backend/openrouter_provider.py`) — left untouched; work was done in
  a detached worktree per the `./ada-voice-wt` convention.

## What changed

- Created `./ada-voice-wt` worktree (ada-voice repo, detached at
  `origin/main` = `f23ebd6`).
- `git merge --no-ff 5055f33` → clean merge (matches the earlier
  `git merge-tree` prediction), merge commit **`016a04b`**.
- Pre-push verification: `pytest tests/test_ocb_eval.py
  tests/test_opencode_ada_mcp_mddb_retry.py` → **14 passed** (matches
  the original dispatch's verified evidence).
- Pushed `HEAD:refs/heads/main` via ssh alias
  `git@github.com-ada-pi:tonezzz/ada-voice.git` (https+gh credential
  helper has no token on this host) → `f23ebd6..016a04b`.
- Post-push: `git merge-base --is-ancestor 5055f33 origin/main` →
  true; `origin/main` = `016a04b`.
- Removed the `./ada-voice-wt` worktree afterwards — nothing local
  depends on it; the commit lives on origin.

No chaba-repo code changed; the only artifact is this outcome doc.

## How it lands / what happens next

- idc02's ocb-eval staging checkout picks up `016a04b` on its next
  `git pull --ff-only` — the degraded-not-fail layer
  (`_post_with_retry` + `_infra_error`) is now on main.
- idc03 production deploy is a separate gated step
  (`deploy-ada.sh`) — NOT run here (no deploy authority in this
  dispatch; spec asked only for the merge).
- merge-sweep's new `_merge_verified_strand` lane will later find
  `5055f33` already an ancestor of ada-voice `origin/main` → clean
  no-op. No double-merge risk.

## spec_coverage

```yaml
spec_coverage:
  - item: "merge 5055f33 into ada-voice main"
    status: done
    note: "merge commit 016a04b pushed to ada-voice origin/main
      (f23ebd6..016a04b); 5055f33 confirmed ancestor post-push;
      14/14 touched tests pass"
```

lessons:
- Foreign-repo merge tasks on tony-omen: push via
  `git@github.com-ada-pi:tonezzz/ada-voice.git` — the https origin's gh
  credential helper has no token here ("Invalid username or token").
- `./ada-voice-wt` is gitignored in the chaba worktree (not a gitlink
  here) — safe to `git worktree add`/`remove` inside a dispatch
  worktree; remove it when done so worktree lists stay clean.
- When the parent card's spec offers "do X OR extend the tooling",
  a spec-gap remainder can still name the concrete outcome (X) —
  check whether the tooling path has actually landed the artifact
  before assuming it's handled; here it hadn't fired yet.
