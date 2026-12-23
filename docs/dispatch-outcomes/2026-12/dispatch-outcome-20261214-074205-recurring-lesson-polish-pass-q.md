# dispatch outcome — recurring-lesson-polish-pass-q (2026-12-14)

Card: `lesson-polish-run` (standing card, re-armed by chaba-lessons-audit).

## What was done

Refreshed flags in-session via `POST /lesson {op:list, content:1}`
(325 wiki lessons, up from 297 yesterday) and applied
`scripts/lessons-audit.py:audit_one`. Before: **132 flagged rows /
57 R1-R4 polish flags** — 38x `R1:overdue` (next_review=2026-12-13
cohort), 19x `R3:no-pointer` (verdict-shaped lessons filed
2026-12-12/13), 0 R4, 0 level/next-review issues. R2 thin x5 and
R5 consider-thai x82 left untouched per scope.

- **38x R1:overdue** → verbatim `format=wikitext` re-files through
  `POST /lesson`; `next_review` staggered 2026-12-21..27 via
  `today+7+sha1(slug)%7` (anti-mass-alignment). level/source/
  status/learned_at preserved by the door; explicit next_review
  override passed.
- **19x R3:no-pointer** → additive `'''SSOT/KB pointer:'''` lines
  inserted BEFORE the `----`/`=== ไทย ===` tail, each pointing at a
  verified repo artifact (phase0/phase3/refresh job docs, vi-*
  reports+scripts, assessments, backup job docs, devjev spec,
  jump-hazard cards). next_review=2026-12-20 preserved (no override).
- **no_th rule**: True on Thai-bearing lessons (verbatim, no
  re-translate); omitted on Thai-free non-exempt so the door's
  LiteLLM leg ran — 6 translated clean (R5 82→76 bonus), 4
  degraded soft and stay Thai-free (out of scope).

## Result — verified

Fresh `op:list` after all writes: **0 R1/R3/R4 flags** (signature
''); 80 flagged rows = R5 x76 + R2 thin x5 (both out of scope).
Structural checks on all 57: 38/38 staggered next_review correct;
19/19 pointer lines exactly-once pre-Thai; meta fields unchanged;
Thai-section counts preserved; 32 R1 bodies byte-identical, 6
gained Thai tails, 4 stayed Thai-free, 19 R3 gained only the
pointer line. All 57 writes `action=updated`, store=wiki.

## Operational finding (worth a card if it recurs)

`POST /lesson` returned **HTTP 503 at ~75.1-75.4s** for 31/56 writes
under 4-way parallelism — and the write does NOT land (verified via
op:get). Successful writes ranged 34.7-104s, so it's a slow upstream
leg (likely the mddb mirror or LiteLLM Thai call) tripping a ~75s
bound, not a fixed request cap. Mitigation: retry at 2 workers
(cleared 22) then serial (cleared last 9). Upserts are idempotent —
full-body replace means retries are safe and Thai append never
doubles. Consider defaulting the polish runner to ≤2 workers or
lengthening the door's upstream timeout.

## Deliverables

- `docs/reports/lesson-audit/lesson-polish-after-2026-12-14.json`
- `docs/ssot/jobs/education/2026-12-14-lesson-polish-pass.yml`
- Runners + per-write responses: `.dispatch-scratch/polish-20261214*.py`,
  `.dispatch-scratch/run-results-20261214*.json`
- Before/after + per-lesson action list posted to `lesson-polish-run`
  AND `lesson-audit-scheduled` card comms.

## How to verify

```
curl -s -X POST https://idc03.taila0626a.ts.net:10000/lesson \
  -H 'Content-Type: application/json' -d '{"op":"list","content":1}' \
  | python3 -c "import json,sys;d=json.load(sys.stdin);print(len(d['lessons']))"
# then apply scripts/lessons-audit.py:audit_one — expect 0 R1/R3/R4
```

lessons:
- POST /lesson 503s at ~75s under parallelism and the write silently doesn't land — verify with op:get before assuming failure/success; retry serially (upsert idempotent, Thai append can't double).
- audit_one's R3 regex needs the literal token `SSOT`/`devin-kb`/`docs/tools` — `docs/ssot/...` lowercase paths alone do NOT clear the flag; the `'''SSOT/KB pointer:'''` label is the reliable marker.
- Thai-bearing lessons MUST be re-filed with no_th=True or the door re-translates the whole body including the existing === ไทย === section.
- Thai-free non-exempt lessons: omit no_th so the LiteLLM leg appends === ไทย === (R5 bonus); ~40% degrade soft — acceptable, R5 is out of scope.
- Pointers must go BEFORE the `----`/`=== ไทย ===` tail — tail-appended pointers get dropped on re-file.
