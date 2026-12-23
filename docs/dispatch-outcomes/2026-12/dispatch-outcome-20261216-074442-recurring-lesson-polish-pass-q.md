# dispatch outcome — recurring-lesson-polish-pass-q (2026-12-16)

Card: `lesson-polish-run` (standing card, re-armed by chaba-lessons-audit).

## What was done

Refreshed flags in-session via `POST /lesson {op:list, content:1}`
(353 wiki lessons, up from 325) and applied
`scripts/lessons-audit.py:audit_one`. Before: **111 flagged rows /
43 R1-R4 polish flags** — 41x `R1:overdue` (the 2026-12-15
next_review cohort surfacing one day late), 2x `R3:no-pointer`
(set-buy-zone-screen-evidence, fleet-library-bench — both filed
2026-12-15), 0 R4, 0 level/next-review issues. R2 thin x4 and R5
consider-thai x76 left untouched per scope.

- **41x R1:overdue** → verbatim `format=wikitext` re-files through
  `POST /lesson`; `next_review` staggered 2026-12-23..29 via
  `today+7+sha1(slug)%7` (anti-mass-alignment). level/source/
  status/topic preserved by the door; explicit next_review override.
- **2x R3:no-pointer** → additive `'''SSOT/KB pointer:'''` lines
  inserted BEFORE the `----`/`=== ไทย ===` tail, each pointing at
  verified repo artifacts (set-screen/set-trail backtest reports +
  harness scripts + set-stock-screen job; lib-bench harness +
  fixtures + run ledger + BEN-2520 card). next_review=2026-12-22
  preserved (no override).
- **no_th rule**: True on 34 Thai-bearing lessons + 1 curated
  exemption (lesson-5fcc4a0a6015 devnest-layered-reports); OMITTED
  on 9 Thai-free non-exempt so the door's LiteLLM leg ran — 6
  translated clean (R5 76→70 bonus), 3 degraded soft and stay
  Thai-free (out of scope).

## Result — verified

Fresh `op:list` after all writes: **0 R1/R3/R4 flags** (signature
''); 73 flagged rows = R5 x70 + R2 thin x4 (both out of scope).
Structural check on all 43 flagged slugs: 41/41 next_review =
staggered 2026-12-23..29 exactly per formula; 2/2 R3 kept
2026-12-22; level/status/topic unchanged on all 43; 0 mismatches.
All 43 writes `action=updated`, store=wiki.

## Operational note (recurring)

The ~75s HTTP 503 ceiling from the 12-14 pass recurred: 12/43 writes
503'd at ~75.1-75.3s under 2-way parallelism (writes verified NOT
landed), all cleared by serial retry at ~35-42s each. Two
consecutive runs now — consider defaulting the polish runner to
serial/<=2 workers with retry, or a longer upstream timeout on the
door's mddb-mirror/LiteLLM leg.

## Deliverables

- `docs/reports/lesson-audit/lesson-polish-after-2026-12-16.json`
- `docs/ssot/jobs/education/2026-12-16-lesson-polish-pass.yml`
  (incl. full per-lesson action list + R3 pointer targets)
- Runners + logs: `.dispatch-scratch/polish-20261216.py`,
  `verify-20261216.py`, `polish-20261216{,-retry}.log`,
  `run-results-20261216.json`
- Before/after + per-lesson actions posted to `lesson-polish-run`
  AND `lesson-audit-scheduled` card comms.

## How to verify

```
curl -s -X POST https://idc03.taila0626a.ts.net:10000/lesson \
  -H 'Content-Type: application/json' -d '{"op":"list","content":1}' \
  | python3 -c "import json,sys;d=json.load(sys.stdin);print(len(d['lessons']))"
# then apply scripts/lessons-audit.py:audit_one — expect 0 R1/R3/R4
```

Note: the spec's door URL `.../lesson/lesson` 404s — the live door is
`POST .../lesson` (same as scripts/lessons-audit.py `LESSON_API`).

lessons:
- POST /lesson 503s at ~75s under parallelism and the write silently doesn't land — second consecutive run; retry serially (upsert idempotent). Worth a card for a runner default or door timeout fix.
- The spec's `/lesson/lesson` path is stale — the door is `POST /lesson` on the board-api base; `/lesson/lesson` returns {"error":"not found"}.
- audit_one's R3 regex needs the literal token SSOT/devin-kb/docs/tools — the `'''SSOT/KB pointer:'''` label is the reliable marker; pointers must sit BEFORE the ----/=== ไทย === tail.
- Thai-bearing lessons MUST be re-filed with no_th=True or the door re-translates the whole body including the existing === ไทย === section; Thai-free exempt slugs live in scripts/lesson-thai-exceptions.yml + meta.no_th.
