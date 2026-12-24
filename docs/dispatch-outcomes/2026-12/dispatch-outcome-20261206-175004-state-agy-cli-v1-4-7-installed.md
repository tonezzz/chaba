# Dispatch outcome — nesttools-antigravity-decide (attempt 2, mn01)

## What happened

Tony's board answer was `wire-readonly` (Option A). While wiring, attempt 2
discovered merge-sweep had false-negatived attempt 1: the idc03 devin session
(devin-task-20261206-174537, started 17:45) was declared dead at 17:46 but is
still running (~13min elapsed at last check) and doing the primary work —
it wrote `~/.local/share/agy-readonly/server.py` on mn01 (custom read-only
stdio MCP: ssot grep/read, board GET-only, mddb search/vector) and registered
`board` + `ssot` surfaces via `agy mcp add`.

Attempt 2's complementary additions to the same agy config (all enabled,
verified in `agy mcp list` and in `~/.gemini/antigravity-cli/mcp/*/` tool
schema caches):

- `docs-chaba` — `npx -y @devista/docs-mcp --docs ~/CascadeProjects/chaba/docs`
  (pure FTS read over chaba docs; ssot-search equivalent)
- `context7` — `https://mcp.context7.com/mcp` (public docs, zero auth)

Deliberately did NOT wire `mcp.mddb` (`http://100.102.134.91:9000/mcp` +
X-API-Key): that endpoint exposes `add_document`/`delete_document` — write
doors the card excludes until SEC-1926. Attempt 1's mddb surface is
search-only by construction.

## Result / blocker

- MCP surface: DONE — 4 read-only servers configured for agy on mn01
  (board, ssot, docs-chaba, context7); agy already cached their tool schemas.
- Bench fixture: BLOCKED on agy auth — `agy` on mn01 is not logged in
  ("You are not logged into Antigravity"); the 2026-10-26 eval OAuth was
  never persisted. Attempt 1 is testing `agy acp` `gemini-api-key` auth with
  a free-tier key staged at `~/.config/secrets/agy.env`; if that fails the
  fallback is Tony-assisted OAuth paste (needs a card request).

## Deliverables

- Commit `b47ca92fb53` in this worktree:
  `docs/ssot/jobs/devnest/2026-12-06-antigravity-agy-readonly-mcp.yml`
  (full state, race postmortem, next steps).
- Host state (not in git): `agy mcp list` on mn01 shows the 4-server surface;
  `~/.local/share/agy-readonly/server.py` (attempt 1) + agy mcp config.

## How to verify

- `ssh mn01 'agy mcp list'` → board, ssot, docs-chaba, context7 enabled.
- `ls ~/.gemini/antigravity-cli/mcp/` → per-server tool schema caches.
- Card comms has the running status trail.

lessons:
- "run ended with no exit record" from merge-sweep is not proof a dispatch
  died — attempt 1 kept running ~13min after being declared dead; always
  check the host (ps on the task's devin pid) before queueing a retry,
  or two agents will race the same card.
- agy stores MCP config + per-server tool caches under
  ~/.gemini/antigravity-cli/ (not ~/.config/agy); `agy mcp add` flags must
  precede <name> (`agy mcp add -H "X-API-Key: ..." name url`).
- mcp.mddb http endpoint carries write tools (add/delete_document) — for
  pre-SEC-1926 read-only lanes use a search-only wrapper, not the raw door.
- @devista/docs-mcp is a generic FTS MCP; pointing --docs at any checkout's
  docs/ gives a zero-auth read surface (used for chaba docs on mn01).
