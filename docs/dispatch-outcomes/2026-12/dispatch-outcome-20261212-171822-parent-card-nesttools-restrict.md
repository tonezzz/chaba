# Dispatch outcome — nesttools-macbook-michael-ha-allowlist-handwire

Card: nesttools-macbook-michael-ha-allowlist-handwire (parent SEC-1910 / nesttools-restrict-devin-mcp-ha-michael-484d06)

## Result: DONE (with one upstream caveat)

tony-macbook was reachable this run (ssh to tony-macbook / 100.77.76.112 ok —
the 2026-12-10 blocker cleared).

### Changes made on tony-macbook (all under ~/.config/devin/)

1. **Backup**: `mcp_config.json` copied to
   `~/.config/devin/mcp-backups/mcp_config.json.<UTC-timestamp>` before edit
   (same pattern as deploy-devin-mcp-config.yml). Escape hatch: restore that
   file to put the `url` entry back.
2. **mcp_config.json**: `mcpServers["michael-ha"]` replaced — `url` key dropped,
   now exactly:
   ```json
   {"command":"/usr/bin/python3",
    "args":["/home/tony/.config/devin/mcp-scripts/mcp-allowlist.py",
            "--allowfile","/home/tony/.config/devin/mcp-scripts/allowlist.ha-michael.json"]}
   ```
3. **mcp-scripts/**: deployed canonical `mcp-stdio-bridge.py` and
   `allowlist.ha-michael.json` via scp. All three required files now exist and
   sha256-match `ansible/files/mcp-scripts/` in this worktree:
   - mcp-allowlist.py  `6d92226d…b797` (was already present, already matched)
   - mcp-stdio-bridge.py `0f769e3c…839e`
   - allowlist.ha-michael.json `bea2fef5…8e17`

### Live probe (run on tony-macbook against the exact mcp_config command)

- `initialize`: ok
- `tools/list`: **31 tools** (all read-only ha_* names; `ha_call_service`,
  `ha_reload_core`, `ha_call_write_tool` etc. absent)
- `tools/call ha_call_service` → JSON-RPC error **-32601** (filtered, never
  reaches upstream)
- `tools/call ha_get_state` → passes the allowlist and reaches upstream
  (returns a normal result, not -32601)

### Caveats / notes

- **tools/list = 31, not 32.** The allowlist declares 32 patterns, but upstream
  michael-ha (http://100.80.105.88:9584, 77 tools) does not currently advertise
  `ha_get_entity_exposure`. The filtered surface is the intersection, so 31 is
  correct. Verified identical on tony-omen (also 31) — macbook now matches the
  fleet exactly; no divergence introduced.
- **Upstream read tools currently return an error payload.** Every allowed
  `tools/call` (ha_get_state, ha_get_overview, ha_search) returns
  `{"success": false, "error": {"code": "COMPONENT_COMMAND_FAILED",
  "message": "The ha_mcp_tools component handshake failed: ha_mcp_tools/info is
  not registered…"}}`. This is an upstream michael-ha HA-component issue
  (third-party production HA), identical for any client — it is NOT an
  allowlist/config problem. The restriction layer works correctly: write tools
  are rejected -32601 before ever reaching upstream. If read tools should
  actually return data, the ha_mcp_tools integration on michael-ha needs
  attention (out of scope here — and precisely the kind of actuation this card
  exists to keep devin lanes away from).

## How to verify

```bash
ssh tony-macbook 'python3 -c "import json;print(json.load(open(\"$HOME/.config/devin/mcp_config.json\"))[\"mcpServers\"][\"michael-ha\"])"'
ssh tony-macbook 'cd ~/.config/devin/mcp-scripts && sha256sum mcp-allowlist.py mcp-stdio-bridge.py allowlist.ha-michael.json'
# live probe: spawn the command from mcp_config.json, send initialize +
# tools/list + tools/call ha_call_service (expect -32601) / ha_get_state.
```

Probe script used: `/tmp/probe-michael-ha.py` (also left at
`tony-macbook:/tmp/probe-michael-ha.py`).

## Files changed in worktree

None — this was a remote host hand-wire; no repo commits. Deliverable is the
live config on tony-macbook plus this outcome doc.

lessons:
- tony-macbook's hand-managed mcp_config.json needed the michael-ha entry
  hand-edited even though deploy-mcp-scripts.yml already ships the three
  mcp-scripts files to it — the playbook places files, not config entries.
- allowlist.ha-michael.json declares 32 patterns but upstream only advertises
  31 of them (ha_get_entity_exposure absent from the 77-tool surface) —
  tools/list counts the intersection, so "32" in specs means allowlist size,
  not advertised count. Same on omen/dell.
- michael-ha upstream currently fails its ha_mcp_tools component handshake for
  ALL tools/call (read included) — enforcement verified via -32601 rejection +
  pass-through, not via payload content.
