# Dispatch outcome — nesttools-restrict-devin-mcp-ha-michael-484d06 (retry)

## What this session did

This was a **landing** dispatch, not new implementation. The 2026-12-09
run already implemented card option (a) — michael-ha restricted to the
32 `readOnlyHint=true` tools via `mcp-allowlist.py` +
`allowlist.ha-michael.json` + `mcp-stdio-bridge.py` — verified live
end-to-end (mutating tools rejected `-32601`, reads pass). It failed to
land only because merge-sweep hit a conflict in
`ansible/playbooks/deploy-mcp-scripts.yml` and the attempt cap was
reached. Tony answered the merge-conflict request: "resolve — let devin
resolve the conflict and land it".

- Fetched `origin/dispatch/20261209-084931-context-docs-reports-nesttools`
  (tip `00adaf47319`, 2 commits: impl `d9394434997` + outcome doc).
- Merged it into this branch (cut from current `origin/master`
  `690a0282271`). Only conflict: three `mcp_scripts_matrix` hunks in
  `deploy-mcp-scripts.yml` — master had added
  `allowlist.mcp-debug-readonly.json`, `allowlist.mcp-health.json`,
  `allowlist.playlive-unattended.json` (macbook) and
  `allowlist.icloud.json` (omen) while the branch added
  `allowlist.ha-michael.json` to dell/macbook/omen. Resolved as the
  union, entries kept alphabetical.
- Merge commit `37e61799da7`; pre-commit SSOT validation passed.
- Updated the job trail
  `docs/ssot/jobs/mcp-tools/2026-12-09-ha-michael-readonly-allowlist.yml`
  status → `merged-awaiting-converge` with a `landing:` note.

## Verification performed

- `git diff FETCH_HEAD` on `mcp-stdio-bridge.py`: merged file is
  byte-identical to the verified branch version; the only delta vs
  master's old host-dir copy is the SSE `splitlines()` fix itself —
  no master-side changes were lost in the `tony-omen → shared pool`
  rename.
- `python3 -m py_compile` clean on `mcp-stdio-bridge.py` +
  `mcp-allowlist.py`; `allowlist.ha-michael.json` parses; both SSOT
  YAMLs parse.
- `generate-mcp-config.py --host tony_omen` and `--host tony_dell`
  both emit `michael-ha` as
  `python3 mcp-allowlist.py --allowfile .../allowlist.ha-michael.json`
  (the allowlist branch wins over the kept `url:` upstream doc).
- Allowlist file schema matches the managed `allowlist.github.json`
  precedent (`command`/`env`/`allow`); the embedded
  `MCP_BRIDGE_URL` token is already committed in
  `docs/ssot/infrastructure/ssot.home-assistant.mcp.yml` — no new
  secret enters git.
- Rollout path confirmed in `scripts/ops/converge-check.py`: both
  `deploy-mcp-scripts.yml` and `deploy-devin-mcp-config.yml` are
  CONVERGES entries for tony-omen/tony-dell with apply vars — the
  allowfile + bridge land before/with the mcp_config rewrite; no
  fail-open window in the normal path. tony-macbook's hand-managed
  `mcp_config.json` still needs the same wiring by hand (documented
  in the trail doc).

## Result

DONE WHEN is satisfied at the config level once this merges: devin-lane
`michael-ha` exposes only the 32 read tools; `ha_call_service`,
`ha_reload_core`, and all write/delete/service tools are hidden from
`tools/list` and rejected on `tools/call`. Live enforcement lands on
tony-omen/tony-dell at the next converge-check pass after repo-sync;
escape hatch remains `MCP_ALLOWLIST_OFF=1` / repoint to bare url.

## How to verify

- After merge-sweep lands this branch: on tony-omen or tony-dell,
  `~/.config/devin/mcp-scripts/allowlist.ha-michael.json` exists and
  `mcp_config.json` `michael-ha` shows the `--allowfile` command form.
- Functional: `MCP_ALLOWFILE=~/.config/devin/mcp-scripts/allowlist.ha-michael.json
  python3 ~/.config/devin/mcp-scripts/mcp-allowlist.py --list-only`
  → exactly 32 tools; a `tools/call ha_call_service` probe → `-32601`.

lessons:
- Dispatch retry after a merge-sweep conflict: fetch the old
  `dispatch/<date>-<slug>` branch from origin and merge it into the
  fresh worktree — do not re-implement; the prior session's commits
  (incl. its dispatch-outcome doc) are the deliverable.
- `deploy-mcp-scripts.yml` `mcp_scripts_matrix` is a hot conflict
  file — every new managed allowlist/script adds a line per host;
  union-resolve keeping alphabetical order.
- mn01 has no pytest and no repo .venv — the merge test gate is
  fail-closed there, so close_out holds merges on this runner;
  merge-sweep on idc03 is the path that actually lands dispatch
  branches (it runs the same gate where pytest exists).
