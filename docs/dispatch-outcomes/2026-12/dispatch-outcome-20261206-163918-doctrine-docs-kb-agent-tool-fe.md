# Dispatch outcome — nesttools-write-door-bypass-audit (SEC-1901)

## What was done

Audited every non-`read` row in `docs/ssot/infrastructure/ssot.tools.yml`
(53 rows: 29 `kind: tool` + 24 `kind: provider`) and traced each to its
enforcement point using board-api.py door/auth code, the generated
ada-tools-commands catalog, staged ada-voice tools.d sources, and MCP
server surfaces.

## Result

Deliverable: `docs/reports/nesttools-write-door-audit-2026-12-06.md`
(committed on this dispatch branch).

Verdicts: 8 rows door-enforced (devnest.news, wiki.extensions,
edu.lesson, dev.opencode_dispatch, ops.sweep, board.respond,
board.card_action + mcp.ada_control via constituents); the rest are
lane-only or provider-internal. Key distinction documented: doors
enforce transport+shape; `confirmed`/`owner_only` tiers are enforced
only in-lane — no door can verify them today.

8 finding cards filed via board-api /card:
- SEC-1909 nesttools-door-wp-cms-writes (high) — WP writes hold
  wp-boards.env on ada backends, bypass the door entirely
- SEC-1910 nesttools-door-ha-actuation — HA writes + devin mcp.ha_*
- SEC-1911 nesttools-door-mddb-writes — mddb bank writes incl.
  devin-handoff ledger and mcp.mddb
- SEC-1912 nesttools-door-display-vcast (low)
- SEC-1913 nesttools-door-google-gdrive (low)
- SEC-1914 nesttools-devin-dispatch-door — voice `devin` tool spawns
  dispatch outside board-api
- SEC-1915 nesttools-devin-mcp-provider-gates — 24 providers need
  per-provider verdicts (postgres execute, yomi send_message,
  playlive eval/self_heal flagged)
- OPS-1916 nesttools-registry-drift-202612 — missing rows (wp writer,
  wp_update confirmed-mutating, wiki_read, printer…) + read-labeled
  mutators

Accepted-risk documented in-report for genuinely local-only paths
(device_acl, member_keys, agent.ops local leg, percussion,
adobe_stock_qc, voice_fx, llama/colab compute lanes, read-only
providers).

Identity contract section resolves the lane-identity question for
OPS-1890/OPS-1891: proposed lane-asserted actor envelope
{lane, principal, tier, session, auth∈transport|asserted|signed} —
transport stays the write floor, signed assertions required before any
door enforces a policy tier server-side.

## How to verify

- Report: docs/reports/nesttools-write-door-audit-2026-12-06.md
- Cards SEC-1909..1915 + OPS-1916 in board backlog
- Re-extract rows: python yaml over ssot.tools.yml policy!=read

lessons:
- ada-voice's real per-tool surface lives in docs/kb/ada-tools-commands.md (generated catalog) + ada-memory backup SSOT JSONs — the registry is stale vs live; always diff the catalog.
- board-api `from`/actor fields are self-asserted attribution only — transport identity (tailscale login / edge CF email / local loopback) is the real authZ; any local process can POST as tony.
- kind=provider `policy: mixed` rows delegate policy to per-server tool surfaces + mcp-allowlist.py wrappers — no service-layer enforcement exists for the devin provider plane.
- WP writes from ada-voice bypass board-api entirely (wp_client + wp-boards.env on backend hosts) — the unified door covers lesson/job/report/inbox/wiki but NOT arbitrary WP posts/CPTs; highest-priority leak found (SEC-1909).
- /card API accepts `id`+`title`+`spec`+`priority`+`tags`+`column:backlog` and auto-assigns SEC/OPS refs — filing findings via API worked cleanly, no YAML races.
