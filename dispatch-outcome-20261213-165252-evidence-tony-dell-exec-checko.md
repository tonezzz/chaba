# dispatch outcome — lab-usd-thb-stale-since-1206 (attempt 2)

## What was found

usd_thb.csv was NOT stale because of the THB source. Yahoo THB=X was
current through Friday 2026-12-11 the whole time. Root cause is git
hygiene on the tony-dell exec checkout:

- `experiments/gold-thb-usd-causality/data/*.csv` are **git-TRACKED**
  (root `.gitignore` has `data/` but these files were committed before /
  force-added — `git check-ignore` says not-ignored, `git ls-files`
  lists them).
- `collect.py` appends daily → exec checkout is perpetually
  `wip-behind` (behind>0 + tracked dirty).
- Ansible `repo-sync-recover` (daily probe, exec-checkout-only)
  classified it wip-behind at **2026-12-13 07:02**, committed all tracked
  WIP to `rescue/tony-dell-wip-1797120121` (commit `25610bb604e`,
  author Ansible RepoSyncRecover — the fresh 12-07..12-11 rows are
  preserved there and on origin), checked out master, fast-forwarded.
- Master then equaled the last committed snapshot — the 2026-12-07
  kanban-bot "job outputs" commit `26b8848fb29` whose usd_thb.csv ends
  **2026-12-06**. Same reset hit usd_eur.csv (also consumed by
  analyze.py → aligned.csv/returns.csv). xau_usd.csv escaped only
  because OPS-2298's rebuild commit had already landed fresh upstream.
- collect.py's rc is always 0 and per-series errors go to stderr — a
  red herring; there was no fetch failure, no parsing bug, no source
  lag. (FRED fetches did time out individually, unrelated.)

## What changed

- Live tony-dell exec checkout verified refreshed: usd_thb.csv,
  usd_eur.csv through 2026-12-11; aligned.csv/returns.csv/results.json
  regenerated ending 12-11; predictions.csv/scored_window.json
  regenerated (a prior run at 16:56–16:57 had already refreshed them;
  my collect.py run confirmed `added=0` — nothing newer, Sunday).
- This branch commits the refreshed tracked CSVs
  (usd_thb.csv +47 rows, usd_eur.csv +47 rows incl. the Aug-26→Dec-11
  gap-backfill block, predictions.csv, scored_window.json) so origin
  carries a fresh baseline — after merge, tony-dell's next pull lands
  on HEAD that already ends 12-11, so even if recover fires again the
  revert lands on fresh data.
- `docs/ssot/jobs/lab/2026-12-13-usd-thb-stale-repo-sync-recover.yml` —
  full runbook/evidence.
- Lab README gained a "data freshness gotcha" note (tracked CSVs +
  recover snap-back; check `git log -1 -- <file>` + rescue branches
  before suspecting the source).
- Follow-up card filed: **SYS-2330**
  `lab-job-output-csvs-vs-repo-sync-recover` (durable fix options:
  untrack / recover-exclude-and-reapply / daily writer commit;
  recommended B).

## How to verify

- `ssh tony-dell-m2m 'tail -3 ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/usd_thb.csv'`
  → last row 2026-12-11.
- `git show rescue/tony-dell-wip-1797120121:experiments/gold-thb-usd-causality/data/usd_thb.csv | tail -3`
  on tony-dell → same rows (proves rescue preserved, not lost).
- After this branch merges: `git log -1 --format=%s origin/master --
  experiments/gold-thb-usd-causality/data/usd_thb.csv` shows this
  commit; tony-dell's next chaba-repo-sync pulls it.

## Caveats

- Recurrence is expected: every day collect.py re-dirties the CSVs and
  the next wip-behind recover probe snaps them back to whatever is
  committed. Until SYS-2330 lands, the live files will periodically
  show "stale since last job-outputs commit" — that is the known
  failure mode, not a new bug.
- predictions.csv/scored_window.json diffs are large because the
  committed snapshot predates recent score_window variants; the
  committed content is exactly what live currently produces.

lessons:
- Dispatch worktree data/ snapshots CAN be stale copies of tracked files — the experiment market CSVs are git-tracked (root .gitignore `data/` does NOT cover already-tracked paths); verify with `git ls-files`, not assumptions from "gitignored data/" pitfall notes.
- "Stale CSV" on tony-dell exec checkout → check `git reflog` for `rescue/*-wip-*` checkouts and `git stash list` (retained autostashes) before blaming the data source; repo-sync-recover preserves WIP on rescue branches, never loses it.
- collect.py always exits 0 and prints per-series errors to stderr — job success rc proves nothing about per-series fetch health; grep the journal for `ERROR <file>.csv` lines.
- `git add` on tracked-but-ignore-matching paths prints a spurious "paths are ignored" warning yet still stages them — check `git status` before assuming failure.
- board-api `POST /card` creates backlog cards fine from dispatch (fields: id,title,column,priority,tags,brief,spec,from) — used for the SYS-2330 follow-up.
