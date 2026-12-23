# Dispatch outcome — nesttools-registry-refresh (2026-12-06)

## What changed

- `docs/ssot/infrastructure/ssot.tools.yml` — refreshed the NestTools registry to the
  2026-12-06 fleet state:
  - `overview.inventoried` updated with the fleet re-inventory result.
  - `inventory.sources` — devin mcp_config.json is now 23 servers on tony_omen
    (22 operational + google-home disabled) / 17 on tony_dell; added an
    antigravity agy source line (0 MCP servers on mn01).
  - `coverage` — 118 rows (94 tools + 24 providers).
  - `gaps` — removed the resolved mcp.colab collision; added an explicit
    per-host opencode.json note (no rows — host-local client variance).
  - `agent_lanes.antigravity` — probe results recorded (agy 1.4.7 on mn01 only,
    `agy mcp list`/`plugin list` empty, remote-control daemon inactive, config
    store `~/.gemini/config/mcp_config.json` empty). No tool rows — eval-stage.
  - `agent_lanes.devnest` — confirmed router plane, not a tool surface; no rows.
  - New provider rows `mcp.context7` (remote https://mcp.context7.com/mcp) and
    `mcp.kornia` (chaba mcp-servers/mcp-kornia, read-only GS evaluator).
  - `mcp.colab` note updated — collision resolved under OPS-0808.
- `docs/ssot/jobs/mcp-tools/2026-12-06-nesttools-registry-refresh.yml` — job trail.

## Results

- `python3 scripts/mcp-inventory.py --all` + `--consolidate`: 6 hosts observed —
  tony_omen ok (23 configured), tony_dell ok (18), idc02 ok (7, informational),
  mn01 + idc03 no-config, michael-ha unreachable (SSH refused by design,
  already suppressed). 3 findings, ALL human-suppressed → **no new undeclared
  drift**. Live artifacts in reports/mcp-inventory/ + reports/mcp-fleet/
  (gitignored; producer re-runs daily).
- agy CLI exists only on mn01 (v1.4.7); not on omen/dell/idc02/idc03/macbook.
- tony-macbook opencode.json exposes only `mcp-debug-readonly` via the
  mcp-allowlist.py wrapper — recorded as a note, not rows.

## Verify

- `python3 -c "import yaml; yaml.safe_load(open('docs/ssot/infrastructure/ssot.tools.yml'))"`
- `python3 scripts/mcp-inventory.py --consolidate` → reports/mcp-fleet/MCP-FLEET-REPORT.md
- Commit `785032bc945` on branch `dispatch/20261206-153646-follow-up-to-agent-tool-regist`.

lessons:
- ssot.tools.yml plain (unquoted) scalars break on `: ` inside prose — write `—` not `:` mid-sentence or quote the value.
- agy's MCP config store on mn01 is `~/.gemini/config/mcp_config.json` (shared gemini-cli path), currently a 0-byte file; `agy mcp list` is the authoritative probe.
- tony-macbook is reachable via plain `ssh tony-macbook` but is NOT in ssot.mcp.yml hosts — per-host opencode variance there lives outside the fleet-inventory scope.
