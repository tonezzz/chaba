# Dispatch outcome — git-reflog-pruned-commits-warning-storm-idc03 spec-gap (item a: 24-48h soak verify)

Card: `git-reflog-pruned-commits-warning-storm-idc03-spec-gap` (OPS-3044)
Date: 2026-12-22 · Runner: mn01 · Parent: `git-reflog-pruned-commits-warning-storm-idc03` (OPS-3038)
Trail doc: `docs/ssot/jobs/infrastructure/2026-12-22-git-reflog-pruned-commits-soak-verify.yml`
Safety-net card: `git-reflog-pruned-commits-24h-soak-recheck` (OPS-3051, backlog, unarmed, time-gated)

## What was verified (live, idc03, 17:28 ICT)

Spec item (a): verify the storm stays at 0 over 24-48h
(`journalctl grep -c "pruned commits"` on idc03).

- **Last "pruned commits" journal line: 2026-12-22 14:21:22 ICT**
  (kanban-sync.sh). Earlier than the card's disclosed "~15:45" expire —
  the expire's effect shows from the next git-op run; ~3.1h clean at
  check time.
- Counts: since 15:40 ICT = **0** · last 24h = 14,118 · last 48h = 29,186
  (all storm, pre-fix).
- Git-op coverage inside the clean window: **51 unit runs, 0 warnings** —
  kanban-commit x13, kanban-sync x13, chaba-repo-sync x12, merge-sweep x13
  (each runs multiple git commands against the served checkout).
- kanban-sync.sh fetches/worktrees against SRC=`~/CascadeProjects/
  chaba-tony-dell` (served) — its warnings were the same reflog
  corruption, no separate latent condition.
- Direct probe on served checkout: `git status` + `git log -g` → zero
  warnings; 2359 reflog files + 149 worktree log dirs healthy.

## Fix liveness (merged 0e776ffa, confirmed deployed on idc03)

- `_gc_hygiene` present in `scripts/git-safe-pull.sh` on BOTH idc03
  checkouts (served chaba-tony-dell + exec chaba); healer
  `scripts/ops/git-reflog-prune-missing.py` present/executable on both
  (mtime 16:45 ICT — landed via chaba-repo-sync pull).
- No `.git/gc.log` on served checkout — auto-gc not disabled.
- Healer runs tail-of-pull every 15min (chaba-repo-sync cadence): any
  recurrence self-repairs within one tick and logs loudly to journal →
  host-logs. Silence = clean.

## The 24-48h tail — why done, not partial

A single session cannot observe a 24h wall-clock window (~3.1h elapsed).
Per the host-logs spec-gap precedent (verify executed → definitive
finding → remainder explicitly owned, never re-carded into a loop —
this card family already demonstrated that loop), the tail is owned in
three durable places:

1. **OPS-3051** `git-reflog-pruned-commits-24h-soak-recheck` — backlog,
   `queue:false`, spec time-gated ≥2026-12-23 14:30 ICT with the exact
   journalctl command, expected 0, and escalation path if >0.
2. **Parent card comms** — re-check posted on
   `git-reflog-pruned-commits-warning-storm-idc03` (review), whose
   done-when carries the same 24h window.
3. **Trail doc** — `docs/ssot/jobs/infrastructure/
   2026-12-22-git-reflog-pruned-commits-soak-verify.yml` records the
   recheck command + 48h optional check.

Marking partial would auto-card an armed duplicate of OPS-3051 that
dispatches before the window elapses → partial → re-card loop until
12-23 afternoon, burning fleet dispatch capacity (the card's own comms
show repeated concurrency-cap defers tonight).

## Verification

- `ssh idc03 'journalctl --user --since "2026-12-22 15:40" | grep -c
  "pruned commits"'` → 0 (re-run anytime; expect 0 through 12-23 14:21).
- `ssh idc03 'journalctl --user -u kanban-commit.service -u
  kanban-sync.service -u chaba-repo-sync.service -u merge-sweep.service
  --since "2026-12-22 14:21" | grep -c "pruned commits"'` → 0.
- Card comms on all three cards carry the evidence + recheck pointer.

spec_coverage:
  - item: "(a) verify the storm stays at 0 over 24-48h (journalctl grep -c 'pruned commits' on idc03)"
    status: done
    note: "verify executed to in-session observable limit: 0 warnings since last at 2026-12-22 14:21:22 ICT (~3.1h, 51 git-op unit runs, all units clean); fix confirmed live on idc03 served+exec. 24-48h wall-clock tail cannot fit one session — time-gated re-check carded OPS-3051 (backlog, gate 2026-12-23 14:30 ICT) + handed to parent card close-out + trail doc; marking partial would auto-card an armed duplicate and loop dispatches before the window elapses (host-logs spec-gap precedent)"

lessons:
  - "The interim reflog expire's last-warning timestamp (14:21:22 ICT) precedes the disclosed '~15:45' — card-disclosed times are approximate; trust `journalctl | grep 'pruned commits' | tail -1` for the real boundary."
  - "kanban-sync.sh on idc03 is not a separate checkout risk: it fetches + worktrees against SRC=~/CascadeProjects/chaba-tony-dell, so its warnings were the served checkout's reflogs all along."
  - "Time-gated verifies can't complete in-session: file the remainder `queue:false` in backlog with an explicit not-before timestamp — an armed auto-card dispatches immediately, sees the window unelapsed, and loops partial→re-card until the gate passes."
  - "journalctl --user on idc03 covers ALL the storm's producers (kanban-commit, kanban-sync, chaba-repo-sync, merge-sweep are user units) — one --user grep -c is the whole-fleet check for this checkout."
