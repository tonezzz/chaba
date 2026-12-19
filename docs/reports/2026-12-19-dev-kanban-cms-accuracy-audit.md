# Audit: dev-kanban CMS page vs live board

Card: `audit-dev-kanban-cms-report-accuracy-vs-d94d7c` (read-only audit).
Audited: 2026-12-19 ~10:30 UTC. Page snapshot: MDDB `ada-cms-pages` key
`dev-kanban`, `meta.updated=2026-12-19T02:52:44Z` (~8h before audit).
Live board: board-api `/cards` on idc03, 934 cards.

## Verdict

The page is **structurally misleading, not wrong**. Every card it does
show carries its true column; the problem is *what it chooses to show*:
the attention queue is under-counted ~5x and the program epic card is
invisible. A reader of this page believes review is nearly empty.

## Live board composition (934 cards)

| column | total | program cards | cms-auto-* | plain |
|---|---|---|---|---|
| done | 726 | 132 | 46 | 548 |
| backlog | 136 | 11 | 0 | 125 |
| review | 66 | 52 | 3 | 11 |
| doing | 4 | 0 | 0 | 4 |
| lab | 2 | 0 | 0 | 2 |

## Discrepancies found

### D1 — "Needs attention (13)" hides 52 of 66 review cards (HIGH)

`kanban-cms.py` routes every card with a `program:` field into a
`## Program:` section *instead of* its column section. 52 of the 66
live `review` cards are program cards, so they appear only inside
program tables — no aggregate counts them as needing attention. The
section header says 13; the true attention surface is 66. Same effect
on backlog (125 shown vs 136 live) but review is the damaging one:
this page exists to surface what needs attention.

### D2 — Program epic card never rendered (MED)

`render()` excludes the `{program}-program` epic from `kids` (it only
contributes title/metric) and program cards are excluded from `rest`,
so the epic card itself gets no row anywhere. Live example:
`trading-lifecycle-program` (backlog) — confirmed absent from the page.

### D3 — Done column shows 15 of 726, unlabeled (LOW/by-design)

`done` items are truncated to top-15 by `updated`. Reasonable for page
size, but the header `## Done (15)` reads as "15 done cards exist".
Should say e.g. `Done (15 of 726)`.

### D4 — Header card count is a stale glob, not the board (LOW)

Page claims "925 cards"; live board has 934. The generator counts
`cards/*.yml` in whatever checkout runs it — snapshot lag (~9 cards
created after the 02:52 render, consistent with today's dispatches).
Not an error, but the number pretends to be live.

### D5 — Program-name leakage into section titles (COSMETIC)

Sections appear as `Program: edge-exhaust-program`,
`Program: trading-strategy-evaluation-program`, and a 100-char TRL
epic title used verbatim. `program:` values that are themselves
program-slug-shaped produce nested-looking titles; the epic lookup
(`id == program + "-program"`) misses when program names don't follow
the convention (e.g. `program: edge-exhaust-program` looks for
`edge-exhaust-program-program`).

### D6 — Done cms-auto-* cards vanish entirely (COSMETIC)

`cms-auto-*` cards are excluded from `rest` unconditionally and the
Automation-health section only lists non-done ones — so 46 closed
health cards are invisible. Harmless (they're resolved checks) but
worth noting for completeness.

## What is NOT a discrepancy

- No card appears under the wrong column — section membership is
  derived from `column:` at render time; program tables show the true
  column in their state cell.
- No live card is missing *except* by design: done-truncation (D3),
  epic invisibility (D2), done-auto invisibility (D6). All
  review/backlog/doing/lab non-program cards are present.
- 0 extra/dead links — every `#card=` target exists live.
- Freshness: page regenerated 02:52 UTC today; drift since is normal
  snapshot lag, not a stalled producer. The `fresh_for=3600` meta is
  advisory only — nothing enforces re-render on board change beyond
  the hash gate (republish only when content changes, which it does
  whenever any card field changes — effectively live).

## Recommended fixes (for a follow-up card)

1. Add a `## Needs attention` rollup: count + top-N of ALL review
   cards regardless of program membership (or move program cards'
   review rows into the attention section and keep program sections
   for backlog/done context only).
2. Render epic cards as rows (they're real backlog items).
3. Label truncation: `Done (15 of N)`, `Backlog (122 of 136)`.
4. Normalize `program:` values — reject program-slugs-as-programs or
   map them to their parent epic at render time.
