# Dispatch outcome — ansible-coverage-gaps-restic-secrets-jobs

**Branch:** `dispatch/20261212-200533-three-gaps-found-live-during-s`
**Commit:** `374b55ba367` (20 files, +519/-27)
**Card:** ansible-coverage-gaps-restic-secrets-jobs (no `pipeline:` field — no card-pipeline run needed)

## What changed

### GAP1 — restic binary provisioning (`ansible/roles/fleet-restic`)
- `defaults/main.yml`: `restic_version: "0.20.0"` + `restic_release_sha256` map for `linux_amd64`, `linux_arm64`, `darwin_amd64`, `darwin_arm64` (checksums pulled from the v0.20.0 GitHub `SHA256SUMS`).
- `tasks/main.yml`: after the existing preflight, a new apply-gated block (`restic_apply` + restic missing + not check_mode) resolves `ansible_system`/`architecture` to the release asset platform (`system_arch` map), asserts a pinned platform, `get_url`s `restic_<ver>_<plat>.bz2` with `checksum: sha256:...`, decompresses and installs to `~/.local/bin/restic`, then `stat`+assert on executable. No sudo. Fail messages on the pre-existing rclone/env checks now point at secrets-converge/fleet-restic first.

### GAP2 — secrets distribution (`ansible/roles/secrets` + inventory)
- `defaults/main.yml`: documented new optional slot keys — `dest` (absolute path under remote home, for tool dirs), `src_host`+`src_path`+`fetch_mode` (`bootstrap` = copy only while dest missing; `mirror` = copy every converge), `fetch_missing_ok`.
- `tasks/main.yml`: validation assert for new keys (path regex allows leading `.` for `.config/...`); stat/copy/slurp all use `item.dest | default(secrets_dir ~ '/' ~ item.name)`; new src-fetch block (slurp on `delegate_to: src_host`, `no_log`, `failed_when: false`); a names-only fetch-failure report; fetched content merges into the consumer-restart results. Vault-backed values still win — src fetch only runs for slots with no vault/config backing.
- Inventory declarations:
  - `idc02`, `idc03`, `con01`: `rclone.conf` slot → `dest: ~/.config/rclone/rclone.conf`, fetched (`fetch_mode: bootstrap`) from `tony-dell:~/.config/rclone/rclone.conf` (the canonical live copy).
  - `con01`: `restic-fleet.env` slot declared with `rotating_vars: [RESTIC_REPOSITORY, RESTIC_PASSWORD]` — the hand-made live file becomes converge-managed.
  - `idc02`, `idc03`: `restic-fleet.env` marked live-authoritative via `rotating_vars` so a stale vault seed can't revert the `rclone:gdrive:` repo URL.
  - `tony-dell`: `rclone.conf` slot declared audit-only (no src) so the canonical copy itself is inventoried.
  - `secrets-config.yml` for idc02/idc03/con01 gained the `RESTIC_REPOSITORY` rclone-remote lines.
- `scripts/ops/secrets-slot-audit.py`: reports `DEST-MISSING`/`DEST-MODE` for `dest` slots.

### GAP3 — jobs-units install path
- Verified `ansible/playbooks/jobs-units-converge.yml` (OPS-2079) already copies committed `systemd/generated/<host>/` manifests to `~/.config/systemd/user`, daemon-reloads, apply-gates enable+start of `.timer`s, and is already in the `converge-check.py` CONVERGES matrix for all 7 `jobs_host` members — no wiring change needed.
- Deprecated `render-jobs.py --install` in: `docs/ssot/infrastructure/ssot.jobs.yml` header, `scripts/render-jobs.py` docstring, `docs/kb/new-host-onboarding.md`, `ansible/README.md`.
- `scripts/ops/converge-check.py`: added the six `restic_backup` fleet-restic playbook pairs (per-host apply vars).

## Verification done in-worktree
- `python3 -m py_compile` on edited scripts; YAML parse of all edited ansible/host_vars files; `ssot-validate-all.mjs` passed; `render-jobs.py` validate printed "OK 471 jobs, 8 hosts".
- ansible CLI is not on PATH in this dispatch environment, so no live `--check --diff` run was possible here; the converge pairs are registered so the next `converge-check.py` run exercises them.

## How to verify on a real host
1. `ansible-playbook ansible/playbooks/fleet-restic.yml --check --diff --limit <fresh-host>` → should report restic install tasks as changed; apply with `-e restic_apply=true` (see playbook header for the exact var).
2. `ansible-playbook ansible/playbooks/secrets-converge.yml --check --diff --limit con01` → rclone.conf + restic-fleet.env show as converge targets; live-only drift is reported by `scripts/ops/secrets-slot-audit.py`.
3. `python3 scripts/ops/converge-check.py` → fleet-restic pairs now in matrix; jobs-units pairs already present.

## Known caveats
- Hosts with an existing older restic (e.g. con01's hand-installed 0.18.0) will NOT be upgraded — install only fires when preflight reports MISSING, matching the card spec.
- rclone.conf fetch is `bootstrap` mode: once seeded it becomes vault/config-managed; vault seeding remains the durable path per secrets policy.

lessons:
- ansible binary is not on PATH in devin-dispatch worktrees — validate ansible changes with YAML parse + py_compile, register converge-check pairs, and defer live --check to the next converge run.
- secrets_slots `name` must stay secrets_dir-relative even when `dest` points elsewhere; audit/undeclared-file scans key off `name`.
- tony-dell is the canonical rclone.conf source — declaring it as an audit-only slot keeps the canonical copy inventoried.
- con01's hand-made restic-fleet.env needed `rotating_vars` to protect RESTIC_REPOSITORY/RESTIC_PASSWORD from vault overwrite drift.
