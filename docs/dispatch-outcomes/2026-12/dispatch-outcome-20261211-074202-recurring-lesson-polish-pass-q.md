# Dispatch outcome — recurring-lesson-polish-pass-q (2026-12-11)

Card: `lesson-polish-run` (standing, auto-queued by chaba-lessons-audit).
Host: mn01. Branch: `dispatch/20261211-074202-recurring-lesson-polish-pass-q`.

## Result: DONE — 29/29 R1/R3/R4 flags cleared, 0 failures

**Before:** 288 lessons, 116 flagged rows, 29 polish-flagged
(28x R1:overdue all next_review=2026-12-10, 1x R3:no-pointer on
lesson-61a68f0ff43e devjev; 0 R4).
**After:** 288 lessons, 90 flagged rows, **0 R1/R3/R4** (signature '');
remainder = R5 consider-thai x87 + R2 thin x5 (both out of scope).
R5 dropped 88->87 as a bonus (one lesson gained its Thai section).

## Per-lesson actions

- **28x R1:overdue** -> `POST /lesson` upsert `format=wikitext`, bodies
  byte-identical, staggered `next_review` 2026-12-18..24 via
  `sha1(slug)%7` off today+7 (anti-mass-alignment rule). learned_at /
  level / status / source / no_th preserved by the door.
  - 26 re-filed with `no_th=True` (25 Thai-bearing skip re-translate;
    1 Thai-free already-exempt keeps exemption).
  - 2 Thai-free non-exempt (`lesson-021c1115f64a`,
    `lesson-ad209dd0ef19`) re-filed WITHOUT no_th so the free LiteLLM
    leg could run: 021c translated clean (+1872ch `=== ไทย ===`, R5
    cleared, no exemption minted); ad209 degraded soft, stays
    Thai-free non-exempt.
- **1x R3:no-pointer** (`lesson-61a68f0ff43e` devjev) -> additive
  `'''SSOT/KB pointer:'''` line appended to EN body tail (+364ch;
  real artifacts: ncm-code-blocks design-review + variant-b-p3-shadow
  job trails, devjev-education-publish card OPS-2155,
  docs/kb/jev-code-decision.md OPS-0825,
  docs/kb/ncm-jev-nest-exploration-procedure.md). `next_review`
  preserved at 2027-01-09 via explicit override.

## Notable: canonical-title dup found + repaired in-pass

`lesson_wiki_title("devjev")` derives `Education:Devjev`, but the lesson
was published at `Education:DevJev` (explicit meta.wiki_title). The
/lesson re-file returned `action:"created"` — it made a SECOND page
(op:list showed the slug twice, 289 rows). Repaired per the 12-05
migration playbook, inverted:

1. `POST /publish` kind=lesson sinks=[wiki-education]
   meta.wiki_title=Education:Devjev — rewrote the derived-title page as
   canonical (pointer content, `learned_at` restored to 2026-12-10 —
   the create path had drifted it to 2026-12-11; MDDB mirror updated via
   on_delivered hook).
2. `POST /wiki/page` — `Education:DevJev` -> `#REDIRECT [[Education:Devjev]]`.

Post-repair: 288 rows, zero dup slugs, single devjev row. Corpus scan
(`wiki_title != lesson_wiki_title(topic)` over all lessons): devjev was
the ONLY non-canonical title — no other latent dup hazards.

## Verification

- Fresh `op:list content=1` after all writes: 0 R1/R3/R4, sig ''.
- Per-slug before/after diff: 27x byte-identical bodies; 021c1115f64a =
  before + Thai tail; devjev = before + pointer tail; learned_at/level/
  status/no_th unchanged on all 29.
- All writes returned wiki+mddb delivered.

## Deliverables

- Trail: `docs/ssot/jobs/education/2026-12-11-lesson-polish-pass.yml`
- Report: `docs/reports/lesson-audit/lesson-polish-after-2026-12-11.json`
- Runner + snapshots: `.dispatch-scratch/lesson-polish-20261211.py`,
  `run-results-20261211.json`, `list-20261211.json`, `list-after.json`,
  `audit-20261211.json`, `audit-after-20261111.json`
- Comms posted to `lesson-polish-run` AND `lesson-audit-scheduled`.
- Commit `08a295e34ef` on the dispatch branch (not pushed).

lessons:
- "A 'created' (not 'updated') response on a /lesson re-file is a dup-hazard alarm: lesson_wiki_title(topic) derives the target title, so any lesson published under a different explicit wiki_title gets a SECOND page on first re-write. Scan op:list rows for wiki_title != pub.lesson_wiki_title(topic); repair = /publish to the derived title, then #REDIRECT the drifted one."
- "The /lesson create path stamps learned_at=today — a dup-create silently drifts first-learn provenance by a day; check meta.learned_at after any unexpected 'created' and restore via /publish meta."
- "op:get {op:list,content:1} row count is the dup detector: rows > unique slugs means two Education: pages share a topic (template meta.topic -> slug is title-independent)."
