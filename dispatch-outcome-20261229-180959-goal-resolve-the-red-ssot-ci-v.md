# Dispatch outcome — ssot-prose-smell-ci-red (2026-12-29)

## Result: NO-OP — already resolved upstream, verified green on master

The card was filed 2026-12-23 11:29 (+0700) when `scripts/ssot-prose-smell.py`
flagged ~25 prose values. The fix landed the same day:

- Commit `be81e2db74e` — "fix(ci): exempt job records from prose-smell, trim
  mail-triage SSOT notes" — merged to `origin/master` 2026-12-23 17:39 +0700,
  ~6h after the card was captured. It is an ancestor of current master HEAD
  (`f36f1bc55`).
- What it did (per commit message + diff): added the `_is_job_record`
  exemption so `docs/ssot/jobs/**` (the designated operational-history sink,
  same class as the data-isolation exemption in `ssot-validate-all.mjs`) is
  skipped — 26 of 27 hits were job evidence records — and trimmed the one
  real config hit, `docs/ssot/apps/ssot.apps.mail-triage.yml` `notes`, to
  purpose + pointer. No new validation rules were invented; the script's own
  exemption mechanism was used.

## Verification performed (this session, at origin/master HEAD f36f1bc55)

- `python3 scripts/ssot-prose-smell.py` → `-- 0 flagged value(s) (fail mode,
  >40 lines)`, exit 0.
- `node scripts/ssot-validate-all.mjs` → 11571 files, 0 errors, exit 0
  (~136s).
- GitHub Actions API (repo is public): SSOT CI `validate` job conclusion
  `success` on every completed master run checked, including HEAD
  `f36f1bc55` (run 52507747123) and `04e117483`. In successful run
  52426312401, step 14 "Flag research-prose smell in SSOT (>40 lines)"
  explicitly `success`.

## Caveat found while verifying (not this card's scope)

A separate red streak ran 2026-12-28T15:53Z → 2026-12-29T01:37Z where the
`validate` job failed at step 4 "Validate all SSOT files"
(`ssot-validate-all.mjs`), NOT at prose-smell (which was skipped behind it).
The streak was intermittent per-commit and self-resolved; all runs since
~01:42Z are green and the local run at HEAD is clean. If it recurs it
warrants its own card — no card found covering that specific flake.

## spec_coverage

- item: "Resolve the red SSOT CI 'validate' (ssot-prose-smell) status on
  master by addressing the 25 flagged prose values"
  status: done
  note: "Resolved upstream by be81e2db74e (2026-12-23); verified 0 flagged at
  master HEAD f36f1bc55 — no commits needed from this dispatch."
- item: "Follow the existing SSOT prose validation rules in the repository
  without inventing new ones"
  status: done
  note: "Existing fix used the script's job-record exemption + prose trim;
  no rule changes made or needed."
- item: "The SSOT CI 'validate' check (ssot-prose-smell) passes cleanly on
  master with zero flagged prose values"
  status: done
  note: "GitHub API: validate job success on master HEAD; prose-smell step
  success; local scan 0 flagged, exit 0."

## How to verify

- `python3 scripts/ssot-prose-smell.py` → `0 flagged value(s)`, exit 0.
- `gh run list --workflow ssot.yml --branch master` (or the public API) →
  recent runs `success`.

lessons:
- Card brief predated its own fix: ssot-prose-smell-ci-red was filed 11:29
  and be81e2db74e merged 17:39 the same day — always check `git log` for a
  same-day fix commit before implementing a CI-red card.
- The validate job fails fast: when an early step (e.g. ssot-validate-all)
  fails, later steps show 'skipped' — a red run's failing step is not
  necessarily the one named in the card title.
- GitHub REST API works anonymously for this public repo —
  /actions/workflows/<file>/runs gives conclusions without gh auth.
