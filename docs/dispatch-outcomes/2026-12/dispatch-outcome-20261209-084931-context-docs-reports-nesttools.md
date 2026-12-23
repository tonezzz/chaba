# Dispatch outcome — nesttools-restrict-devin-mcp-ha-michael-484d06

## What changed

Implemented card option (a): the devin lane's `michael-ha` MCP server
(third-party household production HA, ha-mcp 9.2.0) is now restricted to
read-only tools via the existing `mcp-allowlist.py` + `mcp-stdio-bridge.py`
pattern (same as alphavantage).

- `ansible/files/tony-omen/mcp-scripts/mcp-stdio-bridge.py` →
  `ansible/files/mcp-scripts/mcp-stdio-bridge.py` (promoted to shared
  pool so tony-dell/macbook get it) **plus a real bug fix**: `_sse_payloads`
  used `str.splitlines()`, which splits on U+2028/U+0085/U+2029 inside JSON
  string values — ha-mcp tool descriptions contain them, so every
  `tools/list` through the bridge returned "empty reply". Now splits on
  `\n` only and joins multi-`data:`-line events per SSE spec.
- `ansible/files/mcp-scripts/allowlist.ha-michael.json` (new,
  ansible-managed): bridge command + `MCP_BRIDGE_URL` env (token out of
  `ps`; the token is already committed in
  `docs/ssot/infrastructure/ssot.home-assistant.mcp.yml`, so no new
  secret enters git) + allow list = exactly the 32 tools upstream
  annotates `readOnlyHint=true`.
- `docs/ssot/infrastructure/ssot.mcp.yml` `michael-ha`: url-form →
  allowlist form (`allowlist:`, `filter: allowlist`, `filtered_tools:`).
- `ansible/playbooks/deploy-mcp-scripts.yml`: matrix gains
  `allowlist.ha-michael.json` (dell/omen/macbook) and
  `mcp-stdio-bridge.py` (dell/macbook).
- `docs/ssot/infrastructure/ssot.tools.yml` `mcp.ha_michael` notes +
  job trail `docs/ssot/jobs/mcp-tools/2026-12-09-ha-michael-readonly-allowlist.yml`.

## Result / verification

Live end-to-end probe from mn01 against the real endpoint (read-only
calls only):

- `tools/list` through the full chain → exactly the 32 read tools
  (77 upstream tools; 45 mutating hidden).
- `tools/call ha_call_service` and `ha_reload_core` → `-32601`
  allowlist rejection, never reach upstream.
- `tools/call ha_get_state(sun.sun)` → real upstream result.
- `generate-mcp-config.py --host tony_omen|tony_dell` emits the
  command/args allowlist form; `mcp-config-merge.py` shows expected
  url→command drift, no unresolved placeholders.

DONE WHEN is satisfied at the config level; enforcement lands on
tony_omen/tony_dell at the next converge-check pass
(deploy-mcp-scripts before deploy-devin-mcp-config — allowfile lands
first, no fail-open window in the normal path).

## How to verify / rollout notes

- After merge + repo-sync: converge-check (or gated
  `deploy-mcp-scripts.yml` then `deploy-devin-mcp-config.yml
  -e mcp_config_apply=true`) installs the allowfile + bridge and
  rewrites the `michael-ha` mcp_config entry on omen/dell.
- **tony-macbook**: `mcp_config.json` is hand-managed (outside
  `agent_lane_hosts`) — the provider-gates audit confirmed macbook
  carries michael-ha live, so its entry needs the same
  command/args + `--allowfile` wiring by hand (both files now deploy
  there via the matrix).
- Escape hatch: `MCP_ALLOWLIST_OFF=1`, empty allow list, or repoint to
  the bare url — full surface restored.
- New upstream tools stay hidden until the allowlist is updated
  (fail-closed) — deliberate for third-party prod.

lessons:
- mcp-stdio-bridge.py `_sse_payloads` used `str.splitlines()` — splits
  on U+2028/U+0085/U+2029 inside JSON strings; ha-mcp emits them, so
  tools/list silently returned "empty reply". Split SSE bodies on `\n`
  only.
- michael-ha's MCP token is already committed in
  ssot.home-assistant.mcp.yml — its allowfile is ansible-managed (no new
  secret), unlike the alphavantage unmanaged-allowfile precedent.
- A "restricted-allowlist" for an HTTP MCP needs no new proxy code:
  mcp-stdio-bridge.py + mcp-allowlist.py already compose into
  stdio↔streamable-HTTP filtering (alphavantage pattern).
