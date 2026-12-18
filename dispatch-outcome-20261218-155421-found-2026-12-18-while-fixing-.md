# Dispatch outcome — served-checkout-divergence-idc03

## What was found

The idc03 served checkout (`~/CascadeProjects/chaba-tony-dell`) had diverged
to **+2241 / −294** vs origin/master. Root cause was not a push-failure loop:

- On **2026-12-15 23:30**, git-safe-pull's rebase succeeded but the autostash
  pop conflicted on a non-generated path
  (`docs/reports/assessments/index-2026-12-15.md`). The contested side was
  preserved as `.local-conflict-*` and the stash retained — but the pop left
  **414 files staged** in the index (focus-inbox deletions, lesson-audit adds,
  plus out-of-scope `scripts/`, `stacks/`, `docs/reports/` paths).
- `scripts/board/kanban-commit.sh`'s stale-write guard refuses **before** its
  pull/push phase. Every 15-min tick since then exited 1 with
  `REFUSING to commit — out-of-scope staged`, so the checkout never fetched,
  rebased, or pushed — while board-api kept committing card writes locally
  (~700 commits/day of pileup). Journal signature confirmed via
  `journalctl --user -u kanban-commit.service`.

## What was done (all on idc03, served checkout)

1. Stopped `kanban-commit.timer` during surgery (restarted after).
2. `git reset` (mixed) — unstaged all 414 index entries; worktree untouched,
   no content lost.
3. Ran `scripts/board/kanban-commit.sh` manually: it committed pending
   generated paths, `git-safe-pull` rebased ~2255 local commits onto
   origin/master (card-union merge driver absorbed card YAML conflicts), and
   pushed `6aa92d2d2b4..87a91d59520 master -> master`.
4. `chaba-board-api.service` auto-restarted at 16:00:17 +07 because
   `board-api.py` changed in the pull.
5. Restarted `kanban-commit.timer`; the 16:01 tick completed a full
   pull+push cycle (`96a12016c6e..96e8587f00a`) — the loop is healthy again.
6. Hygiene: removed `.git/gc.log` (gc was failing on pruned-commit reflog
   refs) and ~700 stale `.git/objects/**/tmp_*` files from interrupted
   fetches.

## Verification

- `git status -sb`: behind=0; ahead = only normal post-push board-api commits.
- `git merge-base --is-ancestor ae48b537ebf HEAD` → OPS-2612 fix is in.
- **OPS-2612 verified live via /card-set**: POST to
  `timer-alert-idc03-gmail-mail-watch` (done card) returned
  `stale envelope dropped (lane_envelope, agent_profile, task_class,
target_host, artifact)` — `_drop_stale_lane_envelope` is live on served code.
- `chaba-board-api.service` active, `Result=success`.
- `kanban-commit.timer` active; next tick 16:16 +07.

## Follow-ups / notes

- Prevention wiring is already carded as OPS-0085
  (checkout-divergence-alarm-wiring) — this incident is the evidence for it.
- `stash@{0}` "autostash" (2026-12-15) is retained; its only contested file is
  preserved as `.local-conflict-*` — safe to drop after review.
- `docs/reports/assessments/*.md` remain modified-unstaged in the served tree
  (producer-owned, outside kanban-commit scope — pre-existing condition).
- Suggested hardening (recorded in the jobs doc): run the pull phase even
  when the commit guard refuses, so a staged-index wedge can never again
  block convergence — the pull is what heals divergence.

Trail doc: `docs/ssot/jobs/ops/2026-12-18-served-checkout-divergence-idc03.yml`

lessons:
- kanban-commit's stale-write guard exits BEFORE pull/push — any staged-index wedge silently freezes convergence while board-api keeps committing locally; divergence alarms must watch ahead/behind, not just commit failures.
- A failed `git pull --rebase --autostash` pop can leave hundreds of files staged; `git reset` (mixed) is the safe unstick — worktree content is preserved.
- `journalctl --user -u kanban-commit.service` on idc03 needs `XDG_RUNTIME_DIR=/run/user/1000` over non-login SSH or it returns "No entries".
- Huge-count rebases of board-api auto-commits converge fine via the card-union driver — don't fear the +2000-commit replay; git-safe-pull handles it in ~1 min when conflicts are card/generated only.
