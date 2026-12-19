# Dispatch outcome — board2-density-pass

Card: `board2-density-pass` (source: Tony chat 2026-12-19 — "can we reduce
padding&margin to use all space efficiently?" after approving KNB-1738
panel UI).

## What changed

Single file: `scripts/render-board2.py` (the PAGE template — the served
`stacks/web/public/apps/board2/index.html` is generated/gitignored and
was regenerated locally only for verification, not committed).

Commit `66a61fe42f9` on `dispatch/20261219-225739-source-tony-chat-2026-12-19-ca`,
13 insertions / 13 deletions, CSS/HTML template only — zero JS changes.

| Area | Before | After |
|---|---|---|
| `.col` max-width | `420px` (5 cols capped ~2100px → right-side void beside rail on >~2550px viewports) | removed — `flex:1 1 0` fills `#board` at any viewport/column count |
| `html` font-size | `18px` | `16px` — ~11% reclaim on every rem-based Tailwind utility (nav, detail pane, needs-you, control pane, toast) |
| `#board` | `gap:10px; padding:10px 12px 12px` | `gap:8px; padding:6px 8px 8px` |
| `.col-head` | `padding:7px 10px 5px` | `6px 8px 4px` (shared with `.dock-head`, so rail panels tighten too) |
| `.col-list` | `padding:2px 8px 8px` | `2px 6px 6px` |
| `.card` (normal density) | `padding:5px 7px; margin-bottom:5px` | `4px 6px; margin-bottom:4px` |
| `.card .meta` | `margin-top:3px` | `2px` |
| `#rail` | `gap:8px; padding:8px 8px 8px 0` | `gap:6px; padding:6px 6px 6px 0` |
| `.dock-body` | `padding:4px 8px 8px` | `4px 6px 6px` |
| `#colmenu` | `padding:6px 10px` | `4px 8px` |
| `#ticker` open | `height:54px` | `48px` (shut stays 24px; `.tk-head` still 24px so the view keeps ~24px) |
| `nav` | `px-4 py-2.5` | `px-3 py-2` |

## Deliberately untouched

- Density modes `#board.d-compact|d-normal|d-full` + zoom +/- — compact
  stays tighter than normal (`3px 6px/3px` vs now `4px 6px/4px`).
- `.col.collapsed` 44px strip, `min-width:230px` + `overflow-x:auto`,
  `@media (max-width:860px)` mobile fallback (`min-width:78vw` — CSS min
  beats max, so mobile was never affected by the old cap either).
- Rail `--rail-w` drag (RAIL_MIN/MAX/DEF 260/720/380), all delegated
  listeners, drag/drop, needs-you answers, j/k, ticker toggle.
- `.cp-*` control-pane internals and `.badge`/`.col-head` font sizes
  (already px-fixed at 10–13px; shrinking them further hurts readability).

## Notes / judgment calls

- **Column cap removed entirely**, not just raised: any px/vw-proportional
  cap re-introduces a void for some column count (hiddenCols via the ▦
  menu) or viewport. `flex:1 1 0` with no max-width is the only variant
  that guarantees "fill without void" universally. Trade-off: on >~4K
  viewports columns can exceed ~700px wide — acceptable for a kanban,
  and one-line revert if Tony prefers a cap.
- **html 18→16px** is the blunt-but-effective lever the audit flagged:
  it shrinks rem spacing AND rem text ~11% everywhere Tailwind is used
  (detail pane, needs-you band, control pane). px-fixed custom CSS
  (badges, col-head, card title) is unaffected, so hierarchy is preserved.
- Horizontal effect is invisible on ≤2560px screens (columns were already
  under the 420px cap there); the win there is vertical chrome. The void
  fix only shows on wider viewports — that is the point.

## Verification

- `python3 scripts/render-board2.py` → wrote index.html + cards.json
  (1062 cards, v2dc39c0cea1b, 7 attachments mirrored) — template renders
  clean, generated page contains the new CSS.
- `pytest tests/board/test_control_pane_projection.py
  tests/board/test_render_board_outputs.py` → **18/18 pass** (the
  generated-file-dependent tests now have index.html/cards.json present).
- Layout math check: board col share = (vw − railW − 71px)/nCols; with no
  max-width columns always equal-share the full width. Mobile ≤860px
  unchanged (`min-width:78vw` + horizontal scroll).
- Live verification on mn-ha-dev / idc03 render pickup is post-merge —
  dispatch mode does not deploy; the `render-board2 --if-changed` path is
  already proven by KNB-1738. `page_version` hash changes with the PAGE
  template, so open board tabs self-reload on next poll after the render
  lands.

spec_coverage:
  - item: "Edit scripts/render-board2.py (SSOT), not generated index.html"
    status: done
    note: "only scripts/render-board2.py committed; index.html regenerated locally for verification only (gitignored)"
  - item: "Columns fill viewport width without right-side void"
    status: done
    note: ".col max-width:420px removed; flex:1 1 0 fills #board for any viewport/visible-column count"
  - item: "html font-size 18px → 16px (or scoped equivalent)"
    status: done
    note: "root font-size now 16px; rem-based Tailwind chrome shrinks ~11%, px-fixed CSS unaffected"
  - item: "#board padding/gap reduced (~6/8, gap 8)"
    status: done
    note: "gap 10→8, padding 10px 12px 12px → 6px 8px 8px"
  - item: ".col-head/.col-list shave 1-2px per side"
    status: done
    note: "col-head 7/10/5→6/8/4, col-list 2/8/8→2/6/6"
  - item: ".card margin-bottom 5→4 normal density"
    status: done
    note: "also padding 5/7→4/6 and meta margin-top 3→2; compact density untouched"
  - item: "Optional: slimmer #ticker open height + nav py"
    status: done
    note: "ticker 54→48px open; nav px-4 py-2.5 → px-3 py-2"
  - item: "Keep density modes, panel rail, drag/drop, needs-you answers working"
    status: done
    note: "no JS/behavior changes; CSS-only diff; rail --rail-w, dnd, delegated listeners, mobile @media all preserved; 18/18 board tests pass"
  - item: "Verify rendered output on mn-ha-dev before promoting; confirm idc03 render picks it up"
    status: partial
    note: "render verified locally (valid HTML, 1062 cards); live mn-ha-dev/idc03 verification is post-merge — dispatch does not deploy; --if-changed path proven by KNB-1738"

lessons:
  - ".col max-width caps columns at ~2100px total — on >2550px viewports the void sits inside #board just left of the rail-split, easy to misread as a rail bug."
  - "html font-size in render-board2.py is the single biggest density lever: every rem-based Tailwind utility (nav, detail pane, needs-you) scales off it; px-fixed custom CSS does not."
  - "CSS min-width beats max-width — the mobile .col min-width:78vw always won over the old 420px cap, so desktop-only fixes can ignore the mobile path safely."
  - "Removing a max-width cap is the only CSS-only way to guarantee flex columns fill for arbitrary visible-column counts (hiddenCols via ▦ menu); any px/vw cap re-voids somewhere."
