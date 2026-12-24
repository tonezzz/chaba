# dispatch outcome — recurring-lesson-polish-pass-q (2026-12-13)

Card: `lesson-polish-run` (standing, auto-queued by chaba-lessons-audit).
Dispatch: 20261213-074618 on tony-dell worktree.

## What happened

Daily R1/R3/R4 polish pass over the WP `lesson` CPT (wiki-primary store).

- Refreshed flags live: `POST /lesson {op:list, content:1}` -> 297
  lessons with bodies (up from 288 — 9 new filings since yesterday,
  incl. the trade/vi-quant/gold cluster); applied
  `scripts/lessons-audit.py:audit_one`.
- Before: 297 lessons / 110 flagged rows / **30 polish flags — 26x
  R1:overdue** (next_review=2026-12-12, the 12-05 staggered cohort)
  **+ 4x R3:no-pointer** (all filed 2026-12-12, next_review=2026-12-19).
  0 R4:orphan, 0 level-invalid/no-next-review.
- Dup-hazard pre-scan: all 297 `wiki_title` vs
  `pub.lesson_wiki_title(topic)` — 0 mismatches, 0 dup topics.
- Actions (all via board-api `/lesson` door, `format=wikitext`):
  - 26x R1:overdue -> re-file, bodies verbatim, staggered
    `next_review = today+7+sha1(slug)%7` -> 2026-12-20..26.
    `no_th=True` on 17 Thai-bearing + 1 Thai-free exempt; omitted on 9
    Thai-free non-exempt so the door's free TH leg could run — 8
    translated clean (`=== ไทย ===` appended, R5 87->79 bonus),
    `lesson-3374bd94986e` degraded soft (stays Thai-free non-exempt).
  - 4x R3:no-pointer -> additive `'''SSOT/KB pointer:'''` line inserted
    at end of EN body BEFORE the `----`/`=== ไทย ===` tail:
    - vi-quant-hybrid-framework -> `docs/ssot/jobs/analysis/2026-12-12-vi-score-phase0.yml` + phase-0 card
    - vortex-indicator-vi-trading-strategy -> same dossier + sibling lesson
    - ylg-gold-trade-reconciliation -> `docs/ssot/jobs/experiments/2026-12-12-ylg-email-gold-position-sync.yml`
    - MTFA -> card `mtf-trend-overlay-gold-strategy`
    All kept `next_review=2026-12-19` (passed explicitly; not overdue).
- Probe-first write confirmed the write path; all 30 returned
  `action=updated` (no `created` dup alarms), wiki+mddb delivered.

## Result

After fresh `op:list content=1` re-audit: **297 lessons / 83 flagged
rows / 0 R1/R3/R4** (remainder R5 x79 + R2 thin x5 — both out of
scope). Verification: 26/26 staggered next_review confirmed;
level/status/learned_at/source unchanged on all 30; each R3 pointer
present exactly once and positioned before `=== ไทย ===`; Thai-bearing
lessons retain exactly one `=== ไทย ===` section.

One caveat on verification method: `audit_one`'s `body_len` strips
`<[^>]+>` as if HTML — comparison text like `EBITDA<3` or
`close <200w SMA` opens false-positive "tag" matches spanning ~2.5KB
of real content (vi-quant: a `<200w SMA...>` match ran from EN Layer-3
into the Thai section, so its body_chars was unchanged despite the
+234ch pointer). Content integrity was therefore verified
structurally, not by body_chars delta. The pointer itself sits inside
that eaten span, which is why the naive delta read 0 — no data was
lost; the stored page is complete (Thai tail ends mid-file correctly,
verified line-by-line).

## Deliverables

- `docs/reports/lesson-audit/lesson-polish-after-2026-12-13.json` —
  after-audit report (0 polish flags).
- `docs/ssot/jobs/education/2026-12-13-lesson-polish-pass.yml` — job
  trail with per-lesson next_review map + the audit-metric gotcha.
- `.dispatch-scratch/lesson-polish-20261213.py` +
  `run-results-20261213.json` + `audit-refresh-20261213.json` +
  `audit-after-20261213.json` + `lessons-after-20261213.json` —
  runner, per-write responses, before/after audit rows, post-write
  full dump.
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

Spot-check: `lesson-2113593b0847` has the SSOT/KB pointer line
immediately before `----`/`=== ไทย ===`; `lesson-b01102b71854`
next_review=2026-12-26; `lesson-05458fe8e5d3` gained a Thai section.

lessons:
- audit_one body_len uses `re.sub(r"<[^>]+>","",content)` — angle-
  bracket math (`EBITDA<3`, `close <200w SMA`) creates false-positive
  "tag" matches spanning KBs of real content; body_chars deltas are
  unreliable on such lessons (verify structure instead). R2:thin
  inherits the same noise. Candidate follow-up: tighten the regex.
- `fetch-lessons.py` overwrites `.dispatch-scratch/lessons-snapshot.json`
  — copy it to a dated name BEFORE re-fetching for after-audit diffs,
  or the pre-write snapshot is lost (hit this; recovered via
  audit-refresh body_chars + structural checks).
- The 4 R3:no-pointer flags were all first-day filings (2026-12-12
  trade/vi-quant/gold cluster) — verdict-shaped lessons land without
  pointers; expect recurrence as that cluster grows.
- Thai-free non-exempt re-files: 8/9 LiteLLM Thai legs succeeded this
  run (~1 slow first write ~6min while the door translated; rest of
  batch fast). Degraded lessons just stay Thai-free — harmless.
