# Dispatch outcome — recurring lesson-polish pass (2026-12-04, attempt 8)

Card: `lesson-polish-run` · dispatch `20261204-183640-recurring-lesson-polish-pass-q` · host idc02

## Result: DONE — 11/11 R1/R3/R4 flags cleared, plus a live dup-hazard catch + same-session repair

### What happened

1. **Refresh**: `POST /lesson {op:list, content:1}` → 243 lessons (working
   door is `/lesson`, not the spec's literal `/lesson/lesson`).
   `audit_one` → **11 polish-flagged**, same signature as the 07:41
   scheduled audit (`4b5a9e0a85219efd`): 10x `R1:overdue` (all
   `next_review=2026-12-03`) + 1x `R3:no-pointer`
   (`lesson-6b97f4617b12` omen-local-coding-models-verdict, nr=2026-12-10,
   not due). 0 R4, 0 level-invalid.

2. **Main pass** (`.dispatch-scratch/lesson-polish-20261204.py --run`,
   adapted from the 12-03 runner):
   - 10 overdue → `/lesson` re-file, `next_review` **staggered**
     2026-12-12..17 via `sha1(slug)%7` (anti-realignment rule). All bodies
     <9K chars escaped — far under `BODY_MAX=20000`, so the OPS-1672
     silent-truncation bug could not bite.
   - R3 lesson → additive `SSOT/KB pointer:` line (ssot.model-routing.yml,
     ssot.llm-gateway.yml, ssot.hardware.yml) inside the EN body BEFORE
     `=== ไทย ===` (verified position 2011 < 2354), nr preserved.
   - `no_th` per established semantics; the one Thai-free non-exempt
     re-file (d9a60705d09e) got the door's free Thai append — R5 59→58.

3. **DUP HAZARD HIT + REPAIRED**: `lesson-401234d85872`
   kk-cms-only-memory-pilot lived on non-canonical title
   `Education:Kaewta-CMS-only-memory-pilot`. The door upserts by
   `lesson_wiki_title(topic)`, so the re-file **created**
   `Education:Kk-Cms-Only-Memory-Pilot` — two pages, same
   `lesson-<md5(topic)>` slug, divergent meta (new page had degraded
   `learned_at=2026-12-04`, old page still overdue → still flagged).
   Caught on verify. Repaired via the 11-30 canonical-migration pattern
   (`.dispatch-scratch/lesson-polish-20261204-repair.py`):
   `/wiki/page` rewrote the canonical page with restored provenance
   (learned_at=2026-11-26), old page → `#REDIRECT`, then a `/lesson`
   re-file let the preserve-merge pick up learned_at and resynced the
   MDDB mirror. Final: 1 row, nr=2026-12-12, body byte-identical 2816ch.

4. **After-state**: fresh `op:list` + `audit_one` → **0 R1/R3/R4**
   (sig=''), 243 lessons / 243 unique slugs / 61 flagged rows =
   R5 x58 + R2 thin x5 (both out of scope).

### Deliverables

- `docs/reports/lesson-audit/lesson-polish-after-2026-12-04.json` — post-pass audit report
- `docs/ssot/jobs/education/2026-12-04-lesson-polish-pass.yml` — full trail
- `.dispatch-scratch/lesson-polish-20261204.py` + `-repair.py` — staged runners (--plan/--run/--verify)
- Card comms posted to `lesson-polish-run` + `lesson-audit-scheduled`.

### How to verify

- `POST /lesson {"op":"list","content":1}` then apply
  `scripts/lessons-audit.py:audit_one` → 0 R1/R3/R4 rows, sig=''.
- `op:list` shows `lesson-401234d85872` exactly once on
  `Education:Kk-Cms-Only-Memory-Pilot` with nr=2026-12-12,
  learned_at=2026-11-26.
- `Education:Kaewta-CMS-only-memory-pilot` now contains only
  `#REDIRECT [[Education:Kk-Cms-Only-Memory-Pilot]]`.

lessons:
- The /lesson door upserts by `lesson_wiki_title(topic)`, NOT by slug — a lesson on a non-canonical `Education:` title silently CREATES a duplicate page (same slug, divergent meta). Check `wiki_title` vs `lesson_wiki_title(topic)` in build_ops BEFORE re-filing; mismatch → /wiki/page migration path first.
- Dup-repair order that works: (1) /wiki/page rewrite canonical page with restored meta, (2) old page → #REDIRECT, (3) /lesson re-file so preserve-merge picks up learned_at and the MDDB mirror resyncs (mirror does NOT follow /wiki/page writes).
- A fresh dup can hide in plain sight: op:list returns BOTH pages as rows with the same slug — verify slug uniqueness after any pass that touches title-mismatched lessons.
- Board /comment POSTs 503 'lock saturated' under kanban-commit races — retry after ~15-45s; the progress comment needed one retry this run.
- Stagger rule continues to hold: nr = today+7 + sha1(slug)%7 → 2026-12-12..17 spread the cohort ~1-4/day.
