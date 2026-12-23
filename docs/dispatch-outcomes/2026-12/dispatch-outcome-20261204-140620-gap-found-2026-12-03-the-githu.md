# Dispatch outcome — ansible-mcp-scripts-converge

Card: `ansible-mcp-scripts-converge` — make `~/.config/devin/mcp-scripts/`
ansible-managed per-host files so the hand-applied SYS-1718 GitHub MCP fix
survives rebuilds and hand-edits surface as drift.

## What changed (commit 7739c69a889 on dispatch branch)

- **`ansible/files/mcp-scripts/`** — new shared canonical pool, 28 files
  built from live-verified content across tony-dell/macbook/omen/idc03/idc02
  (incl. files that were never in the repo: `mcp-allowlist.py`,
  `mcp-github-proxy.py`, `mddb-bridge.py`, all `allowlist.*.json`,
  `mcp-icloud-ssh.sh`, `mcp-stdio-bridge.py`, `mcp-notebooklm-ssh.sh`).
- **`ansible/files/tony-omen/mcp-scripts/`** — 10 per-host overrides
  (`chaba` exec-checkout paths, icloud/stdio-bridge helpers, playlive
  allowlist variant, `mcp-focus.sh` override so converge can't write the
  dell-only `chaba-tony-dell` path onto omen).
- **`ansible/files/idc03/mcp-scripts/`** — 3 ssh-relay (`tony-dell-m2m`)
  allowlist variants; `allowlist.github.json` gained the 4 SYS-1718
  actions tools it was missing.
- **`ansible/playbooks/deploy-mcp-scripts.yml`** — per-host deploy matrix
  (5 hosts, refuses unlisted), sha256 live-vs-canonical drift computation
  emitting `DRIFT-AUDIT playbook=deploy-mcp-scripts.yml host=… drift=yes|no`
  verdicts, visudo-style `validate=` (bash -n / ast.parse / json.load),
  and post-deploy classification of leftover live files into
  unmanaged/exempt/junk (junk = .bak/.disabled/.archive/~ report-only,
  never deleted; `allowlist.alphavantage.json` exempt — live API key,
  secrets stay in `~/.config/secrets/`).
- **`scripts/ops/converge-check.py`** — 5 CONVERGES entries so every tick
  hash-compares live vs repo and auto-applies whitelisted copy changes
  (copy-only converge, same model as deploy-runner-tools.yml).
- **`scripts/generate-mcp-config.py`** — `--install-wrappers` now reads
  the ansible/files tree (shared + host overlay); **`scripts/mcp-scripts/`
  retired** (21 files, all have canonical counterparts).
- Path refs updated: `ssot.services.yml` launcher, `yomi-troubleshooting.md`.
- Job trail: `docs/ssot/jobs/infrastructure/2026-12-04-mcp-scripts-ansible-converge.yml`.

## Verified

`ansible-playbook --check --diff` from the tony-dell controller (worktree
copy staged at /tmp/mcp-ansible-check): **5/5 hosts ok, 0 failed,
0 unreachable.** Drift verdicts matched the inventory exactly:

| host | drift | detail |
|---|---|---|
| tony-dell | yes | mcp-notebooklm.sh:content (comment-level) |
| tony-macbook | yes | mcp-notebooklm.sh:content (live ran local `podman exec` — dead, canonical fixes to ssh mn01) |
| tony-omen | yes | run-github-mcp.sh:content — **SYS-1718 fix applies** |
| idc03 | yes | allowlist.github.json:content — actions tools added |
| idc02 | no | in sync |

`unmanaged=[]` on all hosts; exempt/junk buckets populated correctly.
`pytest tests/ops/test_converge_check.py` — 25 passed.

First real (non-check) run converges exactly 4 files; converge-check will
do it automatically on its next tick after merge.

## Not deployed (per dispatch rules)

No live host was modified — only `--check --diff` ran. Canonical tree
lands with this branch; convergence happens via converge-check/base
playbook runs post-merge.

## Loose ends (documented in job SSOT)

- tony-macbook's `chaba-tony-dell` checkout is stale (lacks mcp_debug,
  mcp_focus, mcp-llama, playlive-hosts.yml) — dormant wrappers point there
  but macbook's mcp_config only uses `*-ssh.sh` + allowlists, so nothing
  live breaks. converge preserves status quo.
- `mcp-debug.sh` needs `<repo>/venv/bin/python`; macbook has no venv in
  either checkout — can't be fixed by path swap alone.
- Live junk files (.bak-*, .disabled, .archive, ~) remain on hosts —
  reported as junk, never auto-deleted. Hygiene-sweep candidate.

lessons:
- ansible's `fileglob` lookup returns a comma-joined STRING unless `wantlist=True` is passed — `map('basename')` then iterates characters and every name lookup silently fails.
- `set_fact` keys cannot reference sibling keys in the same task — dependent facts need separate tasks or the template fails with "is undefined".
- `command`/`shell`/`script` modules skip under `--check` unless `check_mode: false` — drift-audit hashing must set it or check-mode runs see empty results.
- Backslash escaping through YAML folded scalar + Jinja string literal silently degraded a regex (`\\.` never matched); `[.]` character class is the reliable form for literal dots in ansible regex tests.
- `playbook_dir`-relative paths containing `..` make ansible's fileglob warn and resolve nothing — use `{{ playbook_dir | dirname }}` instead.
