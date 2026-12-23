# Dispatch outcome — nesttools-phase3-generators (OPS-1891)

## What changed

- **`scripts/gen-tool-surfaces.py`** (new, ~790 lines): reads
  `docs/ssot/infrastructure/ssot.tools.yml` + `ssot.mcp.yml` (reusing
  `generate-mcp-config.py` as `gmc` for server resolution) and emits six
  artifact types into `docs/ssot/generated/tool-surfaces/`, all marked
  `# generated from ssot.tools.yml — do not edit`:
  - `ada-voice/tools.d.manifest.yml` — manifest rows (policy→manifest
    policy, secondary→secondary_allowed, timeout→timeout_s)
  - `ada-voice/realtime_provider.decls.yml` — builtin decl stubs
  - `ada-ocb/opencode.mcp.json` — mcp block for the ada-ocb lane
  - `ada-ocb/ada-control.tools.json` — bridge tool list
  - `devin/mcpServers.{tony_omen,tony_dell}.json` — per-host mcpServers
  - `devin/mcp-wrappers.expected.{host}.yml` — expected launcher bindings
- **`--check` drift mode**: diffs generated output vs live surfaces —
  ada-voice `backend/tools.d/manifest.yml`, `realtime_provider.py` decls,
  `opencode/opencode.json`, `opencode/ada_mcp.py` bridge tools, live
  `~/.config/devin/mcp_config.json` (per host), and
  `ssot.mcp-wrappers.yml` active bindings + ansible pool coverage.
  `_redact()` normalizes `<PRIVATE_*>` URL tails, headers/env values,
  secret-ish keys, and script-path args to basenames so secret rotation
  and host path prefixes never read as drift.
- **`ssot.tools.yml`**: +9 rows backfilled for live ada-voice tools missing
  from the registry (ada_capabilities, ada_consult, ada_fleet_jobs,
  gesture_controls, hotmail_mail, map_embed, wiki_read, wiki_search, wp);
  `timeout_s` backfilled on tools.d rows; `instances`/`module`/
  `mcp.ada_control` launch spec added. Now 129 rows.
- **`ssot.mcp.yml`**: google-home `transport: http` added; scope narrowed
  `agent-lanes` → `[tony_omen]` (verified live only on omen).
- **`ssot.mcp-wrappers.yml`**: synced to live-verified state — +12 rows
  (allowlist.{alphavantage,playlive,github,postgres,yomi,mcp-kornia}.json,
  run-colab-mcp, mcp-icloud-ssh, mcp-yomi, single-instance bindings for
  mcp-{colab,gpu,weaviate,llama}); `mcp-github-proxy` and `run-llama-mcp`
  demoted to legacy with verification notes; `mcp-debug.sh` promoted to
  active (per-host split vs mcp-debug-ssh.sh documented).
- **`docs/kb/agent-tool-federation.md`**: phase 3 marked landed, phase 4
  marked partial (drift gate exists; ada-voice consumption + CI wiring
  remain).
- **`docs/ssot/jobs/mcp-tools/2026-12-06-nesttools-phase3-generators.yml`**:
  job trail with findings.

## Result / verification

```
python3 scripts/gen-tool-surfaces.py            # writes artifacts
python3 scripts/gen-tool-surfaces.py --check --host tony_omen \
    --mcp-config <live omen mcp_config.json> --ada-voice-repo ~/CascadeProjects/ada-voice
# -> 0 failures, 2 warnings (asset_save, kk_places declared_not_live — staged, not deployed)
# same for --host tony_dell -> 0 failures, 2 warnings
```

Live-vs-generated: devin mcp_config omen 23=23 / dell 17=17 exact match
after redaction; ada-voice decls 38=38, opencode bridge 30=30 match;
manifest live 37 vs generated 39 (the +2 are the staged tools above).

Deliberate drift proven: swapping github's launcher arg to `run-EVIL.sh`
in a copy of live mcp_config.json produced `FAIL mcp_config github:
entry mismatch`, exit 1.

No secret material in generated files — only the registry's own
`<PRIVATE_*>` placeholders (resolved from `~/.config/secrets` at deploy
time by the existing generator path).

## Findings for follow-up

- `allowlist.alphavantage.json` exists on tony-omen but is missing from
  `ansible/files` pool — deployment gap (job trail `findings`).
- Phase-4 remainder: wire `--check` into tools-lint/CI; ada-voice loading
  generated manifest requires an ada-voice worktree (out of scope here).

lessons:
- Live mcp_config.json conventions differ from generate-mcp-config.py defaults: blocked servers stay as `{"disabled": true}` entries and `scope:` must filter even row-disabled stubs, or disabled servers leak onto excluded hosts.
- ssot.mcp-wrappers.yml had silently drifted (github proxy, run-llama-mcp documented active but unused on both agent hosts) — always verify `file:`/`server:` bindings against live args, not just presence.
- Per-host launcher divergence is normal (run-*.sh vs allowlist.*.json vs ssh vs repo server.py); the wrappers check needs the full declared keyspace for orphan detection or host-scoped checks false-positive.
- Plain YAML scalars break on `:` at end-of-line inside multi-line notes — quote or rephrase.
- `Path.glob("ansible/files/**/mcp-scripts/*")` covers both the shared pool and per-host pools — good single pattern for "documented launcher" checks.
