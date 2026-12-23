# Dispatch outcome — nesttools-security-rotate-scrub-ha-mcp-p-223447

DONE WHEN met: (1) all three ha_mcp_tools secret_path values rotated live and
verified, (2) every consumer repointed, (3) SSOT scrubbed to `<PRIVATE_TOKEN>`,
(4) canonical secrets in `~/.config/secrets/` + ansible-vault.

## What changed

**Rotation (live, verified):** edited `.storage/core.config_entries`
`ha_mcp_tools.data.secret_path` while each instance was stopped
(webhook_id untouched — no `/api/webhook/mcp_*` consumers exist). New paths
verified by MCP `initialize` → 200 and `ha_get_state` returning live state;
old URLs → 404.

- tony-ha (tony-omen, `tony-ha.service`): `…/private_qnCrh4uaKI7KlgXIdX3aow`
- mn-ha-dev (mn01, `mn-ha-dev.service`): `…/private_aSB1IxBAYl59pk-9YxGfGQ`
- michael-ha (HAOS via tony-omen core-ssh, `ha core`): `…/private_RWCAHAJ5nq8htiwi2wuaWi`

**Consumers repointed:** `~/.config/devin/mcp_config.json` on
tony-omen/tony-dell/tony-macbook (url fields; backups `*.bak-ha-mcp-rotate-20261212`);
`allowlist.ha-michael.json` on same 3 hosts → `MCP_BRIDGE_URL=${HA_MCP_MICHAEL_URL}`;
OpenClaw `~/.openclaw/openclaw.json` on tony-omen (also fixed stale
`tony-dell` host → `tony-omen.taila0626a.ts.net`; gateway restarted —
`openclaw-gateway.service` active).

**Repo (commit e3e050e8e2e on dispatch branch, 21 files):**
- `mcp-allowlist.py`: `${VAR}`/`$VAR` expansion in allowfile env values,
  resolved from process env then `~/.config/secrets/*.env` — keeps the
  michael-ha token out of git AND the deployed JSON.
- `allowlist.ha-michael.json`, `audit-mcp-verify.yml` (now vault-driven),
  `ha-mcp-call.py` + `deploy-mn-ha-dev.sh` (secrets-env fallback).
- SSOT scrub: `ssot.services.yml`, `ssot.home-assistant{,.mcp,.mn-ha-dev,
  .michael,.michael-ha.topology,.howto}.yml`, `ssot.mcp.yml`, `ssot.tools.yml`,
  `ssot.dynamic-references.yml`, `ssot.secrets.yml`, `ssot.focus.current.
  archive`, two job docs, `tony-ha-cold-standby.md` runbook → `<PRIVATE_TOKEN>`.
- New `ansible/inventory/group_vars/all/vault.yml` (encrypted, `ha_mcp_urls`).
- Trail doc: `docs/ssot/jobs/security/2026-12-12-ha-mcp-secret-path-rotation.yml`.

**Secrets boundary:** `~/.config/secrets/ha-mcp-urls.env`
(`HA_MCP_TONY_URL`/`HA_MCP_MN_DEV_URL`/`HA_MCP_MICHAEL_URL`, chmod 600) on
tony-omen, tony-dell, tony-macbook, mn01, idc02; cataloged in
`ssot.secrets.yml` id=`ha-mcp-url-tokens` with rotate runbook.
Residual: devin `mcp_config.json` url-type servers still carry literal
URL+token per host (url transport has no env slot) — same trust domain as
before; canonical copies now also vaulted. Follow-up card filed:
`nesttools-ha-mcp-component-unpin-after-core-upgrade` (HOM-2240).

## Incident found + fixed during verification

Restarting HA triggered the ha_mcp_tools embedded-server **auto-update**
(ha-mcp 9.2.0 → 9.5.0), which broke the component handshake
(`COMPONENT_COMMAND_FAILED: ha_mcp_tools/info is not registered`) on
mn-ha-dev + michael-ha — server 9.5.0 requires custom component ≥9.5.0,
installed was 2.0.1. Upgrading the component to 9.5.0 then failed harder:
it imports `homeassistant.helpers.validation_errors` (absent on HA
2026.8.3/2026.9.0) and needs the `probatio` package. **Fix:** reverted
`custom_components/ha_mcp_tools` to the `.bak-20261212` copy (2.0.1) on all
three instances and pinned `options.pip_spec="ha-mcp==9.2.0` in each
`.storage/core.config_entries` — explicit pip_spec disables auto-update.
Timeout patch (`_READY_STALL_TIMEOUT_SECONDS=300`,
`_READY_TOTAL_CAP_SECONDS=900`) preserved. All three verified working
afterward. tony-ha/mn-ha-dev HA cores are old (2026.8.3 / 2026.9.0) —
component 9.5.0 unpin is gated on core upgrades (HOM-2240).

## How to verify

- `curl -X POST http://mn01:9585/private_aSB1IxBAYl59pk-9YxGfGQ -d '{"jsonrpc":"2.0","id":1,"method":"initialize",...}'` → 200 (repeat for the other two new URLs; old paths 404).
- `python3 scripts/home-assistant/ha-mcp-call.py --tool ha_get_state --arg entity_id=sun.sun` on a host with the secrets env → live state JSON.
- `git show e3e050e8e2e` — scrub + consumer changes; `ansible-vault view ansible/inventory/group_vars/all/vault.yml`.

lessons:
- "Restarting HA triggers ha_mcp_tools embedded-server auto-update — an un-pinned pip_spec let ha-mcp jump 9.2.0->9.5.0 and break the handshake on old cores. Pin pip_spec BEFORE rotating/restarting."
- "ha_mcp_tools secret_path rotation needs no options flow or HASS_TOKEN: stop instance, edit .storage/core.config_entries data.secret_path, start. webhook_id can stay put."
- "michael-ha access: ssh tony-omen -> ssh michael-ha (core-ssh, root); config /config->/homeassistant; BusyBox only — no python3/docker; use ha core stop/start + sed."
- "Custom component upgrades are not drop-in: ha-mcp-tools 9.5.0 needs newer HA core helpers (validation_errors) + deps (probatio) — check HA core version first."
- "Plain-scalar YAML notes break on `): ` — colon+space inside a `- note` line; pre-commit ssot-validate caught it."
