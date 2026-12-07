# Dispatch outcome — nesttools-phase2-thin-adapter (OPS-1890), attempt 2

## What this attempt did

Attempt 1 (dispatch 20261206-153658) completed the full phase-2
implementation but merge-sweep could not land
`dispatch/20261206-153658-design-docs-kb-agent-tool-fede` — conflicts on
`ssot.tools.yml` + `board-api.py`, then a 240s test-gate timeout. Tony
answered both merge-conflict requests "resolve — let devin resolve the
conflict and land it"; the conflict was resolved at `4d88236c50c` but the
branch still sat unmerged when this attempt started.

This attempt:

1. **Merged the completed branch onto current master**
   (`ae70a510956`, clean — master's intervening commits touched only
   kanban card YAMLs and ansible files, zero overlap with the phase-2
   paths). All seven phase-2 files verified byte-identical to the
   attempt-1 verified state.
2. **Re-verified the done-when criteria on the merged tree:**
   - `board-api.py --selftest` → ok.
   - Local instance (`BOARD_API_PORT=18xxx`): all `/board/*` doors
     answered — resolve/next/attention/sweep/pick/context/preflight/
     envelope-draft exercised against the worktree card store.
   - Bridge smoke (`mcp<2` venv, `ADA_BOARD_API=http://127.0.0.1:18xxx`):
     `mcp_list_tools` → **all 30 surfaces** (card said 26; the two
     envelope tools were unregistered — registry corrected in attempt 1).
     Read tools ok: `ada_status`, `ada_next_card`, `ada_attention`,
     `ada_card_context`, `ada_kanban_sweep`, `ada_card_pick`.
     Confirmed-gated write `ada_card_action(OPS-1623, hold,
     confirmed=true)` → `POST /action` verified:true.
     `ada_preflight`/`ada_start_check` correctly return structured
     `selection_confirmation_required`/`handoff_confirmation_required`
     gate payloads (two-call gates intact); `ada_dispatch_check`/
     `ada_envelope_draft` return correct missing_fields analysis.
   - Grep-verifiable: `integrations/ada-voice/opencode/ada_mcp.py` has
     **no card-YAML parsing, no WP calls**; mddb usage is only
     `search`/`vector-search`/`fts`/`get` (read routes); board writes
     only via `POST /card /respond /action /wiki/extension`.
3. **Fixed one latent bug the smoke surfaced** (`88bb9c6941f`):
   `scripts/board/card-context.py` crashed with
   `TypeError: sequence item 0: expected str instance, dict found` on
   any card carrying an open request with options — board-api
   `/request` stores options as `{id, action, label}` dicts. This made
   `/board/context` (and `ada_card_context`) fail on
   `nesttools-phase2-thin-adapter` itself. Now renders option labels;
   string options still pass through. Pre-existing bug, but phase 2's
   smoke requirement hits it — fixed in scope.
4. **Appended the attempt-2 trail** to
   `docs/ssot/jobs/board/2026-12-06-nesttools-phase2-thin-adapter.yml`
   (`d8b97122cf5`).

## Deliverables on this branch

- Merge `ae70a510956` bringing in attempt-1's work:
  - `scripts/board/board_views.py` (new, 1099 lines) — canonical
    computed board views behind read-only `GET /board/*` doors.
  - `scripts/board/board-api.py` (+160) — 12 new `/board/*` routes.
  - `scripts/board/card-pick.py` — `is_manual_action()` export +
    human-only queue labels.
  - `integrations/ada-voice/opencode/ada_mcp.py` (new drop-in,
    2627 lines) — thin adapter, 30 stable surfaces, 3786→2621 net.
  - `docs/ssot/infrastructure/ssot.tools.yml` — counts corrected,
    dupes marked RESOLVED/PARTIAL.
  - `docs/kb/agent-tool-federation.md`, `integrations/ada-voice/README.md`.
- `88bb9c6941f` — card-context.py dict-options crash fix.
- `d8b97122cf5` — jobs trail follow-up note.

## Cleanup note

The confirmed-write smoke's `POST /action` made board-api **auto-commit**
to this worktree (`86a6ffcfe72 board-api action 18-3-10ed4b` — a stray
"put on hold" comm on OPS-1623). I reset that commit and restored the
card file + `.render-state-board2`; branch contains only real work.

## How to verify / what remains

- Branch `dispatch/20261206-164737-design-docs-kb-agent-tool-fede` is
  merge-ready (based on master `22af0a04902` + merge of the resolved
  attempt-1 branch). Dispatcher push → merge-sweep should land cleanly;
  the earlier test-gate 240s timeout may recur — that is a suite-speed
  issue, not a diff issue.
- **Deploy is still pending** (out of scope for dispatch):
  1. board-api on idc03 served checkout must ship `/board/*` first.
  2. `integrations/ada-voice/opencode/ada_mcp.py` → ada-voice repo
     `opencode/ada_mcp.py` on tony-dell → push → `ada-ocb-bridge-sync`
     fast-forwards `~/CascadeProjects/ada-bridge`.
  Until both land, the live bridge keeps working — `/board/*` are
  additive read doors and the old bridge never calls them.

lessons:
- A local board-api smoke's confirmed write AUTO-COMMITS to whatever
  checkout it serves — after smoke tests check `git log` and reset the
  stray `board-api action <card>` commit plus restore card YAMLs.
- card-context.py `', '.join(options)` assumed string options; board-api
  /request stores `{id,action,label}` dicts — any card with an open
  request crashed /board/context. Fixed to render labels.
- When a prior dispatch branch is complete-but-unmerged, the fastest
  land path is merge it into the fresh attempt branch — verify the
  phase-2 files are byte-identical to the verified state, re-run smoke,
  commit.
- `mcp_list_tools` needs the `mcp<2` SDK (`mcp.server.fastmcp`); the
  system python's unrelated `mcp` package lacks `mcp.server` — use a
  venv.
- board-api derives REPO from `__file__`, not env — running it from a
  worktree makes writes land in that worktree (good for smoke, but it
  commits).
