# Dispatch outcome — xau-usd-bad-prints (attempt 2)

## What I found

The core work was already on master: commit `e785efa4242` ("xau_usd.csv:
rebuild close column from GC=F (OPS-2298)", 2026-12-13 13:25) rebuilt the
close column, and the eval_mtf before/after was documented in the commit
message, on card `mtf-trend-overlay-gold-strategy`, and in
`docs/kb/point-in-time-backtest.md` §4. Tony had already moved the card to
`done` at 13:26 — this dispatch was an auto-retry after attempt 1
(tomey-macbook) produced no commits.

Attempt 1 failed the merge-sweep verified gate ("no delivered work — head
is an old base commit") because it found nothing to change and exited
without a commit or a `no-op:` marker.

## What I did (commit `86847d942be` on dispatch branch)

Closed the remaining spec gaps the first run left:

1. **Verified the rebuild is exact** — |xau_usd.csv close − GC=F close|
   = 0 on all 3907 overlap dates (exact float match; 2026-01-30 =
   4745.100098, the GLD-verified crash-day truth). 1545 AV-only rows kept
   on GC=F-closed days; xau_usd.csv starts 2011-06-01 vs ohlc 2011-01-03
   (103 early-2011 GC=F dates never backfilled — documented, irrelevant
   to the 2015+ eval window).
2. **`data/SEAM.md` created** — documents the AV-spot → GC=F-futures
   seam, the 2026-12-13 revision, divergence quantification recomputed
   from the backup (187 days >$50, concentrated 2024-2026 19/79/79;
   median AV/GC=F = 0.99977 → stale ticks, not basis; 493 days >1%),
   eval impact, and known edges. `collect.py`'s header already referenced
   this file — it never existed because root `.gitignore` line 1 `data/`
   silently ignores new files under any `data/` dir; force-added like the
   other tracked lab CSVs.
3. **`data/xau_usd_av_backup.csv` committed** — pre-rebuild AV file
   (`git show e785efa4242^:.../xau_usd.csv`), preserves the bad
   2026-01-30 print 5335.08 vs GC=F 4745.10 for audit.
4. **`collect.py` bad-print guard (spec item 4, "optional")** — stderr
   WARN when an appended close jumps >15% vs the prior close (gold's
   worst real day ~12% on 2026-01-30, so threshold only fires on suspect
   ticks). Non-fatal; append-only freeze policy unchanged. Stub-tested:
   fires on an injected +110% tick, silent on normal appends and on
   bootstrap first bars.

## How to verify

- `cd experiments/gold-thb-usd-causality && python3 - <<'EOF'` diff
  `data/xau_usd.csv` col 1 vs `data/xau_usd_ohlc.csv` col 4 on shared
  dates — all zero (ran it: max |diff| = 0.0).
- `git show 86847d942be --stat` — SEAM.md, backup CSV, collect.py.
- `python3 -m py_compile experiments/gold-thb-usd-causality/collect.py`.
- eval_mtf numbers are on the `mtf-trend-overlay-gold-strategy` card
  comms (2026-12-13 13:25) — not re-run in this worktree (no pandas/uv);
  the data it ran against is verified byte-identical to what I checked.

## Notes

- Did NOT push (dispatch rails). Branch
  `dispatch/20261213-133916-goal-make-xau-usd-csv-close-co` carries the
  commit for merge-sweep.
- Card comms updated with the full summary.

lessons:
- Root `.gitignore` has a bare `data/` rule — new files under ANY `data/`
  dir are silently ignored even where sibling CSVs are tracked; use
  `git add -f` and check `git check-ignore -v` before assuming a doc
  "doesn't exist". This is likely why SEAM.md was referenced but never
  created.
- When a dispatch card is already `done` on the board but gets
  auto-retried, check `git log --all` for the claimed commit FIRST —
  attempt 1 re-dispatched finished work and burned a cycle; the right
  move is gap-audit the spec, land the leftovers, or post `no-op:`.
- `git show <commit>^:<path>` is the cheapest pre-change backup for
  data-file revisions; committing the extracted file satisfies specs
  that name an explicit backup path.
