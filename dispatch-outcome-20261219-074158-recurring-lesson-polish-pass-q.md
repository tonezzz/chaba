# Dispatch outcome — lesson-polish pass 2026-12-19

Card: `lesson-polish-run` (standing, re-armed by chaba-lessons-audit 2026-12-19 07:41 run — 51 R1/R3/R4 flags).

## What was done

1. Refreshed flags in-session: `POST /lesson {"op":"list","content":1}` → 357 lessons; ran
   `scripts/lessons-audit.py:audit_one` over all rows → **51 polish flags** (sig `15bb2c5d9a3c9ed0`,
   matching the 07:41 audit comm): **50x R1:overdue** (next_review cohort 2026-12-16..18 surfacing
   1-3 days late) + **1x R3:no-pointer** (`lesson-b15cae6063c3` tony-dell usb camera). 0 R4,
   0 level-invalid, 0 no-next-review.
2. Pre-flight checks: all 51 `wiki_title`s equal `lesson_wiki_title(topic)` (no dated/kebab dup
   hazard like 12-05); slug/md5 round-trip clean on all.
3. Writes — all through `POST /lesson` (board-api door), `format=wikitext`, serial cadence:
   - **50x R1**: verbatim wikitext re-file, `next_review = 2026-12-19 + 7 + sha1(slug)%7`
     → staggered 2026-12-26..2027-01-01 (anti-mass-alignment, same rule as prior passes).
   - **1x R3**: additive `'''SSOT/KB pointer:'''` line inserted before the `----`/`=== ไทย ===`
     tail pointing at `docs/ssot/infrastructure/ssot.ip-camera.yml`, `docs/kb/host-cam-onboard.md`,
     and card `dell-usb-camera-integration`; next_review=2026-12-25 preserved (no override).
   - `no_th=true` on 44 Thai-bearing/exempt lessons (skip re-translate); omitted on 6 Thai-free
     non-exempt so the door's LiteLLM leg ran — **all 6 translated clean** (bonus R5 70→64,
     exactly one `=== ไทย ===` each, no doubling).
   - level/source/status preserved per lesson from existing meta.
4. Result: **51/51 writes `action=updated`, store=wiki delivered, zero retries** (~6-17s each,
   median ~8.5s — much faster than the 35-42s + 75s-503-ceiling pattern of 12-14/12-16).

## Verification (fresh op:list content=1 after writes)

- **Before**: 357 lessons / 116 flagged rows / 51 R1-R4 flags (sig 15bb2c5d9a3c9ed0)
- **After**: 357 lessons / 67 flagged rows / **0 R1-R4** (sig '') — remainder R5 x64 + R2 thin x4,
  both out of scope.
- 50/50 next_review exact-match the staggered formula; R3 lesson kept 2026-12-25; level/status/topic
  unchanged on all 51; R3 pointer verified before `=== ไทย ===`; 0 dup slugs.
- After-report committed: `docs/reports/lesson-audit/lesson-polish-after-2026-12-19.json`.
- Trail doc: `docs/ssot/jobs/education/2026-12-19-lesson-polish-pass.yml` (YAML + prose-smell clean).

## How to verify

- `python3 -c` audit re-run, or read `docs/reports/lesson-audit/lesson-polish-after-2026-12-19.json`
  (`polish_flagged: 0`, `polish_signature: ""`).
- Spot-check any slug via `POST /lesson {"op":"get","slug":"lesson-<id>"}` — next_review in
  2026-12-26..2027-01-01; the R3 lesson shows the SSOT/KB pointer line before `=== ไทย ===`.
- Card comms on `lesson-polish-run` + `lesson-audit-scheduled` carry the before/after summary.

## Notes

- Write path was fast this run — serial cadence sufficed; no 503s. The 12-14/12-16 parallelism
  failure mode did not recur (likely load-related, not structural).
- Corpus 353→357 since 12-16; the weekly overdue cohort now dominates R1 flags (50/51) — expect
  recurrence next week.

lessons:
- Wiki `----`/`=== ไทย ===` tail has blank lines (`\n\n----\n\n=== ไทย ===`), not the tight `\n----\n=== ไทย ===` — match with a regex or inspect bytes before inserting pointers.
- `/lesson` list door is `/lesson` not `/lesson/lesson` (the spec's `{API}/lesson` already includes the path — appending `/lesson` again 404s).
- Per-slug next_review dates in trail docs must be generated from the after-fetch, not hand-written — sha1%7 stagger is not intuitively predictable.
- `ssot-prose-smell.py` takes `--file`, not a positional arg; `ssot-validate-refs.py` scans the whole tree (slow, ~2min) — pre-existing YAML_ERRORs in unrelated files are not yours.
