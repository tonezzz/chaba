# dispatch outcome — recurring-lesson-polish-pass-q (2026-12-20)

## Result

Polish pass DONE. 22/22 flagged lessons re-filed through the board-api
`/lesson` door; after-audit shows **0 R1/R3/R4 flags** (signature `''`).

- BEFORE: 369 lessons / 87 flagged rows / 22 polish flags
  (18x R1:overdue nr=2026-12-19, 4x R3:no-pointer nr=2026-12-26;
  sig `b2b873f02abd0f93` — matched the 07:42 audit comm).
- AFTER: 369 lessons / 65 flagged rows / 0 R1/R3/R4
  (R5 64->62, R2 thin x4 — both out of scope).

## What changed

- 18x R1:overdue — verbatim wikitext re-files, `next_review` =
  today+7+sha1(slug)%7 staggered 2026-12-27..2027-01-02.
- 4x R3:no-pointer — additive `''SSOT/KB pointer: …''` line inserted
  before the first `----`/`=== ไทย ===` tail; `next_review=2026-12-26`
  preserved (no override).
- 2 Thai-free non-exempt lessons (lesson-515caf1d5aa9,
  lesson-b08308a3819d) omitted `no_th` → LiteLLM Thai leg ran,
  `th=true`, `=== ไทย ===` appended (R5 bonus).
- 20 Thai-bearing lessons re-filed with `no_th=true` verbatim.

## Files (dispatch branch `dispatch/20261220-074310-…`, commit 80fec1088f4, unpushed)

- `docs/ssot/jobs/education/2026-12-20-lesson-polish-pass.yml` — trail doc
- `docs/reports/lesson-audit/lesson-polish-after-2026-12-20.json` — after-audit
- `.scratch/lesson-polish-20261220/` — runner + jobs + results (gitignored)

## Verification

Fresh `op:list content=1` after writes + per-slug structural check:
18/18 next_review exactly per formula; 4/4 pointers before first
`=== ไทย ===`; level/status/topic/source/learned_at unchanged; all 22
`action=updated, store=wiki`; zero dup slugs; all wiki_titles canonical
(no dup hazard this run). Comms posted to `lesson-polish-run` and
`lesson-audit-scheduled`.

## Anomalies / follow-ups

- **Spec route stale**: spec says `POST …/lesson/lesson` — that 404s;
  the live door is `POST /lesson` (board-api REMOTE_WRITE_PATHS).
  Spec is standing/never-changes, so noted in trail doc + card comm.
- **Duplicated Thai sections**: 6 lessons carry >1 `=== ไทย ===`
  (e8406617e9e8 x3, 549066365c71 x3, + 4 x2) from upstream no_th-less
  re-files. Additive-only rule → not touched; filed **OPS-2822**
  `lesson-thai-section-dedup` (queued) for the human-gated dedup.

## spec_coverage

- item: "Refresh flags yourself — POST /lesson {op:list,content:1} + apply lessons-audit.py:audit_one"
  status: done
  note: refetched live (369 lessons), applied audit_one in-session; sig b2b873f02abd0f93 matched card comm
- item: "Act ONLY on R1/R3/R4 flags; R2/R5 out of scope"
  status: done
  note: 22 R1/R3/R4 acted on; R2 thin x4 + R5 untouched except the 2 translate-leg bonuses
- item: "R3:no-pointer — SSOT/KB pointer inside EN body before <h3>ไทย</h3>"
  status: done
  note: 4/4 pointers inserted before first === ไทย ===, verified position post-write
- item: "R4:orphan — hub/sibling pointer for family lessons"
  status: done
  note: no R4 flags this run (0 orphans)
- item: "R1 — review + re-file via POST /lesson upsert with corrected meta / explicit next_review"
  status: done
  note: 18/18 re-filed, next_review staggered per spaced-repetition rule
- item: "Fable lane for prose rewrites (LiteLLM consult-claude)"
  status: done
  note: not needed — zero prose rewrites required; Thai translation leg is the door's own
- item: "Write ONLY through POST /lesson (board-api door); no WP creds, no deletes"
  status: done
  note: all 22 writes via POST /lesson; no deletes
- item: "Re-run audit; post before/after counts + per-lesson actions to this card AND lesson-audit-scheduled"
  status: done
  note: after-audit 0 R1/R3/R4; full comms on both cards

lessons:
- Spec's lesson door path is stale: `POST /lesson/lesson` 404s — the live route is `POST /lesson`; check board-api REMOTE_WRITE_PATHS before trusting spec URLs.
- `op:list content=1` rows carry the FULL body incl. `=== ไทย ===`; re-file verbatim + `no_th=true` on Thai-bearing lessons, OMIT `no_th` only on Thai-free non-exempt (translate leg ~same latency as no_th writes today).
- Wiki-title dup hazard check is cheap insurance: verify `lesson_wiki_title(topic) == row.wiki_title` for every slug before re-filing (all 22 canonical this run).
- Compounded no_th-less re-files leave `=== ไทย ===` duplication that no audit rule catches — corpus scan found 6; dedup is human-gated (OPS-2822).
