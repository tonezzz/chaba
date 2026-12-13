# Dispatch outcome — nesttools-devin-mcp-tighten-allowlists (SEC-2125)

All six provider items implemented, deployed, and verified. Commit
`1ef2098e260` on `dispatch/25691209-083910-per-provider-actions-all-via-a`.
Trail doc: `docs/ssot/jobs/security/2026-12-09-devin-mcp-tighten-allowlists.yml`.

## What changed

1. **postgres** — created PG role `devin_ro` (LOGIN + `pg_read_all_data`
   only) on tony-dell `chaba-postgres-16`; verified SELECT works and
   CREATE/INSERT are denied. `run-postgres-mcp.sh` now prefers
   `~/.config/secrets/postgres-mcp-ro.env` (seeded on dell + omen,
   0600), falling back to the RW env with a warning. `pg_query` kept —
   writes now fail at the DB layer. Also hoisted the postgres/yomi
   allowlists from `per_host.tony_dell` to top-level: **tony-omen's
   generated config was completely unfiltered** (raw wrappers, full
   pg_*/yomi/github surfaces). Omen matrix gained the missing
   allowlist files.
2. **yomi** — `allowlist.yomi.json` 10→7 (dropped `send_message`,
   `login`, `login_complete`); same edit to the idc03 ssh-relay variant;
   deployed to idc03.
3. **mcp-debug** — dispatch-scoped shadow: `devin-dispatch.sh` now
   writes `.devin/mcp_config.local.json` into each new worktree pointing
   `mcp-debug` at `mcp-allowlist.py` + new
   `allowlist.mcp-debug-readonly.json` (the audited OPS-0902 8-tool
   read-only set). Devin merges project mcpServers by name over user
   config; the session itself is permission-blocked from writing the
   file (verified — write tool and shell redirect both rejected), so it
   can't self-remove. Interactive sessions keep full mcp-debug.
   Installed to `~/.local/bin/devin-dispatch` on tony-dell.
4. **mcp.health** — decision: drop, not accept-risk. New
   `allowlist.mcp-health.json` keeps 15 read tools, filters out
   `acknowledge_alert`, `resolve_alert`, `restart_service`,
   `reload_config`, `set_auto_recovery`, `sync_to_mddb`.
5. **icloud** — new `allowlist.icloud.json`: 22 readOnlyHint tools
   (enumerated live from mn01 icloud-mcp@2.1.3, 41 tools total); all
   mutators dropped plus `list-chats`/`read-messages` (private
   iMessage/SMS kept out of unattended sessions).
6. **playlive** — new `allowlist.playlive-unattended.json` (13 tools,
   minus `playlive_eval`), consumed by the same dispatch shadow.
   Interactive keeps the 14-tool allowlist.

## Deploys run

- `deploy-mcp-scripts.yml --limit tony-dell,tony-omen` then `--limit idc03`
- `deploy-devin-mcp-config.yml -e mcp_config_apply=true` (dell+omen;
  secrets preserved via mcp-config-merge.py; omen also gained the
  declared-but-missing colab-mcp BROWSER env)

## Verification

`mcp-allowlist.py --list-only` per file: postgres 6 (connecting as
`devin_ro`), yomi 7, mcp-health 15, mcp-debug-readonly 8,
playlive-unattended 13 on dell; icloud 22 on omen. Live
`mcp_config.json` on both hosts confirmed routing through the proxy.
Shadow-writer python verified emitting both entries. This session
predates the changes — the NEXT dispatch gets the shadowed surface.

## Gaps / follow-ups

- **tony-macbook unreachable** (ssh timeout): allowlist files, config
  rewiring, and postgres-mcp-ro.env not applied there. Re-run
  `deploy-mcp-scripts.yml --limit tony-macbook` + seed the ro env when
  it returns. Its hand-managed mcp_config still carries the github
  `*_ui` drift noted in the audit.
- mn01 has no devin mcp_config — nothing to tighten (shadow skips it).
- Full mcp-debug remains for interactive sessions by design.
- runner-tooling.manifest.json: bumped `devin_dispatch` pin plus
  repaired pre-existing stale pins (`runner_agent`, `dispatch_repos`)
  — the contract test was already red on master.

lessons:
- Devin merges `.devin/mcp_config.local.json` mcpServers BY NAME over the user config (project > user) — per-worktree shadows give dispatch sessions a different MCP surface without touching shared config; sessions are permission-blocked from writing the file themselves.
- `per_host.<host>.allowlist` in ssot.mcp.yml filters ONLY the named host — tony-omen generated completely unfiltered postgres/yomi/mcp-health/icloud until allowlists were hoisted to top-level.
- `deploy-devin-mcp-config.yml` + `mcp-config-merge.py` is the governed path for mcp_config.json — generate-mcp-config.py alone emits `<PRIVATE_>` placeholders that would break token-bearing servers.
- runner-tooling.manifest.json pin drift was already red on master; bump all stale pins in the same commit as any tooling change.
