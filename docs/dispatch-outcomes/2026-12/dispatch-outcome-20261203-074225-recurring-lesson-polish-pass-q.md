# Dispatch outcome — recurring lesson-polish pass (2026-12-03, attempt 7)

Card: `lesson-polish-run` · dispatch `20261203-074225-recurring-lesson-polish-pass-q` · host idc02

## Result: DONE — 166/166 R1/R3/R4 flags cleared, plus a silent data-loss bug found and repaired

### What happened

1. **Refresh**: `POST /lesson {op:list, content:1}` → 240 lessons (note: the
   working door is `/lesson`, not `/lesson/lesson` as the card spec literally
   writes). audit_one → **166 polish-flagged**: 165x `R1:overdue` (ALL with
   `next_review=2026-12-02` — a mass alignment stamped by the 2026-11-25 bulk
   re-file, 163 lessons share `meta.updated=2026-11-25`) + 1x
   `R3:no-pointer` (`lesson-729dc156d0ac` jev-decision-layer-fleet-assessment).
   0 R4, 0 level-invalid.

2. **Main pass** (`.dispatch-scratch/lesson-polish-20261203.py --run`):
   - 165 overdue → `/lesson` re-file, `next_review` **staggered**
     2026-12-10..16 via `sha1(slug)%7` (~21-28/day) instead of one uniform
     date — prevents the cohort re-aligning into another ~165-flag audit
     every week. level/source/status/learned_at preserved; `no_th` set on
     Thai-bearing + 2 exempt Thai-free lessons, omitted on 20 Thai-free
     non-exempt (free translation degraded soft again — no wrongful
     exemptions minted).
   - R3 lesson → additive `SSOT/KB pointer:` line before `=== ไทย ===`,
     re-filed with nr preserved (2026-12-09).

3. **BUG FOUND + FIXED**: verification diff showed 6 re-filed lessons lost
   content tails. Root cause: `scripts/board/publication.py`
   `validate_event()` truncates `ev["body"]` to `BODY_MAX=20000`, and
   `/lesson` sends content html-escaped — escaped bodies >20000 chars are
   silently cut before `html_to_wikitext` + the wiki edit. Reproduced
   byte-exact. **Silent data loss** (Thai sections, pointers, follow-up
   sections gone; write still returns success).
   - Restored all 6 **byte-identical** via `POST /wiki/page` raw wikitext
     (`.dispatch-scratch/lesson-polish-20261203-repair.py`) — the guarded
     door admits `Education:` titles with a 200KB cap and bypasses
     validate_event entirely.
   - **Latent victim**: `lesson-34d534c1f525` (escaped >20000, not flagged
     today — will truncate on its next `/lesson` write).
   - **Caveat**: `/wiki/page` does NOT sync the MDDB `chaba-lessons`
     mirror — mirror holds truncated revisions for the 6 until a code fix.
   - **Bug carded**: `OPS-1672` / `lesson-body-max-20000-silent-truncation-190549`
     (backlog, high) with fix options.

4. **After-state**: fresh `op:list` + audit_one → **0 R1/R3/R4** (sig=''),
   61 flagged rows = R5 x58 + R2 thin x5 (both out of scope). R5 returned to
   pre-pass 58 once the truncated Thai section was restored. Full-fidelity
   audit of all 166 re-files: 160 byte-identical, 6 confirmed
   BODY_MAX-truncations (all repaired), 0 other mismatches.

### Deliverables

- `docs/reports/lesson-audit/lesson-polish-after-2026-12-03.json` — post-pass audit report
- `docs/ssot/jobs/education/2026-12-03-lesson-polish-pass.yml` — full trail
- `.dispatch-scratch/lesson-polish-20261203.py` + `-repair.py` — staged runners (--plan/--run/--verify)
- Card comms posted to `lesson-polish-run` + `lesson-audit-scheduled`; bug card OPS-1672 filed.

### How to verify

- `POST /lesson {"op":"list","content":1}` then apply
  `scripts/lessons-audit.py:audit_one` → 0 R1/R3/R4 rows.
- Spot-check any of the 6 repaired slugs via `op:get` — content length ==
  pre-pass snapshot (e.g. lesson-f9068ebe2181 = 24047 chars).

lessons:
- `/lesson` re-file truncates any lesson whose html-escaped body exceeds publication.BODY_MAX=20000 — verify content length after EVERY re-file of a >15K-char lesson; oversized ones can only be fixed via POST /wiki/page raw wikitext (Education: prefix, 200KB cap).
- Mass next_review alignment (one bulk re-file stamping the same date on 160+ lessons) recreates a giant audit flag set weekly — stagger next_review = today+7 + sha1(slug)%7 to keep cohorts spread.
- The working lesson door is `POST https://idc03.taila0626a.ts.net:10000/lesson` (the card spec's `/lesson/lesson` path 404s).
- `html.escape(content, quote=False)` produces identical html_to_wikitext output as quote=True for this pipeline (entities decode back) but is ~25% shorter — matters near the 20k cap.
- Board write lock saturates under kanban-commit races — retry /card + /comment POSTs after ~15-45s.
