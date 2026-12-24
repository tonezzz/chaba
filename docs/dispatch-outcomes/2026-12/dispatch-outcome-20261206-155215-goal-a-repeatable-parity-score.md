# Dispatch outcome — nesttools-parity-bench (2026-12-06)

## What was built

Repeatable NestTools parity scorecard, re-runnable via one command:

- `scripts/nesttools/parity-scorecard.py` — three metric stages
  (`coverage`, `parity`, `utilization`) + `report` + `publish`,
  crash-resumable via `reports/nesttools-parity/.<date>.partial.json`
  (cache v2). Coverage = declared `surfaces:`/`agents:` rows vs live
  probe per lane (ada `/api/tools` on idc03, guest CHABA_ALLOW/DECLARATIONS
  extraction, ada-ocb `ada_mcp.py` tool names, devin
  `~/.config/devin/mcp_config.json` keys per host, `agy mcp list`).
  Parity = 13 fixtures in `evals/nesttools-parity/fixtures.yml`, one per
  tool domain, each declaring prompt / required tools / expected backend /
  gate expectation / verifier; mutations confined to throwaway card
  `nesttools-parity-probe-target-throwaway-0340b3`.
  Utilization = 14d census from ada call-logs, ada-control calls.jsonl,
  devin sessions.db tool_call_state.
- `evals/nesttools-parity/fixtures.yml` — 13 fixtures across 6 lanes.
- `docs/ssot/infrastructure/ssot.reports.yml` — `nesttools-parity` L2
  node (artifact_pattern, publish sink `wiki-reports` →
  `Reports:NestTools-Parity`), added under `system-report` children.
- `docs/ssot/infrastructure/ssot.tools.yml` — repaired ~15
  `surfaces.devin` values to real mcp_config.json server keys
  (mcp-gpu, mcp-debug, docs-trade, mcp-weaviate, mcp-health,
  home-assistant, mn-ha-dev, michael-ha, google-home{,-lan}, colab-mcp,
  mcp-colab); devin coverage 45.8% → 95.7%.
- `docs/ssot/jobs/mcp-tools/2026-12-06-nesttools-parity-scorecard.yml` —
  job doc: probe surfaces, first-run results, gate semantics verified,
  cards filed, known limits.

## First full run — reports/nesttools-parity/2026-12-06.{json,md}

(reports/ is gitignored; regenerate with
`python3 scripts/nesttools/parity-scorecard.py run`; digest published to
`Reports:NestTools-Parity` wiki page 426 via board-api /publish,
event `evt-a6726e0e770d5125`, both sinks delivered.)

Coverage (declared ∩ live): ada-voice 90.1% (64/71), ada-dev 0%
(lane dead — port 8005 no listener since 2026-11-27),
guest 100% (9/9), ada-ocb 92.9% (26/28), devin 95.7% raw / 100%
effective, antigravity n/a (zero MCP servers configured).

Parity: ada-voice 11 pass / 1 fail / 1 no_surface; ada-ocb 5 pass /
8 no_surface; devin 12 pass / 1 no_surface; guest declared-only;
antigravity all no_surface; ada-dev all probe_error (dead lane).

Utilization 14d: ada-voice 1443 calls / 36 canonical tools;
ada-ocb 3523 calls / 24 tools; devin per-host sessions.db census.
Token cost per lane is NOT metered anywhere (call-logs have no token
fields; sessions.db has no token columns) — disclosed in the report.

## Real findings surfaced (carded)

- `nesttools-parity-registry-drift` — 145 gaps: declared-not-live
  (7 ada-voice + 2 ocb + host.status), live-undeclared (12 ada-voice +
  2 ocb + devin mcp-focus/michael-dev/colab keys), missing focus-inbox
  canonical row.
- `ada-dev-lane-down-since-1127` — ada-dev unit disabled/dead since
  2026-11-27; all its scorecard numbers are environmental, not defects.
- `ada-memory-search-mddb-timeout` — real outage: memory bank search
  times out at 8s with circuit-breaker degradation (the one genuine
  ada-voice parity fail).
- Gate semantics verified live: kanban move confirm-gate (single-use
  cfm- token, 300s), wiki_extension confirmed-tier two-call flow,
  cms_publish_page/ada_lesson/control_entity confirmed refusals,
  device_acl owner_only read. control_entity's catalog `policy:
  confirmed` is actually danger-scoped in `_check_control_allowed` —
  noted on the drift card; no dangerous entity exists on tony-ha so
  that branch is unprobeable.

## How to verify

```
python3 scripts/nesttools/parity-scorecard.py run            # full run
python3 scripts/nesttools/parity-scorecard.py coverage       # one stage
python3 scripts/nesttools/parity-scorecard.py publish        # -> Reports:NestTools-Parity
```

Artifacts: `reports/nesttools-parity/2026-12-06.{json,md}` +
`meta.yml` (gitignored, host-local); wiki digest at
Reports:NestTools-Parity; job doc under `docs/ssot/jobs/mcp-tools/`.

lessons:
- `ssot.tools.yml` `surfaces.devin` had drifted from real
  `~/.config/devin/mcp_config.json` server keys on ~15 rows — always
  probe the live config, never trust declared surface names.
- ada-lane tool names need `tool_runner._ALIASES` resolution or
  coverage undercounts badly (guest went 0%→100%, ada-voice
  live-unmapped 87→12).
- `status: disabled` catalog rows must be excluded from the coverage
  denominator or every lane shows phantom gaps.
- `control_entity` catalog `policy: confirmed` is misleading — the
  live gate only demands confirm for `memory._safety=='dangerous'`
  entities; verify gate claims against `_check_control_allowed`, not
  the catalog field.
- JSON-over-SSH probes need `raw_decode` (or banner-strip) — idc03
  sshd emits a pre-banner line that breaks `json.loads` on the whole
  body.
