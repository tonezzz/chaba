# Dispatch outcome — disk-remediate-worktree-actuator

Card: `disk-remediate-worktree-actuator` (OPS-0117). Branch
`dispatch/25691218-173915-two-changes-1-scripts-ops-git-`, 2 commits,
NOT pushed (dispatch close-out owns the merge).

## What changed

### `scripts/ops/git-worktree-gc.sh`
- **Pushed fast-path (new):** a CLEAN `dispatch-wt-*` worktree whose kanban
  card reads `column: done` or `action.verified: true` (matched via
  `dispatch/<tid>` / `devin-task-<tid>` in card comms under
  `docs/ssot/kanban/cards/`) AND whose HEAD sha appears in
  `git ls-remote origin` is removed regardless of age. This covers the
  squash-merge case the ancestor check can never catch — the commits
  provably live on the remote. `WT_GC_PUSHED_FP=0` opts out; the
  ls-remote result is fetched lazily once per repo and only when a
  candidate exists.
- **Repo coverage (spec item a):** `WT_GC_REPOS` unset now resolves to the
  dispatch-whitelist checkouts (chaba, ada-voice, sunsynk-power-flow-card,
  mddb-fork, gods-eye-view) PLUS every repo that owns a
  `~/CascadeProjects/dispatch-wt-*` worktree, discovered via
  `git rev-parse --git-common-dir`. Verified live: non-chaba worktrees
  (e.g. `ada-bridge` on idc02, `mddb-fork` in tests) are now swept.
- **Retention:** `WT_GC_DISPATCH_RETAIN_DAYS=3` applies to `dispatch-wt-*`
  only; all other worktrees keep `WT_GC_RETAIN_DAYS=7`.
- **`WT_GC_SAFE_ONLY=1` (new):** removal restricted to the two proof
  fast-paths — no age-based clean removal, no dirty salvage. This is the
  disk-remediate T2 contract: dirty/unmerged trees are never touched.
- `DRY_RUN=1` no longer expires `~/wt-salvage/*.tgz` (the salvage reaper
  was a real delete inside a report-only mode).

### `ansible/playbooks/disk-remediate.yml`
- New T2 block after the T1 tasks:
  - **Projection** (always runs when `disk_level` is `high|crit`, including
    `--check`): executes the GC script with `WT_GC_SAFE_ONLY=1 DRY_RUN=1`,
    prints the WOULD-RM list, `du -sk`s each candidate, and reports
    `WTGC_WOULD_RM` / `WTGC_PROJECTED_KIB` parsed into facts + debug +
    the post-remediation status JSON (`worktree_gc` block).
  - **Apply** (only when `disk_remediate_apply` AND level `high|crit` AND
    not check mode): runs the same script without DRY_RUN. `failed_when:
    false` — GC is best-effort.
- Header policy comment + assessment/post-remediation messages updated to
  reflect that T2 safe-only worktree GC is now automated; everything else
  T2/T3 remains human-escalated.

### `docs/ssot/infrastructure/ssot.jobs.yml` + `systemd/generated/*`
- `dispatch-wt-clean` name refreshed on all 5 hosts ("merged/pushed
  fast-paths, 7d/3d-dispatch retention") and units re-rendered —
  Description-only diff, verified via `render-jobs.py --host <h>`.

### `tests/ops/test_git_worktree_gc.py` (new)
- 6 pytest cases over a tmp `$HOME` + local bare origin (ls-remote works
  offline): merged-clean removal, pushed-clean removal (unmerged commit +
  pushed branch + done card), dirty-merged kept, safe-only keeps
  unmerged clean, pushed path requires settled card, repo auto-discovery
  for non-static repos. **All pass.**

## Verification

- `pytest tests/ops/test_git_worktree_gc.py` — 6 passed.
- `ansible-playbook --syntax-check` + `ansible-lint` — clean (only
  pre-existing warning classes).
- **idc02 live check** (`ansible-playbook --check --limit idc02`, host at
  level=crit 97%/10.9GiB): projection task ran, reported **24 WOULD-RM
  trees ≈ 10.1 GiB reclaimable**, apply task correctly skipped
  (`apply=False`). Independent manual dry-run of the new script on idc02
  produced the same WOULD-RM set plus one `SKIP pushed-unproven` (card
  settled but HEAD not on origin — correctly kept) and 90 `SKIP
  safe-only` (dirty/unmerged/young — human-escalated per policy).
- The apply path was NOT run — that's an operator decision on a live
  crit host (`-e disk_remediate_apply=true --limit idc02`).

## Notes / caveats

- The pushed fast-path reads card state from the repo checkout's
  `docs/ssot/kanban/cards/` — on job hosts that's the exec checkout,
  synced hourly by `chaba-repo-sync.timer`; a just-closed card may lag
  one sync cycle (conservative direction — keeps the tree longer).
- `git ls-remote origin` is per-repo once per run, only when a clean
  dispatch candidate exists.
- Running the playbook `--check` against idc02 executed the OLD script's
  salvage-expiry delete once (pre-existing DRY_RUN behavior, only
  removes >30d `~/wt-salvage` tars); the new script guards this.

lessons:
- Jinja parses `{#` inside shell `${#var[@]}` as a comment opener — ansible task args fail with "unbalanced jinja2 block"; count array elements via grep -c instead.
- `git worktree list` per repo covers worktrees anywhere on disk; discovering repo roots via `git -C <dispatch-wt> rev-parse --git-common-dir` auto-covers every dispatch-eligible repo without a static list.
- Card-settled check for dispatch worktrees: match `dispatch/<tid>`/`devin-task-<tid>` in card comms, then `column: done` or 2-indent `verified: true` under the `action:` block (awk section tracking).
- disk-remediate projection tasks need `check_mode: false` to run under `--check`; register+regex_findall parses marker lines cleanly.
