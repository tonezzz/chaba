# Dispatch outcome — nesttools-ha-mcp-component-unpin-after-core-upgrade

Card: unpin `ha-mcp==9.2.0` + upgrade `ha_mcp_tools` after HA core upgrades.
DONE WHEN (all three instances): HA cores upgraded, component >=9.5.0,
pip_spec pin removed, MCP tool call verified.

## Result: 1 of 3 instances fully done (mn-ha-dev, the dev twin); prod pair gated on a board request

### Recon findings (verified against upstream source)

- ha-mcp component **9.5.0** requires HA core **>= 2026.12.1**
  (`MIN_EMBEDDED_HOME_ASSISTANT_VERSION` in const.py; `hacs.json`
  `homeassistant: "2026.12.1"`). It imports
  `homeassistant.helpers.validation_errors` + `probatio`, which exist only
  on HA 2026.12.x — `probatio==0.13.0` is a core requirement from
  2026.12.0 and the 2026.12 image ships Python 3.14.10 (ha-mcp needs
  >=3.14,<3.15). Confirmed 404 on 2026.11.x core tree.
- **Unpin is automatic**: 9.5.0 `config_flow` is VERSION=1/MINOR_VERSION=2
  and `entry_migration.py::async_migrate_entry` drops `options.pip_spec`
  once when `minor_version<2`. With no override,
  `spec_dist.effective_pip_spec` falls back to the manifest pin
  `ha-mcp==9.5.0` — component+server ship in lockstep, no more floating
  auto-update channel.
- All three live entries verified as version 1 / minor_version 1 with
  `options.pip_spec=ha-mcp==9.2.0`, `entry_type: server` — identical
  migration path on each.

### mn-ha-dev — DONE and verified (2026-12-13 ~14:30 +07)

- HA core 2026.9.0 -> **2026.12.2** (quadlet image tag on mn01,
  `mn-ha-dev.service` rootless podman).
- Component 2.0.1 -> **9.5.0** from github tag v9.5.0
  (`custom_components/ha_mcp_tools`, 93 files), with the slow-import
  timeout patch carried forward on the new constant names
  (`READY_STALL_TIMEOUT_SECONDS=300`, `READY_TOTAL_CAP_SECONDS=900` —
  upstream renamed them, no underscore prefix).
- Entry auto-migrated to minor_version 2; `options.pip_spec` gone;
  `data.last_pip_spec=ha-mcp==9.5.0`; secret_path/webhook_id/URL
  unchanged (`/private_aSB1IxBAYl59pk-9YxGfGQ`).
- Verified: MCP initialize `serverInfo.version=9.5.0`; tools/list = 77
  `ha_*` tools (same as 9.2.0 baseline); `ha_get_state sun.sun`,
  `ha_list_services`, `ha_get_system_health` (reports core-2026.12.2,
  python 3.14.10) all live; UI :8124 200; tony-test dashboard 200;
  zero component errors in journal; `pip show ha-mcp` = 9.5.0 in container.
- Backups on mn01: `~/ha_mcp_tools-2.0.1.bak-20261213`,
  `~/.config/mn-ha-dev/.storage/core.config_entries.bak-ha-mcp-unpin-20261213`,
  live old dir `~/.config/mn-ha-dev/ha_mcp_tools.2.0.1.disabled`
  (outside the custom_components scan path).
- Note: `systemctl stop` logged a benign rootless-podman netns cleanup
  error (`kill network process: permission denied`) — container removed
  fine, service start clean. Pre-existing quirk, not related to upgrade.

### Prod instances — gated, runbook staged

Board request `ha-mcp-9-5-0-needs-ha-core-2026-12-1-mn-36e144` raised
with options; recommended: upgrade michael-ha now (one-step HAOS
2026.11.1->2026.12.2, already pending, dev-twin config just proven), hold
tony-ha for an attended window (2026.8.3->2026.12.2 is a 4-month jump on
the live house with album_slideshow/cozylife_local/gemini_live/sonoff/
xiaomi_miot custom integrations). No answer yet at dispatch end — the
request stays open on the card for Tony.

Full per-instance procedures (including file-transfer paths and
rollback) are in the job doc:
`docs/ssot/jobs/mcp-tools/2026-12-13-ha-mcp-9-5-unpin-component-upgrade.yml`

### Repo changes (commit d077e53de73 on dispatch branch, not pushed)

- `docs/ssot/jobs/mcp-tools/2026-12-13-ha-mcp-9-5-unpin-component-upgrade.yml` (new)
- `docs/ssot/infrastructure/ssot.home-assistant.mn-ha-dev.yml` — image tag -> 2026.12.2, component note
- `docs/ssot/infrastructure/ssot.home-assistant.mcp.yml` — mn_ha_dev verified_at 2026-12-13 + upgrade notes

### How to verify

- `python3 /tmp/mcp_call.py http://mn01:9585/private_<token> ha_get_state sun.sun` (or `scripts/home-assistant/ha-mcp-call.py` on a host with `~/.config/secrets/ha-mcp-urls.env`) -> live state JSON; initialize reports `ha-mcp 9.5.0`.
- On mn01: `podman exec mn-ha-dev python3 -c "import homeassistant.const as c; print(c.__version__)"` -> 2026.12.2; `grep pip_spec ~/.config/mn-ha-dev/.storage/core.config_entries` -> absent from options.
- https://mn01.taila0626a.ts.net:8124/tony-test/pf4 -> 200.

lessons:
- "ha-mcp component 9.5.0 unpin is automatic: entry_migration.py drops options.pip_spec when minor_version<2 — never hand-edit .storage for the pin; the manifest requirements pin ha-mcp==9.5.0 so server+component ship in lockstep."
- "ha-mcp 9.5.0 needs HA core >=2026.12.1 (validation_errors helper + probatio are core-shipped only from 2026.12.0; Python 3.14.10). Check MIN_EMBEDDED_HOME_ASSISTANT_VERSION in const.py + hacs.json before planning a component upgrade."
- "Upstream renamed the readiness constants in 9.5.0 (READY_STALL_TIMEOUT_SECONDS/READY_TOTAL_CAP_SECONDS, no underscore) — the mn01 slow-import patch must be re-applied on the new names when upgrading."
- "mn-ha-dev stop shows a benign rootless-podman 'kill network process: permission denied' cleanup error — service still stops/starts cleanly; don't mistake the failed state for a real fault."
- "Prod HA core upgrades are a real gate for unattended dispatch: tony-ha is 4 releases behind on the live house — prove the path on mn-ha-dev (its dev twin) and get explicit approval before touching prod cores."
