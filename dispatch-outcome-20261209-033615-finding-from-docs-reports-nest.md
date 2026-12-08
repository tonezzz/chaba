# Dispatch outcome — nesttools-devin-mcp-provider-gates (SEC-1915)

## What was done

Verified every mutating-or-unverified devin-lane MCP provider from the
SEC-1901 write-door audit against the **live** `tools/list` surface
(tony-macbook dispatch session) plus repo source
(`mcp-servers/*`, `ansible/files/mcp-scripts/`, `scripts/mcp_debug/`,
`stacks/mn01/*`). All **24 `kind: provider` rows** in
`docs/ssot/infrastructure/ssot.tools.yml` now carry a dated verdict in
`notes:` — DONE WHEN satisfied.

## Verdicts (summary)

- **Tighten → filed SEC-2125** (`nesttools-devin-mcp-tighten-allowlists`,
  via board-api /card):
  - `mcp.postgres` — `pg_query` is arbitrary SQL, NOT read-only (audit
    label wrong; grants unverified — pg_connect refused from macbook).
  - `mcp.debug` — RCE-grade: `mcp_raw` checks only argv[0] then runs
    `bash -c`/ssh; prefixes include python3/sed/xargs/nohup → remote exec
    on 5 hosts; plus put_file/eget/remediate/system/ssot_append.
    `mcp-debug-readonly` already exists as the safe surface.
  - `mcp.yomi` — `send_message` (real LINE sends), `login*` in allowlist.
  - `mcp.health` — mutating (audit scored it read): restart_service,
    alert ack/resolve, set_auto_recovery, reload_config, sync_to_mddb.
  - `mcp.icloud` — full Apple-ID PII mutation; read-subset recommended.
- **Accepted-risk-with-reason**: `mcp.playlive` (eval + reuse_context
  caveat; upstream self_heal/reload_hosts/upload verified filtered),
  `mcp.notebooklm`, `mcp.gpu`, `mcp.ha_home`, `mcp.ha_mn_ha_dev`,
  `mcp.google_home_lan` (existing SEC-1910 verdicts re-verified live).
- **Accepted-risk (by design)**: `mcp.github`, `mcp.colab`,
  `mcp.colab_upstream`, `mcp.llama`.
- **Door/card-tracked**: `mcp.mddb` → nesttools-door-mddb-writes;
  `mcp.ha_michael` → restricted-allowlist impl card; `mcp.ada_control`
  → door-enforced via constituents.
- **Read-only verified live**: alphavantage, docs-trade, weaviate,
  kornia, context7; google_home disabled.

## Files changed (commit 460985d2271 on dispatch branch, not pushed)

- `docs/ssot/infrastructure/ssot.tools.yml` — verdicts on all 24 provider rows
- `docs/reports/nesttools-write-door-audit-2026-12-06.md` — dated addendum correcting the provider table
- `docs/ssot/ssot.devin.tools.yml` — stale "filtering never deployed" note corrected
- `docs/ssot/jobs/security/2026-12-09-devin-mcp-provider-gates.yml` — trail doc

## How to verify

```
python3 -c "import yaml; d=yaml.safe_load(open('docs/ssot/infrastructure/ssot.tools.yml')); rows=[t for t in d['tools'] if t.get('kind')=='provider']; print([t['name'] for t in rows if 'verdict' not in str(t.get('notes','')).lower()])"
# → []
```

Card `nesttools-devin-mcp-tighten-allowlists` (SEC-2125) carries the
implementation follow-ups.

lessons:
- Provider-plane audits must enumerate the LIVE tools/list — mcp.health was scored read-only but exposes restart_service/set_auto_recovery/sync_to_mddb.
- mcp-allowlist.py filters tools/list AND rejects tools/call, but is lane-local config — bypassable via MCP_ALLOWLIST_OFF=1 or a repointed mcp_config; postgres's "read toolset" still held arbitrary-SQL pg_query.
- scripts/mcp_debug mcp_raw checks only argv[0] against allowed_prefixes then bash -c's the full string — interpreter prefixes (python3/sed/xargs) make it arbitrary remote exec.
- Deployed allowlist copies drift per host — tony-macbook's github surface exposed *_ui write tools absent from repo allowlist.github.json.
