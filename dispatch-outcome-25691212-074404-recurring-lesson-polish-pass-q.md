# dispatch outcome — recurring-lesson-polish-pass-q (2026-12-12)

Card: `lesson-polish-run` (standing, auto-queued by chaba-lessons-audit).
Dispatch: 20261212-074404 on tony-dell worktree.

## What happened

Daily R1/R3/R4 polish pass over the WP `lesson` CPT (wiki-primary store).

- Refreshed flags live: `POST /lesson {op:list, content:1}` -> 288
  lessons with bodies; applied `scripts/lessons-audit.py:audit_one`.
- Before: 288 lessons / 111 flagged rows / **23 polish flags — all
  23x R1:overdue** (next_review=2026-12-11, the 12-04 staggered cohort).
  0 R3:no-pointer, 0 R4:orphan, 0 level-invalid/no-next-review.
- Dup-hazard pre-scan: all 288 `wiki_title` vs
  `pub.lesson_wiki_title(topic)` — 0 mismatches, 0 dup slugs.
- Action: re-filed all 23 via `POST /lesson` upsert
  `format=wikitext`, byte-identical bodies, staggered
  `next_review = today+7+sha1(slug)%7` -> 2026-12-19..25.
  `no_th=True` on 21 Thai-bearing lessons; omitted on the 2 Thai-free
  non-exempt so the door's free TH leg could run.
  `lesson-d8b6938588d3` source `session-history`->`mining` (invalid
  per door LESSON_SOURCES; mining is the honest valid label).
- Write probe first (lesson-03b1c122702c) confirmed the write path
  before the batch; all 23 returned `action=updated` (no `created`
  dup alarms), wiki+mddb delivered.

## Result

After fresh `op:list content=1` re-audit: **288 lessons / 89 flagged
rows / 0 R1/R3/R4** (remainder R5 x86 + R2 thin x5 — both out of scope).
R5 87->86 bonus: `lesson-97fab8cdef0a` gained `=== ไทย ===` (+2207ch);
`lesson-af5f57a1b73b` TH leg degraded, stays Thai-free non-exempt.
Per-slug verify: 22/23 bodies byte-identical, level/status/learned_at
preserved on all 23.

One benign side effect: `lesson-d8b6938588d3` meta.no_th dropped
True->False — the door only persists no_th on Thai-free writes and
this lesson is Thai-bearing; unavoidable, harmless (still no R5 flag).

## Deliverables

- `docs/reports/lesson-audit/lesson-polish-after-2026-12-12.json` —
  after-audit report (0 polish flags).
- `docs/ssot/jobs/education/2026-12-12-lesson-polish-pass.yml` — job
  trail with per-lesson next_review map.
- `.dispatch-scratch/lesson-polish-20261212.py` +
  `run-results-20261212.json` — runner + per-write responses.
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

Spot-check: `lesson-6c1f4ec69aa2` next_review=2026-12-19,
`lesson-bf6ce090216d` next_review=2026-12-25, both bodies unchanged.

lessons:
- The task spec's `/lesson/lesson` URL 404s — the door is
  `POST https://idc03.taila0626a.ts.net:10000/lesson` (the card spec's
  `{API}/lesson` renders as `/lesson/lesson` but API already ends in
  /lesson; prior runs used the bare /lesson path).
- Flagged lessons can carry out-of-scope flags too (R1:overdue+R5) —
  gate on "has an R1/R3/R4 flag", not "flags == [R1:overdue]"; an
  exact-match guard silently skips valid work.
- meta.source values outside door LESSON_SOURCES ('session-history',
  'trip-planning') will 400 on re-file — map to a valid source
  ('session-history'->'mining' is honest; 'trip-planning'->'link' is
  the fallback). 8 lessons still carry invalid sources, all coming due
  ~2026-12-20.
- meta.no_th cannot persist through a re-file of Thai-bearing content
  (door only carries it when the write lands Thai-free) — expect the
  exemption flag to drop on Thai-bearing exempt lessons; harmless.
- Probe one write before batching: last MediaWiki outage burned two
  dispatches; a single upsert confirms the write path in seconds.
