# Dispatch outcome — ada-voice edit-point drift on tony-dell

Card: `ada-voice-edit-point-drift-tony-dell-loc-20e9b3` (ADA-2060)
Date: 2026-12-08 · Runner: tony-macbook devin-dispatch · Target: tony-dell `~/CascadeProjects/ada-voice` (via ssh)

## What was found (state had moved since the card was filed)

**Drift 1 — main vs GitHub:** no longer a content divergence. Local `main` is
+5 / −0 vs `origin/main`; all 5 are content-free `Merge commit '<sha>'` nodes
made by Devin/Tony sessions on 2026-12-05/08 merging incoming GitHub commits
into local main. `git diff origin/main main` is **empty** — trees identical.
The card's original "+1/−4, 12 files differ" had self-merged away.

**Drift 2 — parked branch + WIP:** `ada-consult-pr12-edit @d073d8d`'s 5 commits
implement `backend/tools.d/ada_consult.py` **byte-identical** to upstream
(`git diff` empty). The ~894-line uncommitted WIP in `opencode/ada_mcp.py` +
`tests/test_opencode_ada_mcp_find_card.py` is an older draft of the
card-context/SSOT/lesson opencode tool surface — every `ada_*` tool name in it
already exists on `origin/main` in evolved form (upstream file is newer and
larger). No secrets in the diff.

## What was done

- WIP **salvaged, not discarded**: committed verbatim to new local branch
  `salvage/ada-consult-pr12-edit-wip-20261208` @`8911527` on tony-dell
  (local-only, not pushed per dispatch rail).
- Checkout **returned to `main` @`9321d80`, tree clean** (was parked on the
  stale feature branch with dirty files).
- Drift-1 graph reconcile is the explicit owner call in the card spec —
  raised board request `tony-dell-ada-voice-main-vs-github-conte-067051` with
  options + recommendation: **(a) reset local main to origin/main** (cleanest,
  no push, identical content — recommended) / (b) push the 5 merge commits to
  GitHub / (c) leave diverged.

## Result

- Drift 2: **resolved** — checkout on main, WIP preserved on a named branch.
- Drift 1: **pending one-word owner answer**; both remaining options are
  content-neutral (`git diff` is empty), deploy feed unaffected either way.

## How to verify

```
ssh tony-dell 'cd ~/CascadeProjects/ada-voice && git branch --show-current'   # -> main
ssh tony-dell 'cd ~/CascadeProjects/ada-voice && git status --porcelain | wc -l'  # -> 0
ssh tony-dell 'cd ~/CascadeProjects/ada-voice && git diff origin/main main | wc -l' # -> 0
ssh tony-dell 'cd ~/CascadeProjects/ada-voice && git log --oneline -1 salvage/ada-consult-pr12-edit-wip-20261208' # -> 8911527
```

Trail: `docs/ssot/jobs/mcp-tools/2026-12-08-ada-voice-edit-point-drift-tony-dell.yml`

lessons:
- Drift cards go stale within a day on the ada-voice edit point — sessions keep merging GitHub→local main; always re-probe live before acting.
- `git diff origin/main main` (tree diff) is the decisive check for graph-only divergence — empty means push-vs-reset is cosmetic, not a content decision.
- The ada-consult-pr12-edit WIP looked consult-related by branch name but the dirty diff was actually the opencode card-context tool surface — diff the dirty files, not just the branch.
