# Dispatch outcome — recurring lesson-polish pass (2026-12-31)

Card: `lesson-polish-run` · dispatch `20261231-003554-recurring-lesson-polish-pass-q` · host tony-macbook.

## Result

Polish pass complete: **49 → 0 R1/R3/R4 flags** across 383 lessons.

- Refreshed flags in-session via `POST /lesson {op:"list", content:1}` +
  `scripts/lessons-audit.py:audit_one` — 49 polish-flagged (the 2026-12-30
  audit comm said 28; every `next_review=2026-12-30` lesson crossed the
  overdue boundary overnight, so the true set was larger).
- 48× `R1:overdue` → verbatim wikitext re-files through `POST /lesson`
  (`format=wikitext`, `next_review` override = today+7+sha1(slug)%7 →
  2027-01-07..2027-01-13). Readback verified: all 49 carry the formula
  date, 0 mismatches.
- 1× `R3:no-pointer` (`lesson-8460dd243623` host-igpu-evaluation) →
  additive `''SSOT/KB pointer:''` line inserted in the EN body before the
  `----` / `=== ไทย ===` tail, pointing at
  `docs/reports/host-igpu-evaluation-2026-12-30.md`, card
  `host-igpu-efficiency-eval-report.yml` (KNB-3747), and the
  `ssot.hardware.yml` capability entry. Re-filed in the same write.
- 0 R4:orphan, 0 level-invalid, 0 no-next-review.
- `no_th` handled per established pass rules: `no_th:true` on the 47
  Thai-bearing + 1 Thai-free exempt lesson (verbatim, translate leg
  skipped); omitted on the 1 Thai-free non-exempt lesson
  (`lesson-dcfa04dfe8ad`, 41KB) — translate leg ran, returned Thai-free
  (`th:false`, free-tier timeout on oversized content), stays
  R5-flagged which is out of scope.
- All 49 writes: `action=updated`, wiki `delivered` + MDDB `delivered`
  on every one (49/49 ok, 0 failures).
- Post-pass re-audit (fresh `op:list content=1`): **0 R1/R3/R4 flags**;
  remaining flags are R5 consider-thai ×46 + R2 thin ×4 — both out of
  scope per standing spec.

Trail: `docs/ssot/jobs/education/2026-12-31-lesson-polish-pass.yml`
(full per-date slug→topic map, verification, anomalies). Runner +
raw artifacts in `.scratch/lesson-polish-20261231/` and
`data/lesson-polish-20261231/` (gitignored). Results posted to
`lesson-polish-run` and `lesson-audit-scheduled`.

spec_coverage:
  - item: "Refresh flags via POST /lesson op:list content=1 + audit_one; act only on R1/R3/R4"
    status: done
    note: "383 lessons re-audited in-session; 49 R1/R3/R4 flags found and acted on; R2/R5 untouched per spec"
  - item: "R3:no-pointer — SSOT/KB pointer inside EN body before Thai section"
    status: done
    note: "lesson-8460dd243623 got additive pointer line before ----/=== ไทย ===; verified in post-write readback"
  - item: "R4:orphan — hub/sibling pointer for family lessons"
    status: done
    note: "0 R4 flags in the refreshed set — nothing to do"
  - item: "R1:overdue/no-next-review/level-invalid — re-file via POST /lesson upsert with corrected meta + explicit next_review"
    status: done
    note: "48 overdue re-filed verbatim wikitext, staggered next_review 2027-01-07..13, readback-verified 49/49; no level-invalid/no-next-review flags existed"
  - item: "Fable lane for prose rewrites; additive edits only"
    status: done
    note: "No prose rewrites needed — only an additive pointer line; no existing pointers/Thai/provenance dropped (verified)"
  - item: "Write ONLY through POST /lesson door; no WP creds, no deletes"
    status: done
    note: "All 49 writes via POST https://idc03.../lesson; 0 deletes; spec's /lesson/lesson path confirmed 404 (5th pass noting) — used live /lesson route"
  - item: "Re-run audit; post before/after counts + per-lesson action list to this card AND lesson-audit-scheduled"
    status: done
    note: "Post-pass audit 49->0; full comms with per-lesson list posted to both cards"

lessons:
  - "The Thai separator in wikitext bodies is '\\n\\n----\\n\\n=== ไทย ===' (blank lines around the rule) — a '\\n----\\n=== ไทย ===' marker silently misses; locate '=== ไทย ===' and insert before the preceding '----'."
  - "Audit-comm flag counts lag reality: lessons crossing next_review between the 07:40 audit and the polish run add to the set — always refresh via op:list content=1, never trust the comm count."
  - "lessons-audit crash-resume: the runner writes refile-results.json only at end — seed it with already-OK slugs before re-running or completed writes get duplicated."
  - "POST /lesson (not /lesson/lesson) remains the live route — the standing spec's URL has been wrong for 5 consecutive passes; worth fixing POLISH_SPEC in scripts/lessons-audit.py."
