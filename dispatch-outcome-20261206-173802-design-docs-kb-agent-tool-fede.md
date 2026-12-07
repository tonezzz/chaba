# Dispatch outcome — nesttools-phase2-thin-adapter (attempt 3, 2026-12-06)

## What happened

The phase-2 thin-adapter work was **already complete and verified** on
origin branch `dispatch/20261206-164737-design-docs-kb-agent-tool-fede`
(tip `1875239f799`), produced by attempt 2 (dispatch 20261206-164737).
It never reached master because:

1. Attempt 1's branch conflicted on `ssot.tools.yml` + `board-api.py`
   (resolved manually at `4d88236c50c`, then re-merged by attempt 2).
2. Attempt 2's merge was held by the test gate:
   `test_pin_hashes_match_sources` — a runner-tooling pin drift unrelated
   to this work. Master fixed it in `ad176fbffe5` ("runner-tooling: bump
   dispatch_repos pin — baseline test-gate failure").
3. Merge-sweep's verified gate then judged the NEW empty dispatch branch
   (`branch head == base tip — nothing committed`) and flagged
   attempt-limit/human — but the completed branch was still on origin.

## What this attempt did

- Fetched and merged `1875239f799` onto current `origin/master`
  (`328926bdf35`) — clean merge, no conflicts. Merge commit `46ce9655e92`.
- Verified all seven phase-2 deliverable files are **byte-identical** to
  the attempt-2 verified state:
  - `scripts/board/board_views.py` (new, 1099 lines — canonical board
    views: resolve/next/pick/attention/sweep/context/plan/handoff/
    preflight/start-check/dispatch-check/envelope-draft)
  - `scripts/board/board-api.py` (+160 — GET `/board/*` read doors)
  - `integrations/ada-voice/opencode/ada_mcp.py` (new drop-in, 2627
    lines, 30 `@mcp.tool` surfaces — thin HTTP client; no card-YAML
    parsing, no WP calls, mddb reads only via search/vector/fts/get
    routes)
  - `scripts/board/card-pick.py` (`is_manual_action` export),
    `card-context.py` (dict-option render fix), `ssot.tools.yml`
    (26->30 count, dupe resolutions), `agent-tool-federation.md`,
    job trail yml.
- Re-verified on the merged tree (master had moved ~20 commits since
  attempt-2's verification — all card-YAML/jobs churn, none touching
  these files):
  - `python3 -m unittest tests.board.test_runner_tooling_contract` —
    15/15 ok (incl. the previously-failing pin test)
  - `python3 -m unittest discover -s tests/board -p "test_board_api*.py"`
    — 109/109 ok
  - `python3 scripts/board/board-api.py --selftest` — ok
  - Live smoke: local board-api on :18787 + bridge via mcp<2 venv —
    `mcp_list_tools` returned all 30 surfaces; `ada_status`,
    `ada_next_card`, `ada_kanban_sweep`, `ada_attention` ok;
    `ada_dispatch_check` correctly reported the card's missing
    dispatch-envelope fields (gate working, not a bridge fault);
    confirmed-gated write `ada_card_action(hold, confirmed=true)` ->
    `POST /action` `verified:true` (stray auto-commit `2d121939` reset
    afterwards — branch carries only the merge commit).
- Appended `followup_attempt3` to
  `docs/ssot/jobs/board/2026-12-06-nesttools-phase2-thin-adapter.yml`.

## Result

Phase-2 deliverable is landed on the dispatch branch ready for
merge-sweep. Remaining real-world steps (documented in the job trail,
out of scope for a dispatch worktree): board-api `/board/*` doors must
deploy to the idc03 served checkout, then
`integrations/ada-voice/opencode/ada_mcp.py` is taken into the
ada-voice repo (`opencode/ada_mcp.py`, tony-dell edit point) and the
`ada-ocb-bridge-sync` timer fast-forwards `~/CascadeProjects/ada-bridge`.
Until then the live bridge keeps working — `/board/*` are additive read
doors.

## How to verify

- `git log --oneline -3` — merge commit `46ce9655e92` on top of
  `328926bdf35`.
- `python3 -m unittest tests.board.test_runner_tooling_contract`
- `python3 scripts/board/board-api.py --selftest`
- `BOARD_API_PORT=<port> python3 scripts/board/board-api.py` then
  `curl localhost:<port>/board/next`
- Bridge smoke: `ADA_BOARD_API=http://127.0.0.1:<port>` +
  `integrations/ada-voice/opencode/ada_mcp.py` under `mcp<2` —
  `mcp_list_tools` = 30 surfaces.

lessons:
- [nesttools-phase2-thin-adapter] When a dispatch card shows
  "attempt limit reached / nothing committed", check `git ls-remote
  origin` for prior `dispatch/<slug>-*` branches BEFORE redoing work —
  the completed branch often survives even when the sweep judged the
  newest empty branch. `git fetch origin <branch>` then merge.
- [nesttools-phase2-thin-adapter] The "branch head == base tip" verified
  gate failure can mean the sweep inspected the wrong (new, empty)
  dispatch branch while the real deliverable sat on an older pushed
  branch — read card comms for pushed branch names + SHAs.
- [nesttools-phase2-thin-adapter] A confirmed-gated bridge write through
  a LOCAL board-api auto-commits to the serving worktree — after smoke
  tests run `git log` and `git reset --hard <pre-smoke HEAD>` (the
  worktree is disposable; never do this on a shared checkout).
- [nesttools-phase2-thin-adapter] `ada_dispatch_check` returning
  `ok:false` with `missing_fields` is the gate REPORTING card state,
  not a bridge error — distinguish tool-verdict-false from call-failure
  when reading smoke output.
