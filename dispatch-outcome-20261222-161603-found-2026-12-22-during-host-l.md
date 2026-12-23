# Dispatch outcome — git-reflog-pruned-commits-warning-storm-idc03

Card: `git-reflog-pruned-commits-warning-storm-idc03` (OPS-3038 follow-up)
Date: 2026-12-22 · Runner: con01 · Commit: `9b360f25a59` on
`dispatch/20261222-161603-found-2026-12-22-during-host-l`
Trail doc: `docs/ssot/jobs/infrastructure/2026-12-22-git-reflog-pruned-commits.yml`

## What was found

**Timeline correction:** the corruption predates the card's 12-20 window.
The served-checkout-divergence dispatch outcome
(`dispatch-outcome-20261218-155421`) records gc ALREADY failing on
"pruned-commit reflog refs" on **12-18 ~16:00 ICT** — inside the
12-15→12-18 divergence + idc03 disk-full cleanup window. The 12-20
06:03 "first seen" is when kanban-commit's refused-pull streak ended
and git ops resumed en masse.

**Root cause (bounded, not fully provable):** objects were deleted
while reflogs still referenced them — by something OUTSIDE git's
reachability. Verified on git 2.43.0 (idc03 = con01, same version):
- `git prune --expire=now`, `git repack -ad`, `git gc` all preserve
  reflog-referenced objects — no git command creates this state.
- No `gc.reflogExpire`/`gc.pruneExpire`/`maintenance.*` config on
  idc03 (repo + ~/.gitconfig + /etc/gitconfig).
- `git-safe-pull.sh` fetch has no `--prune`; no repo script/ansible
  playbook runs object-level git ops.
- Failure shape (only unreachable objects gone, repo fully functional,
  warnings confined to reflog reads) matches manual object/pack
  deletion during the disk cleanup — journal doesn't record git argv,
  so the exact command is unprovable.

**Aggravating factor:** a failed `git gc --auto` leaves `<gitdir>/gc.log`
which disables ALL automatic cleanup until removed by hand. gc.log
existed on the served checkout from ≤12-18 until the 12-22 hygiene
pass — auto-gc was silently off for the entire storm.

**Fleet audit (part b):** `git log -g --all` + `git status` warning
probe on every long-lived chaba checkout, all hosts — **0 warnings
everywhere**: idc03 (chaba, chaba-tony-dell, chaba-kanban-sync,
chaba-vault), tony-dell (chaba, chaba-tony-dell + 3 worktrees), mn01,
idc02 (+chaba-wt-ci-drift), tony-omen (chaba, chaba-omen),
tony-macbook (chaba + 6 worktrees), con01. No latent condition. Note:
idc03 chaba-tony-dell carries ~150 locked /tmp/merge-sweep-*
worktrees sharing its object store.

## What changed (commit `9b360f25a59`)

- `scripts/git-safe-pull.sh` — new `_gc_hygiene` tail step (every pull,
  every checkout, outside the board lock):
  1. Reaps stale `<gitdir>/gc.log` + `<commondir>/gc.log` older than
     `SAFE_PULL_GCLOG_MIN_AGE_S` (default 600s), renamed to
     `gc.log.reaped-<ts>` — restores auto-gc, keeps the diagnostic.
  2. Runs `scripts/ops/git-reflog-prune-missing.py` (with bootstrap
     fallback to the copy next to git-safe-pull.sh) — scans every
     reflog file (own + common + all linked worktrees' logs),
     batch-checks shas via `git cat-file --batch-check`, rewrites ONLY
     files with dangling entries, dropping just those lines.
- `scripts/ops/git-reflog-prune-missing.py` — the surgical healer.
  Key finding driving it: `git reflog expire --expire-unreachable`
  SKIPS missing-object entries (verified — the dangling entry
  survives); only age-based expire removes them and `expire=now`
  burns the whole recovery reflog. This drops only the bad lines.
- `tests/test-kanban-commit.sh` — fixture now seeds
  `tooling_pin_gate.py` + `runner-tooling.manifest.json` (pre-existing
  gap: `.husky/pre-commit` calls the gate; fixture lacked it →
  merge-fallback section I failed 6 checks).
- `docs/ssot/jobs/infrastructure/2026-12-22-git-reflog-pruned-commits.yml`
  — full trail.

## Verification

- Healer live-tested: scratch repo with a deleted commit object —
  `--check` reported 2 dangling entries, heal dropped exactly those,
  `git fsck --connectivity-only` 2 invalid-reflog errors → 0, valid
  history preserved.
- `bash -n` clean; `pytest`-equivalent `bash tests/test-kanban-commit.sh`
  → **97/97 pass** (run twice; one earlier section-A flake passed on
  rerun).
- Storm count on idc03: **0 "pruned commits" lines since ~15:45 ICT
  12-22** (the expire). kanban-commit ticks every 15min = continuous
  git-op coverage.

## Not done / needs follow-up

- **24–48h zero-warning soak (card done-when) cannot complete in one
  session** — only ~1h elapsed at finish. The hygiene step now
  auto-detects + heals any recurrence on the next pull tick, so a
  relapse self-repairs and logs to journal. Verify tomorrow:
  `ssh idc03 'journalctl --since "2026-12-23" | grep -c "pruned
  commits"'` should stay 0; all other hosts already clean.
- If warnings recur despite the healer → objects being deleted
  outside git reachability again = host-integrity issue, escalate.

spec_coverage:
  - item: "(a) verify the storm stays at 0 over 24-48h (journalctl grep -c 'pruned commits' on idc03)"
    status: partial
    note: "0 warnings since interim expire ~15:45 ICT 12-22 (~1h at finish, kanban-commit ticks give continuous coverage); 24h soak window cannot fit in-session — hygiene step now auto-heals recurrence; verify command in trail doc"
  - item: "(b) find what pruned objects while reflogs referenced them — check git-safe-pull.sh fetch flags, git maintenance/gc config, and whether other served/exec checkouts have the same latent condition"
    status: done
    note: "no --prune in fetch, no gc/maintenance config anywhere, no repo object-level git ops; corruption predates card window (≤12-18); manual object deletion during disk-full cleanup is the bounded conclusion; fleet-wide audit: 0 latent warnings on all chaba checkouts all hosts"
  - item: "(c) durable fix — gc hygiene in install-hooks.sh / git-safe-pull post-step so reflogs cannot reference pruned objects"
    status: done
    note: "git-safe-pull _gc_hygiene tail step: stale gc.log reaper (restores auto-gc) + scripts/ops/git-reflog-prune-missing.py surgical dangling-entry heal; codified, tested 97/97, bootstrap fallback for unpulled checkouts"

lessons:
  - "`.git/gc.log` disables `git gc --auto` entirely until removed — a single failed auto-gc (e.g. ENOSPC) silences all git maintenance silently; reap it in sync tails."
  - "`git reflog expire --expire-unreachable` SKIPS entries whose objects are missing — it cannot heal 'reflog references pruned commits'; only age-based expire works, and expire=now burns the recovery window. Surgical line-drop is the right heal."
  - "No git command (prune/gc/repack -ad, git 2.43) deletes reflog-referenced objects — 'pruned commits' warnings mean manual object/pack deletion; treat recurrence as host-integrity, not git config."
  - "The warning predates its journal 'first seen': kanban-commit's refused-pull streak hid it for days — check dispatch-outcome docs + gc.log mtime for the real onset."
  - "tests/test-kanban-commit.sh fixture must seed every script .husky/pre-commit calls (card_io.py, tooling_pin_gate.py + manifest) or hook-dependent sections fail opaquely."
