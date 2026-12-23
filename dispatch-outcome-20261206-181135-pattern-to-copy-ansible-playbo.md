# dispatch outcome — nesttools-ansible-converge

Date: 2026-12-06 · Card: nesttools-ansible-converge · Branch: dispatch/20261206-181135-pattern-to-copy-ansible-playbo · Commit: b45fa9f9173 (not pushed)

## What changed

**New converge playbook** `ansible/playbooks/deploy-nesttools-surfaces.yml` (+3 task files, 1 vars catalog) extending the `deploy-mcp-scripts.yml` pattern to every agent lane surface it did not own:

- `playbooks/vars/nesttools-surfaces.yml` — single catalog, the declared-vs-generated switchboard. `kind: section` (JSON section merge), `kind: file` (checksum-gated copy + validate=), `kind: generated` (OPS-1891 plug point — SURFACE-PENDING until `gen-tool-surfaces.py` lands; generator absence is reported, never failed).
- `scripts/ops/json-section-merge.py` — generic top-level-JSON-section merge: desired overlaid on live doc, live-only entries preserved as `extras_in_live`, `<PRIVATE_...>` placeholders filled from live values (secrets never enter git), verdict JSON, rc=2 on unresolved placeholders.
- Canonical desired state under `ansible/files/<host>/<pool>/` (host override wins over `ansible/files/<pool>/`, resolved via delegated stat — fileglob only matches files and warns on misses).
- Declared surfaces: opencode.json `mcp` on idc02/tony-dell/tony-macbook; macbook `allowlist.mcp-debug-readonly.json`; agy `~/.gemini/config/mcp_config.json` `mcpServers` on mn01 (4 read-only servers) + tony-dell (declared empty); `agy-readonly/server.py` on mn01; ada-voice tools.d manifest `kind: generated` on idc03/tony-omen.
- `converge-check.py`: 6 CONVERGES tuples (`nesttools_apply`) + DIGEST_ONLY_PLAYBOOKS entry (section merges run a controller-side command and can carry live secrets — never auto-applied); `ssot.ansible-change-procedure.yml` playbook_registry gained the new playbook + the previously-missing deploy-mcp-scripts.yml.

## Result / verification

- `ansible-playbook playbooks/deploy-nesttools-surfaces.yml --check --diff` — 6/6 reachable hosts ok, changed=0, failed=0, every host `drift=no` (idc03/tony-omen report `pending OPS-1891`). con01 declares no surface and can't ssh to itself (pre-existing; reachable from the tony-dell controller).
- **Real drift found and fixed**: tony-dell opencode `ada-control` pointed at `~/CascadeProjects/ada-bridge/opencode/ada_mcp.py` — a checkout that does not exist on dell (dead MCP server). Applied `-e nesttools_apply=true --limit tony-dell`: merged config installed (ada-voice path, python3, timeout 60000 matching proven idc02), timestamped backup at `~/.config/nesttools-backups/tony-dell/`, post-apply check clean.
- **Hand-edit revert proven**: appended a comment to mn01 `~/.local/share/agy-readonly/server.py` → `--check` flagged `drift=yes detail=content` → real converge run reverted it byte-identical.
- DRIFT-AUDIT contract: ONE canonical `playbook=/host=/drift=/detail=` line per host emitted last (verified against `DRIFT_RE` in both consumers); per-surface breakdown rides `SURFACE-VERDICT` debug lines into the aggregate detail.

## How to verify

```
cd ansible && ansible-playbook playbooks/deploy-nesttools-surfaces.yml --check --diff
# apply a surface: ansible-playbook playbooks/deploy-nesttools-surfaces.yml -e nesttools_apply=true --limit <host>
```

Job trail: `docs/ssot/jobs/infrastructure/2026-12-06-nesttools-ansible-converge.yml`. Card comms posted.

## Notes for reviewers

- tony-dell desired timeout is 60000 (idc02-proven), not live's stale 10000 — flagged in vars comment.
- idc02's 6 live-only mcp extras (incl. mddb with live X-API-Key) are preserved by design; secrets never enter git.
- `~/.codeium/mcp_config.json` (windsurf/legacy Codeium on tony-dell/omen) deliberately left unmanaged — ownership ambiguous.
- OPS-1891 caveat recorded in vars file: ada-voice dest lives inside a git checkout; generator author must pick the delivery contract before flipping `kind: generated` entries live.

lessons:
- DRIFT-AUDIT field order is a contract: playbook=/host=/drift=/detail= must stay adjacent — extra fields between playbook= and host= silently break DRIFT_RE, and verdicts[-1] means only the LAST line per host counts; emit ONE aggregate verdict per host.
- ansible.builtin.fileglob matches FILES only (never dirs) and warns 'Unable to find' on missing paths — use delegated stat for optional per-host canonical resolution.
- Multi-line {{ }} expressions inside a >- folded debug msg leak a literal newline into the emitted line — precompute via set_fact, keep msg fields single-line.
- ansible_date_time top-level fact access triggers INJECT_FACTS_AS_VARS deprecation on ansible-core 2.21 — use ansible_facts.date_time.*.
- Live config can be silently BROKEN not just drifted: tony-dell opencode ada-control referenced a nonexistent checkout — converge fixed a dead MCP server.
