# Dispatch outcome — ada-ocb opencode playlive on idc02

Card: `give-ada-ocb-opencode-on-idc02-the-playl-bf9ac0`
Branch: `dispatch/20261215-214928-goal-ada-ocb-opencode-sessions` (commit `eb711208d81`, not pushed)

## What changed

- `ansible/playbooks/deploy-mcp-scripts.yml` — idc02 `mcp_scripts_matrix` gained `playlive-hosts-loader.py` + `allowlist.playlive.json`; subset comment updated to describe the opencode/eval-lane purpose.
- `ansible/files/idc02/mcp-scripts/allowlist.playlive.json` — NEW per-host override of the shared allowlist: same 14-tool allow list, but `env.PLAYLIVE_HOSTS_FILE` points at `/home/tony/CascadeProjects/chaba/docs/ssot/infrastructure/playlive-hosts.yml` (the shared file's `chaba-tony-dell` path does not exist on idc02).
- idc02 `~/.config/opencode-serve/opencode.json` — added `mcp.playlive` (type local, enabled, timeout 120000): `ada-mcp venv python → mcp-allowlist.py --allowfile allowlist.playlive.json -- ada-mcp venv python → playlive-hosts-loader.py`, with `PLAYLIVE_HOSTS_FILE` env. Backup at `opencode.json.bak-playlive-20261215`.
- `docs/ssot/infrastructure/ssot.mcp.yml` + `ssot.tools.yml` — playlive notes record the ada-ocb/idc02 wiring (notes-only; no `opencode:` registry row — see lessons).
- `docs/ssot/jobs/mcp-tools/2026-12-15-ada-ocb-opencode-playlive-idc02.yml` — job trail with evidence + rollback.

## Decisions

- **Allowlist wrapper over bare loader** — matches the declared "both agent lanes route playlive through mcp-allowlist.py" contract and filters self_heal/reload_hosts/upload/stash/drop. Used the 14-tool set (eval kept; idc02 has no Chrome CDP/logged-in profile so the SEC-2125 eval concern doesn't apply there; unattended 13-tool variant stays the devin-dispatch shadow).
- **Venv python, not bare `python3`** — idc02 system python3 lacks the `mcp` package that exec'd `mcp-servers/mcp-playlive/playlive-server.py` (FastMCP) needs; `/home/tony/.local/venvs/ada-mcp/bin/python` has it (same interpreter the other idc02 local-MCP entries use).
- **Legacy `~/.config/opencode/opencode.json` playlive left disabled** — verified OPENCODE_CONFIG is an additive config source over the global file and the serve entry wins the `playlive` key (14 tools connected live). Dead entry is documented stopgap; removal is cosmetic.
- **No gen-tool-surfaces registry row** — `ada-ocb/opencode.mcp.json` models ada-voice's canonical `opencode/opencode.json` (repo-relative commands); a host-absolute idc02 entry would fail the drift gate. Host-local wiring falls under the suppressed `mcp-idc02-undeclared-configured` finding.

## Result / verification

- `scripts/ansible-run.sh playbooks/deploy-mcp-scripts.yml --check --diff --limit idc02` → clean, exactly the 2 new files; real run `ok=18 changed=2 failed=0`.
- Direct stdio probe on idc02: initialize + tools/list → exactly the 14 allowlisted tools; `playlive_list_sessions` → `{"ok": true, "sessions": []}`.
- Consumer proof through the RUNNING serve: `opencode run --server http://100.123.163.11:4096` session called `tools.playlive.playlive_list_sessions` → `{"ok": true, "sessions": []}`; `~/.local/share/opencode/log/opencode.log` shows `mcp connected server=playlive tools=14` (run=6f763979), no transport error. Config hot-reloads — no service restart needed.
- `gen-tool-surfaces.py --check --repo-only` passes for tony_omen + tony_dell.
- `opencode mcp list` is NOT a valid verification surface — it reports "No MCP servers configured" even with populated config files.

## How to verify

```
ssh idc02 'opencode run --server http://100.123.163.11:4096 --auto --archived \
  "Call the playlive_list_sessions MCP tool once"'
grep playlive ~/.local/share/opencode/log/opencode.log | tail
```

lessons:
- `OPENCODE_CONFIG` is additive over `~/.config/opencode/opencode.json`, not a replacement — debug via `opencode --standalone debug config` (per-source docs) and real `opencode run --server` sessions; `opencode mcp list` ignores file-configured servers entirely.
- Shared `allowlist.playlive.json` hardcodes `PLAYLIVE_HOSTS_FILE=~/CascadeProjects/chaba-tony-dell` — any non-dell host needs the `ansible/files/<host>/mcp-scripts/` override (host dir wins over shared pool).
- playlive-server.py needs the `mcp` python package — use `~/.local/venvs/ada-mcp/bin/python`, not system python3 (idc02 system python has yaml but no mcp).
- Adding `ada-ocb` to a provider row's `agents` in ssot.tools.yml forces an `opencode:` spec whose output lands in the generated artifact gated against ada-voice's canonical opencode/opencode.json — host-local opencode wiring belongs in notes + the suppressed idc02 finding instead.
