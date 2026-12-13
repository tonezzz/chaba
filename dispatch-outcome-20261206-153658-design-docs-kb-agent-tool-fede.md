# Dispatch outcome — nesttools-phase2-thin-adapter (OPS-1890)

## What changed

Phase 2 of agent tool federation is implemented: the ada-ocb bridge no
longer reimplements board/mddb/wiki logic — computed board views moved
server-side, and `ada_mcp.py` became a thin HTTP adapter.

- **`scripts/board/board_views.py` (new)** — canonical computed views:
  card resolution (exact id/ref/alias → title → scored token overlap),
  next-card ranking, pick strategies, attention, kanban sweep, context
  pack, plan/handoff, start/dispatch/preflight gates, staged
  lane-envelope building. Staged profile specs load from
  `evals/opencode-lane/profiles/*/profile.yml` (same files the runner
  validates against) instead of a mirrored dict. Read-only; board-api
  stays the only card-YAML reader.
- **`scripts/board/board-api.py`** — new read-only `GET /board/*`
  doors: resolve, next, pick, attention, sweep, context, plan, handoff,
  start-check, dispatch-check, preflight, envelope-draft.
- **`scripts/board/card-pick.py`** — exported `is_manual_action()`;
  queue strategy now labels manual picks human-only (bridge parity,
  CLI-visible).
- **`integrations/ada-voice/opencode/ada_mcp.py` (new drop-in)** — the
  thin adapter, 3786→2621 lines, all 30 tool names + arg shapes stable.
  Board tools proxy `/board/*`; writes still go through the existing
  confirmed-gated POST doors (`/card`, `/respond`, `/action`,
  `/wiki/extension`). Kept local by design: memory recall (mddb routes
  + local devin files), SSOT get/search (mddb routes + selectors),
  adobe stock (local indexes + picker service), diagnostics, and the
  Path.cwd()→Path.home() ephemeral-session-dir race fix + audit/meta.
- **`docs/ssot/infrastructure/ssot.tools.yml`** — counts corrected
  (26→30 tools; the registry had missed `ada_envelope_draft`/
  `ada_envelope_stage` — rows added); dupes block: memory.search,
  wiki.extensions, board.* RESOLVED; media.adobe_stock_qc PARTIAL
  (picker-backed; index report is bridge-local, no service door).
- **`docs/kb/agent-tool-federation.md`** — status → phase 2 implemented.
- **`integrations/ada-voice/README.md`** — Drop 24 entry with install
  order (board-api first, then ada-voice merge).
- **`docs/ssot/jobs/board/2026-12-06-nesttools-phase2-thin-adapter.yml`**
  — full trail incl. per-tool classification.

## Classification (card asked for it)

- **(a) proxyable → now thin:** ada_plan, ada_plan_with_context,
  ada_status, ada_next_card, ada_handoff_preview, ada_card_pick,
  ada_kanban_sweep, ada_card_context, ada_context_pack (card leg),
  ada_preflight, ada_start_check, ada_dispatch_check,
  ada_envelope_draft, ada_attention.
- **(b) legitimately local:** ada_memory_search, ada_ssot_get,
  ada_ssot_search, ada_spend_summary, ada_self_verify, ada_self_test,
  ada_debug_opencode, ada_bridge_info, ada_adobe_stock_reuse,
  ada_adobe_stock_qc(+_decide), ada_wiki_extensions,
  ada_wiki_extension (already thin + gated).
- **(c) dead-dupe:** none — dupes were implementation-level, resolved.

## Verified

- `board-api.py --selftest` → ok.
- Local instance (`BOARD_API_PORT=18787`): all 12 `/board/*` views
  answered against the worktree card store (resolve/pick/context/
  preflight/envelope-draft exercised on real cards).
- Bridge smoke (`mcp<2` venv, `ADA_BOARD_API=http://127.0.0.1:18787`):
  `mcp_list_tools` → all 30 surfaces; read tools ok; confirmed-gated
  write `ada_card_action(OPS-1623, hold, confirmed=true)` →
  `POST /action` verified:true (card file restored after).
- Grep-verifiable: no card-YAML parsing, no WP calls, no mddb writes in
  the new bridge — mddb usage is `search`/`vector-search`/`fts`/`get`;
  board writes only via the POST doors.
- `ssot.tools.yml` + jobs trail parse as valid YAML.

## How to verify / deploy

1. Deploy board-api (idc03 served checkout) — `/board/*` are additive.
2. Apply `integrations/ada-voice/opencode/ada_mcp.py` →
   `<ada-voice>/opencode/ada_mcp.py` on tony-dell, push; the
   `ada-ocb-bridge-sync` timer ff's `~/CascadeProjects/ada-bridge`.
3. Until both land, live surfaces keep working — old bridge doesn't
   call `/board/*`.

## Notes / caveats

- Card said "26 tools" — actual count is 30; registry undercounted the
  two envelope tools. Corrected everywhere.
- `media.adobe_stock_qc` marked PARTIAL not RESOLVED: the QC picker
  path is already service-backed; only the local stock-index report
  remains bridge-local (no door exists for the JSON indexes).
- `/board/resolve` on the worktree matched a wrong card for the dispatch
  card id because this worktree predates the card file — expected; the
  live board-api has it.

lessons:
- card-pick.py and card-context.py have hyphens — import via
  importlib.import_module, plain `import card_pick` fails.
- FastMCP moved to MCPServer in mcp 2.x — pin `mcp<2` for local bridge
  import/smoke tests.
- parse_qs already percent-decodes query values — don't unquote()
  again or JSON args with literal % get mangled.
- YAML plain scalars break on ": " inside text — card refs followed by
  a colon need rewording in ssot.tools.yml notes/dupes.
- Local board-api smoke writes DO touch worktree card YAML — restore
  mutated card files with git checkout afterwards.
