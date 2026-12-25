# Dispatch outcome — vi-paper seed-shadow v1-exccre on tony-dell

Card: `vi-paper-seed-shadow-v1-exccre-on-tony-d-d60b1c`
Post-merge step for `vi-paper-sector-exclude-shadow-variant-v-fe9ce5`
(dispatch branch `dispatch/20261226-030332-pit-evidence-card-vi-th-book-s`,
merge `5552f184efb` on origin/master).

## What was done

1. Verified merge `5552f184efb` on `origin/master` contained
   `v1-exccre` in `scripts/vi-paper.py`.
2. Waited for `chaba-repo-sync.timer` (15-min cadence) — exec checkout
   `~/CascadeProjects/chaba` was 59 commits behind; the 03:23:39 +07
   tick pulled the merge (`v1-exccre` confirmed at
   `scripts/vi-paper.py:197`, checkout back in sync with origin/master).
3. Ran `python3 scripts/vi-paper.py seed-shadow` in the exec checkout.
   It found exactly 1 untracked variant (`v1-exccre`), scored the
   80-name TH universe (79 scored, THCOM.BK no price), fetched bars
   79/79, and — because `v1-exccre` carries `sector_exclude` — fired
   `fetch_sectors`, which self-invalidated the all-null quoteType-era
   `data/vi-paper/sectors.json` cache and refetched all 79 names via
   assetProfile (1 remaining null: DIF.BK, the known
   Yahoo-unresolvable).
4. Seed result: `ledger['shadow']['v1-exccre']` =
   `{nav0: 1000000.0, nav: 1000000.0, date: '2026-12-26',
   names: ['RCL.BK','TOP.BK','BBL.BK']}` — rule `gate+sector-excl`,
   n=3; the exclusion dropped AP.BK + SPALI.BK from the 5-name gated
   set. No live rebalance, no positions/cash change, no period entry,
   no report (mark-only, as designed).
5. Ran `bash scripts/vi-paper-commit.sh` — pathspec-committed
   `docs/reports/vi-paper-ledger.json` (+10 lines) as
   `7018ccad1e5 vi-paper: quarterly refresh 2026-12-26` and pushed via
   `git-safe-push.sh` (first push raced upstream, auto-rebased,
   pushed on attempt 2/4). Verified `7018ccad1e5` is on
   `origin/master`.
6. Trail: appended `post_merge_execution:` evidence block to
   `docs/ssot/jobs/trading/2026-12-26-vi-paper-sector-exclude-shadow.yml`
   on this dispatch branch.

## Verification

- `python3 -c "import json;print(json.load(open('docs/reports/vi-paper-ledger.json'))['shadow'].get('v1-exccre'))"`
  in `~/CascadeProjects/chaba` → non-empty `names` + `nav == nav0`
  (1,000,000 THB) — confirmed post-commit and on origin/master.
- `git log origin/master` shows `7018ccad1e5` as tip containing only
  the ledger delta.
- sectors.json cache: `fetched_at` refreshed, 79 names, 1 null.

## Result

v1-exccre now tracks mark-only shadow performance from 2026-12-26 —
~7 weeks ahead of the 2027-02-15 quarterly refresh, preserving the
comparison-quarter count for first PROMO_MIN_REFRESHES eligibility.
Live selector/book untouched; promotion still gated by the
pre-registered PROMO_* bar.

## spec_coverage

- item: "After merge lands on origin/master and tony-dell chaba-repo-sync pulls it, verify grep v1-exccre in exec checkout scripts/vi-paper.py"
  status: done
  note: merge 5552f184efb on origin/master; repo-sync 03:23 tick pulled it; v1-exccre at scripts/vi-paper.py:197 in ~/CascadeProjects/chaba.
- item: "Run python3 scripts/vi-paper.py seed-shadow on tony-dell exec checkout (mark-only; fetch_sectors fires + self-invalidates sectors.json)"
  status: done
  note: seeded ledger['shadow']['v1-exccre'] nav=nav0=1,000,000, names=[RCL.BK,TOP.BK,BBL.BK]; sectors.json refetched 79 names/1 null; no rebalance/period/report.
- item: "Run bash scripts/vi-paper-commit.sh — pathspec commit docs/reports/vi-paper-* + push via git-safe-push.sh"
  status: done
  note: commit 7018ccad1e5 (+10 ledger lines only) pushed to origin/master on attempt 2 after one upstream race rebase.
- item: "Verify ledger shadow v1-exccre shows non-empty names + nav=nav0; idempotent clean exit if already seeded"
  status: done
  note: verified non-empty names + nav=nav0 both locally and on origin/master; seed-shadow was not a re-run so idempotent path not exercised (it prints 'nothing to do' when all variants tracked — code path confirmed by inspection).

## lessons

- `seed-shadow` on a warm fundamentals/bars cache completes in ~2-3 min; the sector refetch (~80 names @0.35s) is the only slow leg.
- `vi-paper-commit.sh` commit message says "quarterly refresh <date>" even for a seed-only run — cosmetic, the diff is ledger-only.
- exec checkout had unrelated dirty files (predictions.csv, scored_window.json) — pathspec scoping kept them out of the commit as designed.
- `git-safe-push.sh` raced kanban-commit upstream once and self-recovered on attempt 2 — expected on this host.
