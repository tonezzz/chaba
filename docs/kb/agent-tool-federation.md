# Agent tool federation — canonical registry → per-surface generators

**Name:** **NestTools** — the canonical agent tool layer (named by Tony
2026-12-06). Covers the tool surfaces of ada-voice/ada-dev (+guest),
ada-ocb, devin, antigravity (eval-stage), and the devnest executors that
reuse those surfaces.

**Status:** phase 2 implemented (card `nesttools-phase2-thin-adapter`,
OPS-1890, 2026-12-06 — pending ada-voice merge + board-api deploy).
Phase 1 landed earlier: `docs/ssot/infrastructure/ssot.tools.yml`
(card `agent-tool-registry-federation-ee0089`, 2026-11-18). Phase 2
shape: board views moved server-side into `scripts/board/board_views.py`
behind board-api `GET /board/*` doors; `ada_mcp.py` (30 tools, not 26 —
the registry undercounted `ada_envelope_draft`/`ada_envelope_stage`)
is now a thin adapter staged at
`integrations/ada-voice/opencode/ada_mcp.py`. Remaining follow-ons:
`nesttools-registry-refresh` (OPS-1889, fleet re-inventory + lane vocab),
`nesttools-phase3-generators` (OPS-1891, gen-tool-surfaces.py).

## Problem

Three parallel tool registries exist today, each hand-maintained:

1. **ada-voice** — `backend/tools.d/manifest.yml` (31 modules, policy +
   `secondary_allowed` + timeout) plus ~40 native function declarations
   inlined in `backend/realtime_provider.py` (builtins + `CAMERA_DECLARATION`
   + guest-scoped `CHABA_DECLARATIONS`), executed in-process by
   `tool_runner` mixins.
2. **ada-ocb** — `opencode/ada_mcp.py`, a FastMCP stdio bridge
   (`ada-control`) exporting 26 tools to OpenCode via `opencode.json`. It
   *reimplements* board/mddb/wiki logic (card ranking, plan/preflight
   gates, SSOT fetches) instead of proxying the services that own them.
3. **devin** — `~/.config/devin/mcp_config.json` (21 servers, one disabled)
   plus `~/.config/devin/mcp-scripts/` wrappers (`ssot.mcp-wrappers.yml`).

Each surface invents its own names (`kanban` vs `ada_status` vs board-api
`POST /action`), its own policy gates (voice `confirmed=true`, selection
tokens, manifest tiers), and its own view of what exists. A new agent
lane has no catalog to inherit — it rediscovers the toolset by reading
someone else's code, and every rename or policy change drifts.

## Model

`ssot.tools.yml` is the **catalog of record**, not a runtime config.
One row per canonical capability:

- `name` — domain-namespaced (`domain.verb`: `board.kanban`,
  `memory.search`, `ha.control_entity`, `mcp.github`). Canonical names
  are stable even when a surface's exposed name changes.
- `kind` — `tool` (one callable) or `provider` (an MCP server exposing
  N tools discovered via `mcp_list_tools`).
- `sig`/`req` — condensed JSON-schema-ish signature. Full schemas stay
  at the decl sources until generators exist; the registry is the
  discovery layer, not a schema mirror.
- `policy` — `read | confirmed | owner_only | mixed` (tools.d
  vocabulary; `mixed` also covers tool rows with a conditional gate —
  per-action or per-entity scope, e.g. `ha.control_entity`
  danger-scoped confirm, relabeled 2026-12-06), plus `secondary`
  mirroring `secondary_allowed`.
- `backend` — the service the call reaches (board-api, mddb, ha,
  wp-boards, vcast, …). Backends are named, not URL-inlined; endpoints
  live in `ssot.mcp.yml` / `home.ports`.
- `transport` — `native-decl | stdio-mcp | http`.
- `agents`/`surfaces` — which lanes may call it and under what exposed
  name (`surfaces.ada-voice: kanban`, `surfaces.ada-ocb: ada_plan`).

Per-lane config remains generated/derived, never edited by hand against
the registry:

```
ssot.tools.yml (catalog of record)
      │
      ├── gen → ada-voice function declarations
      │         (realtime_provider builtins + tools.d manifest rows:
      │          policy → manifest policy, secondary → secondary_allowed,
      │          timeout → timeout_s)
      ├── gen → opencode.json "mcp" block
      │         (ada-ocb rows → ada-control bridge tool list; policy →
      │          per-tool confirm/token gates in the bridge)
      ├── gen → opencode-serve "mcp" block per host
      │         (opencode_serve: specs → ~/.config/opencode-serve/
      │          opencode.json on hosts running `opencode serve`)
      ├── gen → devin mcp_config.json + mcp-scripts wrappers
      │         (kind=provider rows → mcpServers entries; endpoints from
      │          ssot.mcp.yml profile, secrets stay in ~/.config/secrets)
      └── gen → future lanes (any MCP client reads the catalog)
```

## Policy enforcement stays at the service layer

The registry *declares* policy; it does not *enforce* it. Enforcement
already lives where it must:

- **board-api doors** (`docs/kb/board-api-write-door.md`) — cards,
  lessons, nest_jobs, reports, inbox. Agents never hold WP/mddb creds;
  `confirmed`, identity, and idempotency are checked server-side.
- **tool_runner gates** — `CONTROL_TOOLS`, `MEMORY_WRITE_TOOLS`,
  `CALENDAR_WRITE_TOOLS`, `CMS_WRITE_TOOLS`, `DEVIN_CONFIRMED_TOOLS`,
  capture/doc/drive confirmed sets, `SECONDARY_BLOCKED_TOOLS`, and the
  voice `confirmed=true` `_CONFIRM_RE` gate.
- **ada_mcp native-menu/two-call gates** — selection tokens and
  `confirmed` args on mutation tools.
- **manifest tiers** — `owner_only` + `secondary_allowed` for tools.d.

Generators (OPS-1891) must also carry the **lane identity contract** —
how each lane asserts who it is so doors can enforce policy uniformly:
`docs/kb/lane-identity-contract.md` (proposal; evidence:
`docs/reports/nesttools-write-door-audit-2026-12-06.md` §Identity
contract). Today doors see only transport identity + self-asserted
`from`; the contract defines the actor envelope (`lane`, `principal`,
`tier`, `auth: transport|asserted|signed`) generators emit per lane.

Generator output wires `policy`/`secondary` into each lane's own gate
mechanism; the service layer remains the last word. A generator bug can
mis-declare a tool to a model but cannot grant a write the door refuses.

## Migration order (phases)

1. **Phase 1 (this card, done):** land `ssot.tools.yml` covering all
   inventoried rows + this design note. No live surface changes.
2. **Phase 2 — thin-adapter rewrite of `ada_mcp.py`:** replace in-bridge
   board/mddb/wiki reimplementations with calls to board-api endpoints
   and mddb routes; the 26 ada-ocb surfaces keep their names but become
   proxies. Registry rows for `board.*`, `wiki.extensions`,
   `media.adobe_stock_qc` then describe one implementation, not two.
   Includes the MCP race fix on ephemeral session dirs.
3. **Phase 3 — generators (landed 2026-12-06, OPS-1891):**
   `scripts/gen-tool-surfaces.py` emits (a) ada-voice manifest rows +
   builtin decl stubs from registry rows, (b) `opencode.json` mcp block,
   (c) devin `mcpServers` entries + `ssot.mcp-wrappers.yml` sync.
   Generated blocks carry `# generated from ssot.tools.yml — do not
   edit` markers; hand-edits outside markers stay legal during
   transition. Artifacts live in `docs/ssot/generated/tool-surfaces/`
   (per-host `mcpServers.<host>.json` + `mcp-wrappers.expected.<host>.yml`
   for tony_omen/tony_dell, and per-host
   `ada-ocb/opencode-serve.mcp.<host>.json` for hosts whose
   `~/.config/opencode-serve/opencode.json` — the OPENCODE_CONFIG
   override `opencode serve` units load on top of the global
   `~/.config/opencode/opencode.json` — carries registry-declared MCP
   entries via provider rows' `opencode_serve:` specs; today only
   idc02/playlive). `--check` is the drift gate: it diffs
   generated output against live surfaces (ada-voice manifest/decls,
   opencode.json, ada_mcp.py bridge, each declared host's
   opencode-serve config mcp block over ssh —
   `--opencode-serve-config host=path` overrides for local drift
   tests — devin mcp_config.json,
   ssot.mcp-wrappers.yml bindings + ansible pool coverage) and fails on
   mismatches; secret-ish keys, header/env values and `<PRIVATE_*>`
   URL tails are normalized before comparison so secret rotation never
   reads as drift.
4. **Phase 4 — adopt (partial):** drift CI exists as the `--check`
   mode above; remaining work is having ada-voice actually load
   manifest rows from generated output (today the artifacts are
   review references, not consumed). T2 read-only MCP additions to
   `opencode.json` land here.
   - *2026-12-15 (card nesttools-phase-4-wire-gen-tool-surfaces):*
     `--check --repo-only` (new flag — artifact freshness +
     ssot.mcp-wrappers/ansible-pool bindings, no fleet checkouts) is
     wired into `.github/workflows/ssot.yml`, `scripts/ci-standard.sh`
     and the `.husky/pre-commit` staged gate (both devin-lane hosts).
     Live-surface drift stays with the scheduled
     `tool-surfaces-drift-check` job on idc03 (ssot.jobs.yml, weekly).
     **Devin lane adopted:** `generate-mcp-config.py` now overlays
     `mcpServers.<host>.json` from the generated artifact for
     registry-covered servers (default profile + devin target only;
     `--no-tool-surfaces` opts out). Verified: generated output ==
     ssot.mcp.yml-only derivation on tony_dell; tony_omen differs only
     by the `google-home` blocked-server `disabled: true` entry the
     artifact correctly preserves. Remaining lanes (ada-voice manifest
     consumption, ada-ocb opencode.json/ada_mcp.py) are follow-on
     cards.
   - *2026-12-19 (card nesttools-phase-4b-ada-voice-lane-consum,
     ADA-2593):* **ada-voice lane adopted** — `backend/tools_loader.py`
     now merges the generated `tools.d.manifest.yml` fragment over
     `manifest.yml` at load time (generated keys win per-row,
     manifest-only keys like `enabled: false`/`daily_cap_usd` survive,
     hand-declared names absent from the registry stay legal).
     Generated-only rows whose module hasn't shipped — the
     declared_not_live staged drops `asset_save`, `kk_places`,
     `wp_read`, `wp_update` — skip at info level and activate
     automatically when their module lands (merge order decided:
     overlay-first, module-presence-gated; no manifest sync step).
     `ADA_TOOL_SURFACES_MANIFEST` overrides the fragment path (`off`
     disables); hosts without a chaba checkout get no overlay;
     `registry()` reload keys on manifest + fragment mtimes.
     `realtime_provider.decls.yml` stays a drift/coverage baseline —
     full decl schemas remain inline in realtime_provider.py. Chaba
     `--check` drift gate is unchanged (it diffs the live manifest
     FILE; the overlay is a runtime merge, not a file sync).
   - *2026-12-19 (card nesttools-phase-4c-ada-ocb-lane-consumes,
     ADA-2594):* **ada-ocb lane adopted** — two consumption paths in
     the ada-voice repo (dispatch branch, pending merge):
     (a) `opencode/ada_mcp.py` loads
     `ada-control.tools.json` at startup and exposes only the names it
     carries (plus the generated `aliases` keys and the three absorbed
     compat aliases `ada_self_test`/`ada_self_verify`/`ada_bridge_info`,
     which the registry can no longer represent after the agent.info
     collapse). Registry rows gate visibility; the `@mcp.tool`
     implementations stay in the bridge and policy gates
     (native-menu/two-call, `confirmed`) are unchanged — the artifact
     is the tool-list baseline only. `ADA_TOOL_SURFACES_OCB` overrides
     the artifact path (`off` disables); `ADA_CHABA_CHECKOUT` overrides
     the chaba root; missing/unreadable artifact = unfiltered passthrough.
     Generated names with no implementation log `declared_not_live`
     (today: `ada_drive_*`, `ada_gmail_*` — same WARN class as --check).
     (b) `scripts/sync-ocb-opencode-mcp.py` merges the generated
     `opencode.mcp.json` `mcp` block into `opencode/opencode.json` —
     opencode.json is static JSON the binary reads, so consumption is
     a sync step (`--check` mode reports drift without writing);
     `ADA_TOOL_SURFACES_OCB`/`ADA_CHABA_CHECKOUT` env same as the
     bridge. Chaba `--check` drift gate unchanged (it diffs the live
     FILE; the bridge filter is runtime, the opencode.json sync keeps
     the file equal to the artifact).

## Non-goals / boundaries

- The registry is not a schema mirror — full JSON schemas remain at decl
  sources until phase-3 generators can carry them without drift.
- Secrets never enter the registry (API keys, token-in-URL endpoints are
  referenced by config path only — see `mcp.mddb`, `mcp.alphavantage`,
  `mcp.ha_*` rows).
- Provider rows catalog servers, not their inner tools — enumerate with
  `mcp_list_tools` at use time (`ssot.mcp-tools.yml` owns which server to
  pick per domain).

## Known dupes/gaps recorded in the registry

- `memory.search`, `wiki.extensions`, `media.adobe_stock_qc` — parallel
  implementations across ada-voice and ada-ocb (phase-2 targets).
- `board.plan`/`board.preflight`/`dev.start_check`/`dev.dispatch_check`
  exist only on ada-ocb; ada-voice has no equivalents (gap, intentional
  pending phase 2).
- `mcp.colab` vs `mcp.colab_upstream` name collision in devin config.
