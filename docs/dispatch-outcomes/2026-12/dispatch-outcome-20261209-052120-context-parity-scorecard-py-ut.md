# Dispatch outcome — nesttools-dead-tools-pruning (2026-12-09)

## What changed

- **New `scripts/nesttools/dead-tools.py`** — consumes the parity-scorecard
  utilization census (scorecard JSON or `--refresh-util` live re-census) plus
  `ssot.tools.yml` and emits `reports/nesttools-parity/dead-tools-<date>.{json,md}`.
  Zero-call canonical rows per telemetry lane are split `fleet_dead` /
  `lane_subset`; called-but-failing rows go to a separate `reliability` list.
  Per-lane proposal: `core` = observed-used ∪ keep-despite-zero
  (owner_only | mutates | ada hot full-schema decls); `extended_opt_in` = the
  rest. `--publish` rides board-api `/publish`.
- **`scripts/nesttools/parity-scorecard.py`** — new `_dead_tools_summary()`
  embeds a compact dead-tools rollup (`doc.dead_tools`) into the weekly
  scorecard report, rendered in both markdown and the published wikitext.
- **`docs/ssot/jobs/mcp-tools/2026-12-09-nesttools-dead-tools.yml`** — job trail.

## Result (first run, fresh 14d census via `--refresh-util`)

- 73 canonical rows fleet-dead (zero calls on every telemetry lane).
- ada-voice: 15/81 tools used, 569 calls → 66 zero-call; proposal core 39 /
  opt-in 42; **~5035 prompt tokens/turn est. saving** (20,139 live wire decl
  chars/4, lazy schemas applied, FULL_SCHEMA_TOOLS kept whole — decl sizes
  probed on idc03).
- ada-dev: core 51 / opt-in 31, ~3695 tok est.; ada-ocb: core 24 / opt-in 5;
  devin: telemetry floor (mcp_call_tool unmetered — zero-call list
  overstated, flagged in report; do not prune devin surfaces from it).
- Report published: `Reports:NestTools-Dead-Tools` (wiki pageid 462,
  idempotency `nesttools-dead-tools-2026-12-09-v2`); proposal summary posted
  to card comms. PROPOSAL ONLY — per-lane sign-off required; pruning is a
  follow-up card per lane.

## How to verify

- `reports/nesttools-parity/dead-tools-2026-12-09.{json,md}` in the worktree
  (reports/ is gitignored — regenerate:
  `python3 scripts/nesttools/dead-tools.py --date 2026-12-09`
  or `--refresh-util` for a live census).
- `python3 scripts/nesttools/parity-scorecard.py report` on a host with the
  stage cache shows the new "Dead tools" section.
- Wiki: Reports:NestTools-Dead-Tools.

lessons:
- ssh_python output carries the fleet SSH banner on stderr AFTER the JSON payload — parse with `json.JSONDecoder().raw_decode`, not `json.loads`.
- Fresh `--refresh-util` census can show FEWER calls than an older same-length window: call-log files age out by mtime at the window edge (569 vs 1345 calls observed).
- board-api /publish dedupes on idempotency_key — republishing corrected numbers the same day needs a new key suffix (used `-v2`).
- devin sessions.db `tool_call_state` only sees builtin tools; all MCP traffic is one `mcp_call_tool` meta-tool — per-tool dead analysis for devin is impossible until metered.
- ada-voice wire decl size is measurable without imports: AST-literal decl dicts from realtime_provider.py + tools.d DECLARATIONs, lazy-schema skeleton + FULL_SCHEMA_TOOLS hot set, chars/4 ≈ tokens.
