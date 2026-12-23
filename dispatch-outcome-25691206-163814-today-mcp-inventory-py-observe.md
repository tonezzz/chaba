# Dispatch outcome — nesttools-lane-coverage-metric

## What changed

`scripts/mcp-inventory.py --consolidate` now runs a lane-coverage pass
after the per-host rollup (card `nesttools-lane-coverage-metric`, OPS-1902):

- Every `vocab.agent_lanes` entry in `ssot.tools.yml` is compared against
  its live surface. Per-lane `{declared, exempt, observed, coverage_pct,
  missing[], no_surface[], status, hosts[]}` is emitted into
  `reports/mcp-fleet/MCP-FLEET-REPORT.md` + `.wiki` (new "Lane coverage"
  section), `reports/mcp-fleet/meta.yml` `extra.lanes`, and the headline.
- Observation sources (all live-probed at consolidate time, lazily — a
  lane with no expected rows costs no probes):
  - `devin` → enabled servers in `~/.config/devin/mcp_config.json`,
    unioned over `scope_model.agent_lane_hosts` (tony_omen, tony_dell);
    per-host presence kept in the observer's `per_host` (host-vs-host
    drift stays an L1 concern — the lane metric compares lanes).
    Disabled entries (`disabled`/`enabled:false`, e.g. google-home on
    omen) do not count as observed.
  - `ada-voice` / `ada-dev` / `ada-voice-guest` → AST parse of the
    production ada-voice checkout on idc03 (`fleet_observation.
    lane_coverage.ada_voice`, `ADA_VOICE_REPO` env overrides for tests):
    tools.d `manifest.yml` keys + `realtime_provider.py` name+description
    decls (same technique as `scripts/ada/tools-commands-catalog.py`);
    guest = `CHABA_ALLOW ∪ CHABA_TOOLS ∪ CHABA_DECLARATIONS`.
  - `ada-ocb` → hosts whose `opencode.json` `mcp` block has an enabled
    `ada-control` entry (live today: tony_dell, idc02) + `@mcp.tool` def
    names in `opencode/ada_mcp.py` on the same checkout.
  - `antigravity` → `command -v agy` probe over
    `antigravity_probe_hosts`; absent everywhere = `not-installed`,
    excluded from the floor, never a finding.
  - `devnest` / `future` → `no-rows` by design (router/reserved planes).
- Drift verdict: any declared-but-unobserved row OR `coverage_pct <
  fleet_observation.lane_coverage.floor_pct` (90) → finding
  `mcp-<lane>-lane-coverage` (warn) through the existing `finding_triage`
  pipeline (IDs are stable; human triage/suppression unchanged).
  `status: disabled` rows (e.g. `mcp.google_home`) are `exempt` and out
  of the denominator. Observer failure → `mcp-<lane>-lane-unreachable`.
- Publish rides the existing `/publish` sink — `Reports:Fleet-MCP-Inventory`
  picks up the lanes section automatically.

SSOT registrations:
- `ssot.mcp.yml` `fleet_observation.lane_coverage` — floor, ada-voice
  checkout target, antigravity probe hosts, semantics note.
- `ssot.reports.yml` `mcp-fleet` node `purpose` now names the lane
  metric (schema has no notes/children slot for non-node metrics;
  `meta.extra.lanes` is the machine surface).
- `ssot.tools.yml` — corrected 13 drifted `surfaces.devin` aliases to the
  real `mcp_config.json` server keys (gpu→mcp-gpu, docs_trade→docs-trade,
  ha_home→home-assistant, ha_michael→michael-ha, colab→mcp-colab,
  colab_upstream→colab-mcp, etc.). Required for the lane join — the old
  values were logical aliases that match no config key.

## Verified

- `python3 scripts/mcp-inventory.py --consolidate` against live hosts:
  ada-voice 91.5% (65/71), ada-voice-guest 100%, ada-dev 90.1% (64/71),
  ada-ocb 96.4% (27/28), devin 100% (23/23 expected, google_home exempt),
  antigravity/devnest/future `no-rows` — no probes, no findings.
- Deliberate-removal check: patched observer dropping `kanban` →
  `board.kanban` appears in `missing[]` and in the lane finding's
  `servers` list.
- Absent-lane check: antigravity has zero rows → `no-rows`, no finding,
  no ssh probes (lazy observers).
- `pytest tests/test_mcp_inventory.py` — 15 passed (6 new unit tests for
  norm/surface-candidates/row-verdict/exempt/ada_mcp/ada_voice_names).
- `node scripts/ssot-validate-all.mjs` — all files valid.
- `--host tony_dell` / `--host mn01` L1 producer unchanged.

## Findings the next scheduled run will open (real drift, for triage)

- `mcp-ada-voice-lane-coverage`, `mcp-ada-dev-lane-coverage`: registry
  declares `cms.chat_page`, `cms.cpt_post`, `cms.place_report`,
  `cms.wp_post`, `memory.asset_save`, `places.lookup` (+ `host.status`
  no-surface for ada-dev) — none exist on the idc03 prod checkout.
  Likely registry-vs-deploy drift (tools renamed/merged, e.g. manifest
  has `wp`/`map_embed`/`wiki_*`) — needs a registry refresh or deploy,
  Tony's call via finding_triage.
- `mcp-ada-ocb-lane-coverage`: `host.status` declared for ada-ocb but no
  `ada_host_status`-style tool in `ada_mcp.py`.

## Caveats / notes

- `mcp_list_tools` (live tool-call verification) is not callable from a
  cron producer; config/decl presence is the probe. Agent-side
  `mcp_list_tools` remains the deep check.
- Lane coverage is union-across-hosts; intentional per-host variance
  (e.g. icloud/alphavantage omen-only) does not count as lane misses —
  per-host gaps remain L1 findings.
- tools.d decl names are taken from `manifest.yml` keys (the registered
  surface); per-module decl-name drift inside tools.d/*.py is not
  cross-checked (same limitation as before).

lessons:
- ssot.tools.yml `surfaces.<lane>` values were logical aliases, not the
  real config keys — always verify a "declared name" against the actual
  config file before building a join on it.
- The ada-voice "live" surface is the idc03 production checkout, NOT the
  tony-dell edit checkout — they drift (dell was missing host_status.py
  and had a dirty ada_mcp.py during this session).
- `status: disabled` rows already exist in ssot.tools.yml — coverage
  metrics must exempt non-active statuses or they false-positive forever.
- Lazy observers matter: probing `agy` on 5 hosts daily for a lane with
  zero registry rows is pure waste — compute needed lanes first.
