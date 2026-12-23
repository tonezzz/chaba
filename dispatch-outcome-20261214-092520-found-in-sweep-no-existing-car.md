# Dispatch outcome — idc03-uncarded-failed-units (attempt 1)

## What was found

All three units triaged on idc03 via journalctl/systemctl (user units):

1. **ada-jobs-verify.service** — transient. Single rc=1 at 2026-12-13 17:49:
   `HTTP Error 502` from `get_cards()` → board-api `/cards`. Not a retired/moved
   endpoint — every run since is rc=0. timer-alert card auto-filed 18:07 and
   auto-resolved 18:36. No action.

2. **board-janitor.service** — REAL bug, fixed on this branch.
   `merge-sweep=timeout` every tick since 2026-12-13 17:50 (was ok through 17:34).
   Root cause: OPS-2321's `sweep_stranded_branches` → `_dispatch_branch_refs`
   runs `git merge-base --is-ancestor` once per origin `dispatch/*` ref —
   ~1507 refs × ~250ms = >6min, vs board-janitor's 180s per-sweep cap.
   Measured on idc03: 100 merge-base calls = 23.4s; the batched replacement
   `git branch -r --no-merged origin/master --list 'origin/dispatch/*'`
   returns the same unmerged set (214 branches) in 0.5s.
   **Fix committed**: `scripts/board/merge-sweep.py` now builds the sha map
   from one `for-each-ref` and intersects with one `--no-merged` pass;
   `_rev_parse` still gates candidates. Deploys via normal merge → repo-sync
   to `chaba-tony-dell` where board-janitor ExecStarts.

3. **jev-lane-probe.service** — transient jev outage, recovered.
   rc=1 twice (12-13 17:46, 18:44) when `errors==n==84` (the probe exits 1
   only on total failure). `jevos.service` (:8017) was wedged ~16:40–18:44,
   cleanly restarted 12-14 04:30; now errors 0–2/run. Worth noting (not
   carded): persistent `fallbacks` ~71–73/84 and `acc_independent` ~0.28 vs
   `acc_jevos_baseline` 1.0 — the lane-classify path mostly falls back; the
   probe's own MDDB reports track this drift.

## Timer-alert "registry gap" — premise was wrong

Coverage exists for all three (timer-sentinel's `expected_timers()` merges
ssot.jobs.yml). Cards exist: `timer-alert-idc03-ada-jobs-verify` (done,
auto-resolved), `timer-alert-idc03-jev-lane-probe` (done since 12-09),
`timer-alert-idc03-board-janitor` (open backlog — the live alert; diagnosis
posted to its comms).

Residual gap (unconfirmed): jev-lane-probe's 12-13 failures never reopened
its done card — likely `_live_verify` returned inconclusive because it ssh's
idc03 with `ConnectTimeout=8` while idc03 was at load/core 8.45, and the 19:17
success healed `Result` before a later tick. tony-omen (sentinel host) was
unreachable from mn01, so sentinel logs couldn't be checked. If reopen-misses
recur, inspect `sentinel-heartbeat.json` on tony-omen.

## Deliverables

- `scripts/board/merge-sweep.py` — batched ancestry fix (commit e68f97ffadd)
- `docs/ssot/jobs/infrastructure/2026-12-14-idc03-uncarded-failed-units-triage.yml`
  — full evidence trail (commit ca55d5f30a5)
- Comms posted: this card + `timer-alert-idc03-board-janitor`

## How to verify

- After merge+sync: `ssh idc03 'journalctl --user -u board-janitor.service -f'`
  — next ticks should show `merge-sweep=ok` instead of `timeout`.
- Direct check: `ssh idc03 'cd ~/CascadeProjects/chaba-tony-dell && time git
  branch -r --no-merged origin/master --list "origin/dispatch/*" | wc -l'`
  (~0.5s, 214 unmerged).

lessons:
- board-janitor kills any sweep at 180s — per-sweep work must stay sub-minute;
  O(n) subprocess loops over ~1500 git refs are the classic way to blow it.
- `git branch -r --no-merged <base> --list '<pattern>'` replaces a per-ref
  `merge-base --is-ancestor` loop in one in-process walk (~500x faster here).
- timer-alert cards DO exist per failing unit; "no card" sweep findings should
  check done-but-recurred cards, not just open ones.
- timer-sentinel `_live_verify` inconclusive-skips reopen when the target host
  is too loaded for an 8s ssh — heal races can swallow recurrence signals.
