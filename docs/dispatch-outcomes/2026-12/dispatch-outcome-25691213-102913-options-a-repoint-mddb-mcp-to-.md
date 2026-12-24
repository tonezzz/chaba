# dispatch 25691213-102913 — mddb MCP :9000 plane-trap audit (card mddb-mcp-9000-fronts-primary-11023-chaba-569c59)

## What changed

- `docs/ssot/jobs/infrastructure/2026-12-13-mddb-mcp-plane-trap-audit.yml` — full verified audit + options analysis (commit `b257a6570f8`).
- `docs/ssot/infrastructure/ssot.mcp.yml` — PLANE TRAP note added to the mddb MCP entry so future agents see the constraint at the config surface.

## What was found (verified live on idc03, 2026-12-13)

- **:9000/mcp is not a proxy** — it is mddbd's in-process MCP listener on the primary (:11023). Option (a) "repoint to :11027" is impossible as stated: mddb-cms runs `MDDB_MCP_ENABLED=false`, cannot share :9000 (network:host), and repointing would hide every ada-* bank from MCP consumers (devin lanes, openclaw).
- **The parked collections regrew.** cms-11023-parked-writers deleted 15 of them on 2026-10-23 (Tony: "delete now"), but `auto-kb.mjs` overrode sync-kb-to-mddb.py's :11027 default with :11023 — fixed today by commit `9ac2d3fe2c4`. kb-* were bulk-rewritten 2026-11-25/26, stragglers to 2026-12-07; chaba-lessons/chaba-glossary rewritten late Nov.
- **Re-delete is provably safe now:** key-set diff (:11023 vs :11027, limit 500) shows ZERO keys unique to :11023 across kb-operations/features/development/system, chaba-glossary/docs/architecture/archive, documents, infrastructure-ssot — every parked doc has a live :11027 twin. ~483 parked docs remain: chaba-lessons 2, chaba-glossary 2, kb-* 478, ssot 1, plus empty husks.
- **Symptom reproduced:** :11023 chaba-lessons search → 2 hits; :11027 → 309 hits.
- Option (b) per-collection routing has no server-side facade to live in — real variants need either mddb-fork work or enabling MCP on mddb-cms (:9001) plus client multiplexing (devin bridge only; openclaw connects direct).
- New middle path documented: mddb supports per-collection `readOnly` via `PUT /v1/collection-config` (AGT-005) — flag parked names read-only first so any surviving stray writer fails loud, then delete.

## Result / decision state

No prod mutation performed (destructive op needs approval). Board request `re-delete-parked-content-collections-on-752a69` raised on the card with options (a) delete now [recommended], (b) readOnly-then-delete, (c) pursue mddb-fork routing, (d) leave. Card comms posted with the audit summary. Interim guidance (use :11027 REST / board-api source:mddb for content-plane reads) is now recorded in ssot.mcp.yml.

## How to verify

- `docs/ssot/jobs/infrastructure/2026-12-13-mddb-mcp-plane-trap-audit.yml` — census tables, subset proof, timeline.
- Live: `POST :11023/v1/search {"collection":"chaba-lessons","query":"a","limit":500}` → 2 hits vs :11027 → 309.
- `python3 scripts/ssot-validate-refs.py` → OK (9996 files, no broken refs); pre-commit SSOT validation passed.

lessons:
- mddb :9000/mcp is in-process on the primary mddbd — "repoint the MCP" is never a URL change; plane routing must happen in mddb-fork or per-client.
- Parked-collection deletes don't hold if any writer still pins :11023 — verify writers by collection-write timestamps (updatedAt histogram) before and after re-delete.
- auto-kb.mjs was silently overriding MDDB defaults to :11023 until 2026-12-13 (9ac2d3fe2c4); skill-file env defaults are a real write path, not just docs.
- mddb collection-config supports readOnly (AGT-005) — the non-destructive way to freeze a dead-letterbox collection before deleting it.
- YAML single-quoted SSOT scalars break on apostrophes — "mddbd's" needed rewording; run yaml.safe_load before committing ssot edits.
