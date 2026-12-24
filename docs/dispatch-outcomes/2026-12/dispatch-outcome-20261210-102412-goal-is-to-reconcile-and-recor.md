# Dispatch outcome: dev-kanban-report-opinion-6703ef (2026-12-10)

## Task

Reconcile and record the latest opinion on the dev-kanban report against
the live YAML board state in the chaba repo (verify_only; no live-state
modification unless justified).

## What the "dev-kanban report" is

A generated CMS page (`ada-cms-pages` slug `dev-kanban`) produced by
`scripts/ada/kanban-cms.py` from `docs/ssot/kanban/cards/*.yml`
(non-recursive — `archive/` excluded). Republished by kanban-sync at most
hourly (`FRESH_FOR=3600`); unchanged fresh content skips the MDDB write.

## What I verified

- Live page via `scripts/ada/cms-report-note.py dev-kanban --read`:
  meta `updated=2026-12-10T03:19:13+00:00`, header count **611 cards** —
  published ~5 min before this session, inside FRESH_FOR.
- Fresh render `python3 scripts/ada/kanban-cms.py --check` on this
  worktree: **613 cards**; sections Automation health (1 row),
  Needs attention (11), Backlog (83), Done top-15 of 415, Doing (2),
  Lab (2), 7 Program groups — matching the page's structure exactly.
- YAML ground truth: 613 files = 486 done / 84 backlog / 39 review /
  2 doing / 2 lab; 80 program cards render under Program: sections,
  20 cms-auto-* health cards (19 done, 1 review).
- Every page↔render delta is explained post-publish card movement:
  7 cards moved to `done` after publish; 2 new backlog cards
  (`mddb-make-quantizedvectorindex-…`, `tony-omen-dead-kernel-modules-…`)
  created by the 10:22 dispatch wave; Doing 8→2 and Backlog 82→83 are the
  same moves. No corruption, no missing sections.
- Automation health scope note: the report's "Automation health" section
  only reflects `cms-auto-*` cards (CMS page freshness). Host-timer/job
  failures surface under `Program: chaba-ci` as `job-auto-health-*` /
  `jobrun-regress-*` cards — Ada's recurring caveat is about those, and
  they are present on the page.

## Verdict

**Accurate.** The report is a point-in-time render of the same YAML it is
judged against; worst-case staleness is the hourly publish window, and
the live page was ~5 min old. No live state was modified.

## Deliverables

- Committed record:
  `docs/ssot/jobs/kanban/2026-12-10-dev-kanban-report-opinion.yml`
- Report session-log note appended via `cms-report-note.py --note`
  (timeline=8, updated 2026-12-10T03:25:59Z).
- Card comms `[verified]` entry posted via board-api.
- Dispatch outcome doc (this file).

## How to verify

- `python3 scripts/ada/kanban-cms.py --check | head` → 613 cards, same
  sections as the live page.
- `python3 scripts/ada/cms-report-note.py dev-kanban --read` → timeline
  shows the 2026-12-10T03:25 verified-opinion entry.
- Card comms on `dev-kanban-report-opinion-6703ef` show the `[verified]`
  summary.

## lessons:

- The dev-kanban "report" is a generated CMS page, not a committed file —
  verify it by diffing `kanban-cms.py --check` output against
  `cms-report-note.py <slug> --read`, and expect small card-id diffs from
  post-publish movement; explain each delta before calling drift.
- Page↔render card diffs are usually column moves (done cards fall out of
  the top-15 Done window) or new cards from a dispatch wave — check
  `column:`/`updated:` on each differing id before suspecting a bug.
- The Automation health section covers only `cms-auto-*` cards; host
  timer/job health lives under `Program: chaba-ci` — don't conflate the
  two when weighing opinion claims about "automation health".
