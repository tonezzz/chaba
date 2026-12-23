# Dispatch outcome — lab-usd-thb-stale-since-1206 (OPS-2328)

## What was found

**Root cause: NOT the THB source, NOT a fetch bug, NOT date parsing.**

- `usd_thb.csv` is fed by **Yahoo `THB=X`** (USD→THB, OHLC) via the
  query1.finance.yahoo.com chart API in `experiments/gold-thb-usd-causality/collect.py`
  (`SERIES` map). No BOT API, no other source.
- Fetch is healthy: the 2026-12-13 06:33 lab run logged
  `usd_thb.csv: THB=X last=2026-12-11 fetched=30 added=0` — collect saw
  the fresh rows. Same for `usd_eur.csv` (EURUSD=X, also stale — same cause).
- The CSVs are **git-tracked job outputs**. At 07:02 today the Sunday
  `ansible-repo-sync-recover` full lane (`-e recover=true`,
  ssot.jobs.yml `id: ansible-repo-sync-recover`, Sun 07:00 +07)
  classified the tony-dell exec checkout `wip-behind` (daily collect
  appends = tracked dirty; upstream merges = behind>0). Its rescue path
  committed all tracked WIP to `rescue/tony-dell-wip-1797120121`
  (commit `25610bb604e`, pushed to origin — **the fresh rows through
  2026-12-11 are preserved there**) then ran `git checkout master`,
  reverting `data/*.csv` to the last committed blobs. `usd_thb.csv` /
  `usd_eur.csv` were last committed 2026-12-07 (end 2026-12-06);
  `xau_usd.csv` only looked fresh because OPS-2298 commits had
  refreshed its committed blob to 2026-12-11. Worktree mtimes
  (07:02:06) match the checkout write exactly.
- Same exposure on every full-recover run for any exec checkout with
  tracked dirty outputs — prior rescues Dec-04/06/11 plus
  idc02/con01/mn01/tony-omen/tony-macbook.

## What was done

On tony-dell exec checkout (`~/CascadeProjects/chaba`, read/write via ssh —
nothing pushed, per dispatch scope):

1. `python3 collect.py` → `usd_thb.csv` +47 rows, `usd_eur.csv` +47
   (incl. 2026-08-25 internal-hole backfill, +79 bars fetched each; one
   transient FRED T5YIE connect timeout — self-heals next run).
2. `.venv/bin/python analyze.py && score_window.py && walkforward.py
   && tech_snapshot.py` — downstream regenerated.

Verified: `usd_thb.csv`, `usd_eur.csv`, `xau_usd.csv`, `returns.csv`,
`aligned.csv` all end **2026-12-11** (latest FX trading day — Sunday,
markets closed). score_window OOS last-30 window now
2026-12-06..2026-12-10; `morning_brief.md` dated 2026-12-11.

## Deliverables

- Refreshed data on tony-dell exec checkout (uncommitted — tracked
  files are dirty vs HEAD again, which is the normal state for this
  lab; next 06:33 collect re-appends if wiped again).
- Follow-up card **OPS-2329**
  (`repo-sync-recover-wip-rescue-reverts-tra-d05a83`): systemic fix —
  recommended excluding `experiments/**/data/**` from the rescue
  `git add -u` so `checkout master` leaves producer outputs in place.
- `docs/ssot/jobs/experiments/2026-12-13-usd-thb-stale-recover-wipe.yml`
  — full evidence trail.
- Lab README "Data freshness caveat" section — tells the next
  investigator to check rescue branches before blaming sources.

## How to verify

```
ssh tony-dell 'tail -3 ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/usd_thb.csv'
# -> last row 2026-12-11
ssh tony-dell 'cd ~/CascadeProjects/chaba && git show origin/rescue/tony-dell-wip-1797120121:experiments/gold-thb-usd-causality/data/usd_thb.csv | tail -3'
# -> rescue branch holds the same fresh rows (proof of the wipe source)
```

## Caveats

- The refreshed CSVs are uncommitted on the exec checkout; the next
  full `repo-sync-recover` run can wipe them again until OPS-2329
  lands. Daily 06:33 `collect.py` re-appends regardless, so consumer
  staleness is bounded by recover frequency, not permanent.
- `returns.csv`/`aligned.csv` were regenerated at 16:46 by the
  OPS-2298 returns-refresh from stale inputs — now regenerated again
  from fresh inputs by this run.

lessons:
  - Stale lab CSV != stale source: data/*.csv are git-tracked — git
    ops (repo-sync-recover rescue->checkout master, safe-pull
    autostash-pop conflicts) silently revert them to last committed
    blob. Check `git log -1 -- <file>` + `git ls-remote origin
    "rescue/*"` before debugging the fetch.
  - repo-sync-recover wip-behind rescue preserves WIP on
    rescue/<host>-wip-<epoch> branches pushed to origin — "lost"
    dirty work is never lost, look there first.
  - Sunday 07:00 full-recover lands ~30min after the 06:33 gold-lab
    collect — daily appends guarantee wip-behind on weekends with
    upstream merges; tracked lab outputs wipe every recover run until
    OPS-2329.
  - xau_usd.csv looked fresh only because OPS-2298 commits refreshed
    its committed blob — staleness is per-file last-commit-date, not
    per-run.
