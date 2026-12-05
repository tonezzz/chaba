# Dispatch outcome — recurring lesson-polish pass (2026-12-05, attempt 2)

Card: `lesson-polish-run` · dispatch `25691205-080011-recurring-lesson-polish-pass-q` · host tony-dell

## Result: DONE — 10/10 R1/R3/R4 flags cleared + 4 non-canonical titles migrated (0 dup repairs needed)

### What happened

1. **Refresh**: `POST /lesson {op:list, content:1}` → 243 lessons (wiki-primary).
   `audit_one` → **10 polish-flagged**, signature `6058ab9b1d5b48bd` —
   identical to the 07:41 scheduled audit: 10x `R1:overdue` (all
   `next_review=2026-12-04`, the 2026-11-27 cohort coming due), 0 R3/R4,
   0 level-invalid.

2. **Pre-flight title check** (yesterday's lesson applied): compared every
   flagged lesson's `wiki_title` vs `pub.lesson_wiki_title(topic)` BEFORE
   writing. 8 matched; 2 did not — `lesson-338a1d77a33d` devin-metering on
   `Education:Devin-Metering-2026-11-27` and `lesson-cd19a9bd0ebc`
   devin-spend-control on `Education:Devin-Spend-Control-2026-11-27`.
   Naive re-file would have created duplicate canonical pages (the
   lesson-401234d85872 hazard from 12-04).

3. **Migration first** (`.dispatch-scratch/lesson-migrate-20261205.py`):
   `/wiki/page` created `Education:Devin-Metering` +
   `Education:Devin-Spend-Control` with meta verbatim (learned_at,
   status=active, source=wiki-migrate), dated titles → `#REDIRECT`.

4. **Batch re-file** (`.dispatch-scratch/lesson-polish-20261205.py --run`):
   all 10 flagged lessons re-filed via `/lesson` with staggered
   `next_review` 2026-12-12..18 (`today+7 + sha1(slug)%7`). Largest body
   13,413 escaped chars — far under BODY_MAX. Migrated pair landed as
   updates: learned_at/status preserved, source normalized → link, MDDB
   mirror resynced. 10 ops, 0 failures.

5. **Corpus scan → 2 latent hazards fixed proactively**: full-corpus
   `wiki_title != lesson_wiki_title(topic)` check found exactly 2 more —
   `lesson-34d534c1f525` gemini-developer-capabilities (dated title,
   nr=2026-12-10 — would dup on the 12-11 overdue pass; this morning's
   BODY_MAX repair victim) and `lesson-347838c04ec0`
   computer-vision-yolo-retirement (case-only `YOLO`→`Yolo` drift,
   nr=2026-12-18). Both migrated **title-only** via `/wiki/page`
   (canonical create + old → #REDIRECT), NO `/lesson` re-file — nr,
   learned_at, status, prose source, no_th, and the 26,852-char body all
   preserved verbatim. Reversible; closes the dup window before they
   come due.

6. **After-state**: fresh `op:list` + `audit_one` → **0 R1/R3/R4**
   (sig=''), 243 lessons / 243 unique slugs / **0 non-canonical titles
   corpus-wide**, 61 flagged rows = R5 x58 + R2 thin x5 (both out of
   scope). Note: the door's `_gemini_thai` free-translation lane did not
   append `=== ไทย ===` to any of the 6 Thai-free non-exempt re-files
   (silent degrade by design) — R5 unchanged at 58.

### Deliverables

- `docs/reports/lesson-audit/lesson-polish-after-2026-12-05.json` — post-pass audit report
- `docs/ssot/jobs/education/2026-12-05-lesson-polish-pass.yml` — full trail
- `.dispatch-scratch/lesson-migrate-20261205.py` + `lesson-polish-20261205.py` — staged runners (--plan/--run/--verify)
- Card comms posted to `lesson-polish-run` + `lesson-audit-scheduled`.

### How to verify

- `POST /lesson {"op":"list","content":1}` then `audit_one` → 0 R1/R3/R4, sig=''.
- Corpus scan: every row's `wiki_title == lesson_wiki_title(topic)` — 0 mismatches.
- `Education:Devin-Metering`, `Education:Devin-Spend-Control`,
  `Education:Gemini-Developer-Capabilities`,
  `Education:Computer-Vision-Yolo-Retirement` each exist once with correct meta;
  the four old titles contain only `#REDIRECT`.

lessons:
- The wiki_title pre-flight check paid off immediately: 2 of 10 flagged lessons were on dated titles — migrating BEFORE the batch meant zero dup repairs (vs create-then-repair yesterday). Keep the check in build_ops.
- The corpus scan is cheap and worth repeating every pass: it found 2 latent dup hazards (one due in 5 days) that no flag would have surfaced. Now 0/243 non-canonical — consider adding the mismatch count to lessons-audit.py's report.
- Migrate-title-only (no /lesson re-file) is the right tool for UNFLAGGED lessons: preserves nr/source/status byte-for-byte; a re-file would normalize source→link and fire the Thai lane.
- Snapshot caveat: the runner's --verify deletes .dispatch-scratch/lessons-snapshot.json without re-saving — re-run fetch-lessons.py if a later script needs the snapshot.
- _gemini_thai didn't fire on 6 Thai-free re-files (R5 flat at 58) — silent degrade; if Thai coverage matters, check the LiteLLM lane separately.
