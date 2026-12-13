# dispatch-outcome — lessons-mddb-mirror-thin (OPS-2015)

## What was found

The card premise was stale: `chaba-lessons` did not hold 2 docs — it held
**253**, covering all but 13 of the 263 unique wiki lesson slugs (WP's 137
lessons are a subset of wiki; verified via board-api `/lesson
op:list source=wiki|wp|mddb` and MDDB `/v1/search` directly).

Root cause of the real gap: `kind=lesson` events published straight to the
`wiki-education` sink — `/publish` with explicit
`sinks=["wiki-education"]` (e.g. `scripts/wiki-lesson-migrate.py --apply`,
and the 2026-12-06 Cape Town batch, OPS-1853) — bypass `do_lesson` entirely,
so they landed in `Education:` with **no MDDB mirror doc**. `do_lesson`
itself dual-writes correctly on all three store modes.

## What changed (commit c5debee8bbf on dispatch branch)

- Backfilled the 13 missing lessons via
  `scripts/board/lesson-mddb-backfill.py --source wiki --only <slug>` —
  mirror now holds **266 docs**, zero wiki slugs missing.
- `scripts/board/publication.py`: `WikiLessonSink` gains an optional
  `on_delivered` hook invoked post-edit with the post-`_prepare_event`
  (meta-merged) event; its receipt merges under `r["mddb"]`, hook
  exceptions degrade to `{"status":"failed"}` — mirror never fails the
  wiki write.
- `scripts/board/board-api.py`: new `_lesson_publish_mirror(ev, env)`
  derives the same `lesson-<md5(topic)[:12]>` slug `do_lesson` uses and
  writes via the door's own `lesson_mddb_doc`/`_lesson_mddb_write`
  (shape can't drift). Wired only on the `_pub_sinks` wiki-education
  instance — the door's `_wiki_lesson_sink` stays hook-free so
  `do_lesson` doesn't double-mirror.
- `tests/board/test_publication.py`: +2 tests (hook gets merged meta;
  hook failure is a receipt).
- Trail doc: `docs/ssot/jobs/education/2026-12-06-lessons-mddb-mirror-backfill.yml`.

## Verification

- MDDB `chaba-lessons`: 266 docs; wiki↔mirror slug diff empty.
- `pytest tests/board/test_publication.py`: 93 passed.
- `pytest tests/board/test_board_api_mutations.py test_board_api_reads.py
  tests/test_lessons_due.py`: 89 passed.
- Full `tests/board` run: 1 unrelated pre-existing failure
  (`test_control_pane_projection` needs generated
  `stacks/web/public/apps/board2/index.html`, untracked/absent in
  dispatch worktrees).

## Notes for reviewer

- Fix lands via normal merge → served checkout sync; until deployed,
  `/publish` lesson events still skip the mirror — rerun the backfill
  script (idempotent) to reconcile.
- 3 mirror-only probe docs exist in `chaba-lessons` ("t", "wiki dual
  write", "wiki primary write", all 2026-12-06) — likely test junk,
  left in place; delete via MDDB `/v1/delete` if unwanted.
- Follow-up idea (not done): mirror-coverage check — the daily
  `chaba-lessons-audit` job checks lesson quality, not mirror coverage.

lessons:
- "/publish kind=lesson with explicit sinks=[wiki-education] bypasses do_lesson — wiki page lands but no WP CPT and no chaba-lessons MDDB mirror; the pitfall was already known, this card proved it in production."
- "WikiLessonSink._prepare_event returns a NEW ev with merged meta — hooks must read the prepared event, not the caller's original, or sparse re-files lose preserved provenance."
- "board-api dual-writes are receipt-degraded by design (mirror failure never 502s) — silent mirror gaps accumulate; coverage needs a periodic diff check, not just write-path correctness."
- "tests/board/test_control_pane_projection.py fails in dispatch worktrees (generated board2/index.html untracked) — pre-existing, unrelated to code changes."
