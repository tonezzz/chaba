# Dispatch outcome — con01-tool-surface-decision (AUD-1944 finding 6)

## What was found

con01's "0 agent config surfaces" is **consistent with the declared
architecture, not an accidental gap** — but the fleet declaration had gone
stale relative to con01's real role:

- **con01 is a live dispatch runner at cap 3** (`runner_cap: 3`,
  `runner_max_load_pc: 1.6` in host_vars; live "3/3" defers on the card
  today). Card comms prove `executor=devin` `devin-task-*` units ran on
  con01 on 2026-12-06 (exit=0). `executor=claude` is NOT servable there —
  auto-route falls through to devin.
- **devin CLI is installed** — con01 is in the `devin_cli_hosts` ansible
  group, v3000.16.11 verified 2026-12-03. The `runner_fleet` prose still
  said "cap 1 … script+container — no devin CLI, Phase 4 pilot" — stale on
  cap, executors, AND the parsed `types` set ({script,container} hid its
  dispatch capability from `unsatisfiable_reasons`).
- **MCP surfaces are agent-lane-scoped by declaration**:
  `ssot.mcp.yml scope_model.agent_lane_hosts = [tony_omen, tony_dell]`;
  con01 is explicitly named a non-declared host. `deploy-devin-mcp-config.yml`
  targets only omen+dell; `gen-tool-surfaces.py` emits devin artifacts only
  for those two; `nesttools-surfaces.yml` declares no con01 lane; mcp-inventory
  treats "no-config" as informational, not drift.
- **Dispatch is designed to work tool-less**: cards carry spec + lesson
  primer + rails; agents use built-in tools + direct board-api HTTPS. This
  session itself (mn01 devin dispatch) has `mcp_list_servers = []` and is
  completing fine.
- con01's stale ada-voice checkout (~20 tools.d modules) is a jev-bench job
  dependency, not a lane surface; fleet checkout drift is already covered by
  card `nesttools-checkout-drift`. opencode-serve :4096 on con01 is the
  OpenChamber pane, not the dispatch path.

## What changed (commit 943362fa39a on dispatch branch)

- `docs/ssot/infrastructure/ssot.tools.yml` — `agent_lanes.devnest` note now
  records the per-host surface-inheritance contract (executors inherit the
  EXECUTING host's agent config; only agent_lane_hosts carry MCP) + the con01
  verified state; `inventory.gaps` gained the non-agent-lane dispatch entry.
- `docs/ssot/kanban/ssot.kanban.yml` — `runner_fleet` con01 clause corrected:
  cap 3 gate 1.6, types dispatch+script+container, devin CLI present,
  no-agent-MCP note. Verified `dispatch_repos.fleet_capabilities()` now
  returns the real types.
- `docs/ssot/jobs/mcp-tools/2026-12-07-con01-tool-surface-decision.yml` —
  full evidence trail + decision-request record.

## Decision status

Board request raised on the card (keep-tool-less ★recommended vs minimal
read-only surface vs defer). **Pending Tony's answer** — the SSOT now records
the current contract either way; if Tony picks "wire minimal surface" the
follow-up is ssot.mcp.yml scope entries + `deploy-devin-mcp-config.yml`
hosts + `agent_lane_hosts` review.

## How to verify

- `python3 -c "import yaml; yaml.safe_load(open('docs/ssot/infrastructure/ssot.tools.yml'))"`
- `python3 -c "import sys; sys.path.insert(0,'scripts/board'); import dispatch_repos; print(dispatch_repos.fleet_capabilities()['con01'])"`
- Card comms on `con01-tool-surface-decision` + the open `/request`.

lessons:
- ssot.tools.yml agent_lanes entries are YAML PLAIN scalars — space+hash starts
  a comment and a continuation line starting with '[' parses as a flow
  sequence; both silently truncate/break the doc (bit me twice this run).
- nesttools-audit agent_configs only checks ~/.config/<client>/ files —
  devin CLI also reads project-scope .devin/mcp_config.json (absent in chaba
  repo) so the probe is complete for dispatch purposes.
- ssot.kanban.yml runner_fleet prose is parsed by dispatch_repos.py —
  '(type+type)' inside the host clause is a live claim-gate input, not
  documentation; stale clauses produce false unclaimable warnings.
