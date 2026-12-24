# Dispatch outcome — dev-kanban report accuracy opinion

Card: `dev-kanban-report-accuracy-opinion-0ce90e` · Report: `ada-cms-pages/dev-kanban`

## What was done

First dispatch attempt to actually execute (5 prior runs all died at profile
admission, never reached the work). Verified the live dev-kanban CMS page
against ground truth:

- Live page (`cms-report-note.py dev-kanban --read`): published
  2026-12-13T10:10:49Z, checked ~10:40Z — ~30 min old, inside
  `fresh_for: 3600`. Header count 691.
- Live board API (`board-api /cards` on idc03): 704 cards
  (done 613, backlog 49, review 31, doing 9, lab 2).
- Fresh render (`scripts/ada/kanban-cms.py --check` on this worktree's
  700 card YAMLs): same 10 program groups, same section structure.

## Verdict: ACCURATE

- All 96 program-card state cells on the live page match the live board-api
  column values exactly — 0 mismatches.
- Of 88 non-program column-section rows, 29 differ from current live
  columns — every one explained by normal post-publish churn in the
  ~30–40 min window (kanban-act auto-closes flipping timer-alert cards,
  review→done closes, new backlog cards). The 691-vs-704 header delta is
  cards created after publish, not a stuck generator — kanban-sync
  republishes at least hourly by design (hash-gated, FRESH_FOR=3600).
- `cms-auto-standard-drift` legitimately cleared (moved done) — the
  Automation health section correctly went from 1 row to all-healthy.

## Deliverables

- `docs/ssot/jobs/kanban/2026-12-13-dev-kanban-report-accuracy-opinion.yml`
  — full verification trail (committed `60b9b8c2991` on the dispatch
  branch, not pushed).
- Report session log updated via `cms-report-note.py dev-kanban --note`
  (timeline entry 2026-12-13T10:41Z).
- Progress + final comms posted to the card.

## Follow-up noted (not actioned)

Recurring opinion cards keep reaching the same "accurate" verdict
(Dec-1, Dec-3, Dec-10, Dec-13). If the intent is a standing freshness
monitor, the signal already exists via `fresh_for` meta + cms-auto-*
cards — consider converting these dispatches to exception-only alerts
(page older than FRESH_FOR). Recorded in the trail doc.

lessons:
- cms-report-note.py --note writes straight to MDDB (the sanctioned report
  path) — no repo commit needed for report updates.
- kanban-cms --check is the correct freshness oracle: it reproduces the
  page structure from card YAML; diff section membership vs live page to
  separate churn from real defects.
- Card ids can contain uppercase (disk-auto-kk-mac-System-Volumes-Data) —
  lowercase-only regexes silently truncate them when parsing page links.
- board churn is fast (~30 cards/30min via auto-close + dispatch waves);
  any point-in-time page will show column deltas within one FRESH_FOR
  window — judge by cell-level spot checks, not raw counts.
