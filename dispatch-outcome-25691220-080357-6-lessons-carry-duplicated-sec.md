# dispatch outcome — lesson-thai-section-dedup

Card: `lesson-thai-section-dedup` · dispatch `25691220-080357-6-lessons-carry-duplicated-sec` · host tony-dell

## What changed

All 6 flagged lessons were re-filed through the board-api lesson door
(`POST /lesson`, `format:"wikitext"`, `no_th:true`, `from:"devin"`) with
deduped bodies — canonical shape: all unique EN sections in order, then
one `----` / `=== ไทย ===` / merged Thai section. Verified live via a
fresh `op:list content=1` (369 lessons): each slug now carries exactly
one `=== ไทย ===` marker, content matches the filed bodies
byte-for-byte, and `learned_at` / `next_review` / `status` / `level`
are preserved (the door's re-file semantics; no `next_review` override
passed — this was a dedup, not a review).

Per-lesson decisions (full detail in
`docs/ssot/jobs/education/2026-12-20-lesson-thai-dedup.yml`):

- **lesson-1e0a833ba9a6 colab-gpu-worker** — dropped a stray
  `=== ไทย ===` + verbatim duplicate of the "Console code landed" EN
  section; folded the two inline Thai summaries (`=== Thai summary ===`,
  `=== สรุปภาษาไทย ===`) into the single Thai section. EN-E
  (Assessment-first staging) remains EN-only as before.
- **lesson-549066365c71 Telegram/LINE control planes** — three
  legitimate per-section EN→Thai pairs, NOT duplicates; Thai blocks
  merged under one marker, zero content dropped.
- **lesson-b51c6748dce5 trail-stop-entry-quality-filters** — kept the
  fuller Thai translation (both data tables intact), minus its
  duplicated `# title` + `*working lesson*` meta lines; dropped the
  condensed version.
- **lesson-cec1225f6869 DevNest voice readiness** — EN1+Thai1 and
  roster-pointer EN2+Thai2 merged; no duplicates, zero content dropped.
- **lesson-e8406617e9e8 market-calendar-regime-signal-map** — Thai1 and
  Thai3 were byte-identical (sim 0.998, the true compounding artifact);
  kept the full-fidelity Thai (all tables) minus duplicated title/meta,
  dropped both condensed copies.
- **lesson-f0907411b25a Fleet-Timer-Quadlet-Cataloging** — dropped the
  second `=== ไทย ===` blob (pure EN: duplicate "Sixth probe" + unique
  "Follow-through pass" — the unique EN was kept in the body); Thai
  section = Thai-A only. Also repaired three `<host>` placeholders the
  original translation pipeline had eaten (`stacks//`,
  `host_vars//vars.yml`, `ansible/files//local-bin/`).

Line-level verification: 0 EN lines lost, 0 Thai lines lost except the
intentionally dropped duplicate blobs and the two `<host>` repairs.

## Result / verification

- 6/6 writes `action=updated`, `store=wiki`, `wiki.status=delivered`
  on the Education: pages (canonical store under
  WIKI_EDUCATION_WRITE=wiki).
- Post-write `op:list content=1`: all 6 bodies byte-identical to filed
  content; `=== ไทย ===` count = 1 each; meta preserved.
- **mddb mirror leg failed on all 6** (`urlopen error timed out` →
  `chaba-lessons` on mddb-cms `100.102.134.91:11027`, confirmed
  unreachable from tony-dell). The mirror is a retrieval index, not
  the store — the 6 docs there are stale until mddb-cms recovers or
  the mirror backfill re-runs. This matches the chronic
  `mddb-cms-wedge-watchdog@idc03` failures already tracked
  (`job-chronic-mddb-cms-wedge-watchdog-idc03` card).

## Caveats / follow-ups

- The audit signal ">1 `=== ไทย ===` marker" conflates true compounding
  duplicates with legitimate per-section Thai pairs. Only
  lesson-e8406617e9e8 had a byte-identical Thai duplicate; two lessons
  had disjoint Thai coverage that was merged, not dropped. A
  Thai-block similarity check would cut false positives — noted in the
  trail file for a possible audit-rule refinement.
- f0907411b25a's Thai-A has flattened census tables (cosmetic, from the
  original html→wikitext translation) — left as-is; flagged here in
  case a future polish pass wants to restore table markup.

spec_coverage:
  - item: "dedup 6 lessons: keep EN body + best single Thai translation, drop appended duplicate blobs"
    status: done
    note: "all 6 re-filed via /lesson wikitext+no_th; verified 1 ไทย marker each live; per-lesson drop/keep decisions documented in docs/ssot/jobs/education/2026-12-20-lesson-thai-dedup.yml"
  - item: "human/agent-reviewed dedup per lesson-polish rules"
    status: done
    note: "agent-reviewed per card's 'human/agent-reviewed' allowance; MediaWiki revision history preserves pre-dedup versions for rollback; no lesson deletes used"
  - item: "verify no pointer/meta loss (learned_at/next_review/status preserved by the door)"
    status: done
    note: "op:list readback: learned_at/next_review/status/level unchanged on all 6; SSOT/KB pointer lines verified present in EN bodies"

lessons:
  - ">1 === ไทย === marker is not proof of duplication — diff the Thai blocks first; interleaved EN→Thai pairs from sequential updates are legitimate and should be merged, not dropped."
  - "POST /lesson path is /lesson (not /lesson/lesson); op:list content=1 reads the wiki-primary store and returns full bodies in one call."
  - "format:wikitext + no_th:true on a Thai-bearing re-file preserves an existing === ไทย === section verbatim; omitting no_th re-translates the whole body and compounds the bug."
  - "Stray '=== ไทย ===' markers can precede EN content (f0907411b25a, 1e0a833ba9a6) — check the script mix inside each block, not just marker count."
  - "The door's mddb mirror leg fails soft (receipt field only); mddb-cms :11027 was unreachable during this run — check job-chronic-mddb-cms-wedge-watchdog-idc03 before assuming a write-path bug."
