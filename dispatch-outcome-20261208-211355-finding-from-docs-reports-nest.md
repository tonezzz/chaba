# Dispatch outcome — nesttools-door-ha-actuation (SEC-1910)

## What changed

Recorded a per-surface door verdict for every HA-mutating surface from the
SEC-1901 write-door audit, in `docs/ssot/infrastructure/ssot.tools.yml`
row notes (the DONE WHEN), plus a decision trail at
`docs/ssot/jobs/mcp-tools/2026-12-08-nesttools-ha-actuation-door-verdicts.yml`.

| surface | verdict |
|---|---|
| ha.control_entity | accepted-risk-with-reason — acl_decision() + danger-scoped confirm_token is the declared voice-lane boundary |
| media.tv_action | accepted-risk-with-reason — same in-lane boundary; rest_command.tv_action on backend token |
| speaker.enroll | accepted-risk-with-reason — mutation needs a live speaker session REST can't forge (verified 2026-12-07) |
| mcp.ha_home | accepted-risk-with-reason — operator lane; token-in-URL already on host so allowlist is speed-bump; no per-token HA ACL |
| mcp.ha_mn_ha_dev | accepted-risk-with-reason — dev instance, lowest blast radius |
| mcp.ha_michael | **restricted-allowlist** — third-party household (Michael's prod HA); restrict devin lane to read tools |
| mcp.google_home_lan | accepted-risk-with-reason — cast/media verbs only on Tony's own devices; same class as display-vcast card |

## Decisions

- **Option (a) door: deferred, carded** — `nesttools-ha-write-proxy-door-board-api-619318`.
  A door today enforces transport+shape only: per-entity/per-speaker policy
  can't cross the wire until the signed actor envelope lands
  (docs/kb/lane-identity-contract.md). The durable prize is HA token custody
  + one audit point — design questions enumerated on the card.
- **Option (b) accepted-risk: taken** for voice lanes and Tony-owned devin
  providers, with reasons recorded per row.
- **Option (c) per-lane tokens: rejected** — HA tokens carry no per-entity
  scoping.
- **michael-ha singled out**: it's someone else's production home; devin
  lane has zero per-tool policy and `ha_call_service` is verified live.
  Implementation carded: `nesttools-restrict-devin-mcp-ha-michael-484d06`
  (HTTP variant of mcp-allowlist.py vs ha_mcp_tools-side scoping; OpenClaw's
  toolFilter read-only precedent exists on tony_omen).

## Incidental registry fixes

- `mcp.ha_home` backend corrected tony-dell:9584 → tony-omen:9584.
- `mcp.ha_michael` backend corrected tony-dell:19584 → 100.80.105.88:9584.
  (Both stale since the 2026-10-26 ha-mcp-endpoint-repoint; ssot.mcp.yml
  was already correct.)

## How to verify

- `grep -n 'Door verdict' docs/ssot/infrastructure/ssot.tools.yml` — 7 hits.
- `python3 -c "import yaml; yaml.safe_load(open('docs/ssot/infrastructure/ssot.tools.yml'))"` — parses.
- Trail: `docs/ssot/jobs/mcp-tools/2026-12-08-nesttools-ha-actuation-door-verdicts.yml`.
- Follow-on cards on the board: `nesttools-ha-write-proxy-door-board-api-619318`,
  `nesttools-restrict-devin-mcp-ha-michael-484d06`.

lessons:
- ssot.tools.yml `backend:` fields drift from ssot.mcp.yml after endpoint repoints — the tools registry is not regenerated from mcp.yml; check both when touching provider rows.
- mcp-allowlist.py is stdio-only; http transport MCP servers (all mcp.ha_*, google_home_lan) have no existing filter mechanism — an HTTP variant or server-side scoping is needed for restricted-allowlist verdicts.
- ada-dev (:8005) excludes ALL HA tools per ssot.services.yml even though ssot.tools.yml lists it as an agent on ha.* rows — registry `agents:` reflects code surface, not instance config.
- OpenClaw on tony_omen already runs the HA MCP with toolFilter=read-only set — a working precedent for the michael-ha restriction.
