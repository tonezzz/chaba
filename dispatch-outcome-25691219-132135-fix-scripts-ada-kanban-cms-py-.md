# Dispatch outcome — kanban-cms-attention-rollup-render-fixes

## What changed

`scripts/ada/kanban-cms.py` `render()` rewritten per the card's spec
amendment (attention-first INVERSION, not just a rollup patch):

- **Column stays the canonical axis.** The `## Program:` router sections
  are gone. Every non-`cms-auto-*` card now renders inside its column
  section (Needs attention / Backlog / Done / Doing / Lab / …).
- **Program is a facet.** Each column section carries an italic
  per-program count line (e.g. `_chaba ci 51 · unprogrammed 14_`) and a
  `program` column on every row. Facet counts are computed over the
  full column membership pre-truncation, so Done's breakdown stays
  honest.
- **Attention surface is now truthful.** `--check` shows
  `## Needs attention (65 of 68)` — all review cards including
  program-routed ones (68 total = 65 rows + 3 cms-auto-* shown under
  Automation health). Live board-api agrees: review=68.
- **Epic cards render as rows.** `{program}-program` cards (e.g.
  `trading-lifecycle-program`) are ordinary rows in their column —
  verified present under Backlog.
- **Honest truncation labels.** Headers are `Title (shown of total)`
  where total counts ALL cards in the column (incl. program + cms-auto):
  `Done (15 of 740)`, `Backlog (133 of 133)`, `Needs attention (65 of 68)`.
- **Program-slug normalization.** `_canon_program()` strips a trailing
  `-program` so `program: edge-exhaust-program` facets together with
  `edge-exhaust`; `_prog_label()` displays the epic card's title when it
  exists, else the humanized slug — no more `Program: edge-exhaust-program`
  section titles or slug-shaped program names.
- **Freshness line.** Intro now reads `Live board rendered
  2026-12-19T06:23:18Z from this checkout's docs/ssot/kanban/cards/*.yml
  (947 card files — the live board-api count may be ahead by snapshot
  lag)`.
- **Queued/dispatching indicator.** Rows whose `action.status` is
  queued/dispatching/claimed/running get a `· queued`-style tag in the
  meta cell, so queued dispatches in backlog don't look idle.

Unchanged: page contract (kind=page domain=dev status=active),
hash-gated publish in `publish()`, `--check` mode, Automation health
section, cms-auto-* exclusion from column tables.

## Verification

- `python3 scripts/ada/kanban-cms.py --check` — section headers:
  `Needs attention (65 of 68)`, `Backlog (133 of 133)`,
  `Done (15 of 740)`, `Doing (4 of 4)`, `Lab (2 of 2)`; epic row
  `trading-lifecycle-program` present; `· queued` tags on queued cards.
- Live cross-check `GET /cards` on board-api: `{done:741, doing:4,
  backlog:132, review:68, lab:2}` — matches within checkout snapshot lag
  (947 files vs live drift of a few cards).
- `python3 -m py_compile` clean; `pytest tests/ada/test_cms_report_note.py`
  9 passed.

## Result / how it lands

Committed on `dispatch/25691219-132135-fix-scripts-ada-kanban-cms-py-`
(bf8a6f10023), not pushed — merge-sweep/PR flow lands it. Once merged and
synced to the job checkout, `kanban-sync.timer` (15 min, hash+FRESH_FOR
gated) republishes automatically since the rendered body changed.

## Lessons

- `program:` values are not always canonical slugs — `edge-exhaust-program`
  and `edge-exhaust` name the same program; normalize by stripping a
  trailing `-program` before faceting/grouping.
- Facet/count lines must be computed pre-truncation or Done's program
  breakdown silently describes only the 15 visible rows.
- `cms-auto-*` cards carry real `column:` values (46 done, 3 review) —
  excluding them from column tables but counting them in `of-N` totals
  keeps both the health section and the attention count honest.
