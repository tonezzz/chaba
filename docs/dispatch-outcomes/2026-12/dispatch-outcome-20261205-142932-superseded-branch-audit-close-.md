# Dispatch outcome — superseded-branch-audit-content-diff-vs-552ebf

Card: superseded-branch-audit-content-diff-vs-552ebf (AUD-1806)
Branch: dispatch/20261205-142932-superseded-branch-audit-close-
Commit: c3c0fc7634a (committed on the dispatch branch; NOT pushed —
per dispatch rules the merge-sweep/auto-merge lands it)

## What changed

Phase 1 (report-only) of the superseded-branch audit — closes the
rev-count gap in devin-dispatch-prune:

- `scripts/ops/superseded-branch-audit.py` (new) — per repo per host,
  audits every local branch, `refs/remotes/origin/*` head and detached
  `dispatch-wt-*` worktree that is NOT an ancestor of
  `origin/<default>`, and classifies:
  `merged | superseded-by-content | genuinely-unmerged | dirty-worktree`.
  - superseded-by-content proof: `git merge-tree --write-tree` tree
    equality vs `origin/<default>^{tree}` (squash/rebase-safe) plus a
    bounded per-commit patch-id equivalence check. Evidence resolves
    the upstream commit + PR # when the landing is inside the scan cap.
  - dirty-worktree overrides the content class (uncommitted changes or
    unreadable status); `in_use`/`worktree_locked` flags mark active
    devin-task-* bindings (systemctl --user / launchctl — macOS-safe).
  - Repos from `$DISPATCH_DIR/repos.conf` → bundled
    `scripts/devin/dispatch-repos.conf` → built-in fallback (same
    precedence as the prune).
- `tests/ops/test_superseded_branch_audit.py` (new) — 7 tests over a
  synthetic bare-origin fixture covering all four classes + PR evidence.
- `docs/ssot/infrastructure/ssot.jobs.yml` — new weekly job
  `superseded-branch-audit` on tony_dell, tony_omen, mn01, idc02,
  idc03, con01, macbook: Sun 06:30 (after the 05:30 prune + jitter),
  timeout 30m, persistent.
- `systemd/generated/<host>/superseded-branch-audit.{service,timer}`
  rendered for all 7 hosts.
- `docs/ssot/jobs/ops/2026-12-05-superseded-branch-audit.yml` — job doc
  (classification semantics, safety gates, phase-2 boundary).

## Key design decision (perf)

`git cherry` recomputes upstream patch-ids PER REF and did not finish
on the chaba repo (>10 min, killed). Replaced with: merge-tree test
first (one git call, catches squash/rebase), then a per-commit
patch-id check against a SHARED upstream map built once per repo
(newest `--upstream-scan`=2000 commits of base). Whole mn01 audit:
~2 min for 493 refs across 2 repos.

## Verification

- `python3 -m unittest tests.ops.test_superseded_branch_audit` — 7/7 OK.
- Synthetic fixture: cherry-pick-equivalent → superseded (PR #333
  evidence), two-commit squash → superseded (PR #222 via
  combined-patch-id), real work → genuinely-unmerged, dirty worktree →
  dirty-worktree override.
- Live run on mn01 (`reports/branch-audit/latest.{json,md}`, gitignored):
  493 refs — 133 merged, 21 superseded-by-content, 337
  genuinely-unmerged (mostly stale origin/* heads), 2 dirty-worktree.
  Spot-verified `dispatch/20261205-113427-*` tree-equality manually;
  own worktree correctly flagged dirty + in_use.
- `python3 scripts/render-jobs.py --host mn01 --check` → OK 262 jobs.

## How to verify / next steps

- Re-run anywhere: `python3 scripts/ops/superseded-branch-audit.py -v`
  from a chaba checkout; digest at `reports/branch-audit/latest.md`.
- Units install via the normal jobs render/install path — NOT installed
  by this dispatch (no deploy per dispatch rules).
- PHASE 2 remains gated: auto-remove superseded-clean branches needs
  separate approval (same gates as existing prune: clean tree, 0
  unmerged commits by CONTENT, not protected, no running-process refs).

lessons:
- `git cherry` is unusable at fleet scale on long-diverged repos — it
  recomputes upstream patch-ids per ref; a shared per-repo patch-id map
  + `git merge-tree --write-tree` tree-equality is ~50x faster and
  strictly stronger for squash landings.
- `git merge-tree --write-tree A B` exit 0 + tree==A^{tree} is a
  correct, read-only "all of B's content already in A" proof (writes
  only unreachable odb objects).
- A same-second cherry-pick can produce the IDENTICAL commit sha
  (same tree/parent/message/author+committer timestamp) — test
  fixtures for "equivalent but different commit" must vary the
  committer date or message.
