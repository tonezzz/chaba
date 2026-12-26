# Dispatch outcome — board2-panel-ui

## What changed

`scripts/render-board2.py` `PAGE` template (the source of the
gitignored/generated `stacks/web/public/apps/board2/index.html`) reworked
from stacked full-width bands + centered modal into a panel UI:

- **Right rail** (`#main` > `#board` | `#rail-split` | `#rail`) holding
  three collapsible `.dock` panels that reuse the column chrome
  (`.col-head`/`.col-count`/`.col-tog`/`.collapsed`):
  `panel-detail` (card detail, was `#overlay` modal → `renderPanel()`),
  `needs-you`, `control` (cycle pane, keeps `id="control"` for the
  KNB-0229 test).
- **Resizable split**: drag `#rail-split` → `--rail-w` CSS var, persisted
  `b2-rail-w` (clamp 260–720, dblclick resets to 380).
- **Collapse persistence**: `b2-panel-collapsed` JSON {detail,ny,cp};
  legacy `b2-ny-collapsed` migrates once. Defaults: detail shut, ny open,
  cp shut.
- **Ticker → bottom drawer**: `.tk-head` tab always visible, `.tk-view`
  scrolls when open; `b2-ticker` persists; moved from `position:fixed` to
  in-flow so it can't overlap the board.
- **Keyboard nav**: j/k walk visible cards (`kb-focus` ring), Enter opens
  panel, Esc peels card → rail overlay → kb focus.
- **Mobile ≤860px**: rail becomes a full-screen overlay drawer
  (`translateX(100%)` → `.rail-open`), `#rail-split` hidden, `☰ panels`
  nav button appears, `#rail-backdrop`/Esc dismiss — same role the old
  modal played.
- **Deep links**: `#card=<id>` kept; bare `#<id>` now also adopted when
  it names a live card (archive.html links that way — previously dead).
  Hash re-adopted only on change so manual collapse survives the poll.
- **Delegated listeners extended**: `.dock-x`, `.dock-head`, `.tk-head`,
  `.act`, `#cm-btn` clicks + `.mv` `change` ride the existing document
  listener; per-element `onclick` wiring from `renderModal` removed
  (`data-id` added to `.act`/`.mv`). board-api endpoints unchanged.
- Preservation widened: detail panel now saves `.rq-in`/`.ask-in`/`#cm`
  values + scrollTop + focus across 10s poll re-renders.

Trail doc: `docs/ssot/jobs/kanban/2026-12-19-board2-panel-ui.yml`.

## Verification

- `python3 scripts/render-board2.py` — regen OK (968 cards, page_version
  bumps so clients auto-reload once).
- `node --check` on extracted inline script — parses.
- `pytest tests/board/test_control_pane_projection.py
  test_render_board_outputs.py test_board_render_guard_lock.py
  test_board_invariants.py` — 26 passed.
- Headless-Chrome DOM harness (temporary iframe checkers, deleted after):
  - @1600px: rail 380px right-docked, board 1213px, no overlap; detail
    collapsed 32px → card click opens 369px + `#card=` hash + kb-focus;
    j/j/Enter opens second card; Esc collapses to strip; dock-head
    toggles persist; ticker 54→24px `tk-shut`; rail drag 380→457px
    persists `b2-rail-w`; delegated `.act`/`.mv`/`#cm-btn` fired
    `/action` + `/comment` against stubbed fetch.
  - @800px: rail `position:fixed` off-screen, ☰ visible, split hidden;
    card tap → `rail-open` + backdrop; Esc/backdrop dismiss.
- NOT verified here (unchanged code paths, flagged for mn-ha-dev pass
  before promotion per AGENTS.md): drag-move cards, live `/respond`
  answers, cycle-pane live fetches, real pointer-drag feel.

## How to verify after merge/promotion

1. Merge lands → idc03 render job regenerates `board2/index.html`
   (page_version bump auto-reloads open tabs once).
2. On mn-ha-dev: open `/apps/board2/` — expect right rail with three
   panel headers; click a card → detail panel opens beside the board;
   drag the divider; collapse panels via heads; j/k + Enter + Esc;
   shrink window <860px → ☰ panels overlay; toggle ticker tab.
3. Exercise drag-move, a needs-you answer, and cycle-pane expansion once
   live (they ride unchanged endpoints/handlers).

## Commit

`b94f90900cf` — `board2: panel-UI layout — side-panel card detail +
docked inspectors` (scripts/render-board2.py + jobs yml). Not pushed
(dispatch worktree; merge-sweep picks it up).

lessons:
- `stacks/web/public/apps/board2/index.html` is gitignored — the real
  source is the `PAGE` raw-string template inside `scripts/render-board2.py`;
  edit there and re-run the script. Verify "live state" by diffing a local
  render against the served page before assuming drift.
- Headless Chrome `--virtual-time-budget` does not advance CSS
  transitions — inject `transition:none!important` into the iframe doc
  before asserting transform/transition states.
- `setPointerCapture` throws on synthetic/inactive pointerIds — guard it
  when writing pointer-drag handlers that tests may dispatch.
- YAML jobs files: a `#` after whitespace inside a plain scalar starts a
  comment — CSS selectors like `#rail`/`#card=` need folded (`>-`)
  scalars or quoting.
