# dispatch outcome — recurring-lesson-polish-pass-q (2026-12-15)

Card: `lesson-polish-run` (standing, auto-queued by chaba-lessons-audit).
Dispatch: 20261215-074225 on tony-macbook worktree.

## What happened

Daily R1/R3/R4 polish pass over the WP `lesson` CPT (wiki-primary store).

- Refreshed flags live: `POST /lesson {op:list, content:1}` -> 347
  lessons with bodies (up from 325 — new filings incl. the 2026-12-14
  signal-screen wave, devjev lessons, global-markets wave-2); applied
  `scripts/lessons-audit.py:audit_one`.
- Before: 347 lessons / 120 flagged rows / **50 polish flags — 40x
  R1:overdue** (next_review=2026-12-14, the 12-14 staggered cohort)
  **+ 10x R3:no-pointer** (all filed 2026-12-14, next_review=2026-12-21).
  0 R4:orphan, 0 level-invalid/no-next-review.
- Dup-hazard pre-scan: all 347 `lesson_wiki_title(topic)` — 0 dup
  titles, 0 slug/title mismatches.
- Actions (all via board-api `/lesson` door, `format=wikitext`):
  - 40x R1:overdue -> re-file, bodies verbatim, staggered
    `next_review = today+7+sha1(slug)%7` -> 2026-12-22..28.
    `no_th=True` on Thai-bearing + already-exempt; omitted on Thai-free
    non-exempt so the door's free TH leg could run — 10 translated
    clean (`=== ไทย ===` appended, R5 84->74 bonus), 4 degraded soft
    (lesson-9bd04e3d57ec, lesson-a45b352a99f4,
    lesson-dcfa04dfe8ad [41KB grid], lesson-f309d842c9fb).
  - 10x R3:no-pointer -> additive `'''SSOT/KB pointer:'''` line inserted
    at end of EN body BEFORE the `----`/`=== ไทย ===` tail:
    - Global-Signals-Triage-Framework -> OPS-2426/OPS-2427 cards + wave reports
    - Signal-Horizon-Screen -> horizon-screen report + grid CSVs + wave-3 report
    - Set-Sector-Rotation-Pilot-Plan -> OPS-2369 card + results reports
    - Market-Calls-Scorecard -> market-calls-auto-score card + cell canon
    - Signal-Screen-Wave3-Robustness -> wave-3 report + robust CSVs
    - devjev-benchmark-ops-ansible + devjev-research-efficiency-lessons
      -> ncm-code-blocks/devjev/ program home + devjev-concept.md
    - backtest-transaction-cost-overlay -> eval_mtf.py/cost_overlay.py + MTF card
    - Signal-Screen-Full-Grid-2026-12-14 -> grid CSVs + sibling verdict
    - SET-Overnight-Intraday-Anomaly -> OPS-2442 card + report + tool
    All kept `next_review=2026-12-21` (passed explicitly; not overdue).
- Probe-first write confirmed the write path; all 50 returned
  `action=updated` (no `created` dup alarms), wiki+mddb delivered.

## Result

After fresh `op:list content=1` re-audit: **347 lessons / 77 flagged
rows / 0 R1/R3/R4** (remainder R5 x74 + R2 thin x4 — both out of
scope). Verification: 40/40 staggered next_review confirmed
(2026-12-22..28); level/status/learned_at/source unchanged on all 50;
each R3 pointer present exactly once in the EN region and positioned
before `=== ไทย ===`; Thai-bearing lessons retain exactly one
`=== ไทย ===` section.

## Deliverables

- `docs/reports/lesson-audit/lesson-polish-after-2026-12-15.json` —
  after-audit report (0 polish flags).
- `docs/ssot/jobs/education/2026-12-15-lesson-polish-pass.yml` — job
  trail with per-lesson next_review map + pointer targets.
- `.dispatch-scratch/lesson-polish-20261215.py` +
  `run-results-20261215.json` + `audit-before-20261215.json` +
  `lessons-before/after-20261215.json` + `run-20261215.log` — runner,
  per-write responses, before/after audit rows, full dumps.
- Card comms posted to `lesson-polish-run` and
  `lesson-audit-scheduled` with before/after counts.

## How to verify

```
curl -s -X POST https://idc03.taila0626a.ts.net:10000/lesson \
  -H 'Content-Type: application/json' -d '{"op":"list","content":1}' \
  | python3 -c "import json,sys; d=json.load(sys.stdin); \
    print(len(d['lessons']),'lessons')"
# then apply scripts/lessons-audit.py:audit_one — expect 0 R1/R3/R4.
```

Spot-check: `lesson-f11c05565545` has the SSOT/KB pointer line
immediately before `----`/`=== ไทย ===`; `lesson-fb34c14f3a28`
next_review=2026-12-22; `lesson-052c6b21e8b8` gained a Thai section.

lessons:
- Pointer verification must count `SSOT/KB pointer` only in the EN
  region (before the first `=== ไทย ===`): the door's Thai leg
  translates the whole body, so the pointer line reappears inside the
  appended Thai section on translated lessons — naive whole-content
  count reads 2.
- The R3:no-pointer flags were again all first-day filings (2026-12-14
  signal-screen wave + devjev lessons) — verdict-shaped lessons keep
  landing without pointers; expect recurrence per research cluster.
- 41KB wikitabled lessons (signal-screen full grid) exceed the 12s/
  model free-tier Thai leg — degrade soft to Thai-free, harmless.
- Wiki-primary /lesson upsert preserves learned_at/next_review/status
  from old page meta; pass explicit next_review to advance the
  spaced-review date (re-file alone preserves the old one).
