# Dispatch outcome — codify tony-dell external-drive backup (ansible gap)

Card: `codify-tony-dell-external-drive-backup-s-f9c102`
Branch: `dispatch/20261205-113427-close-the-ansible-management-g` — commit `0392c9bbfb8` (not pushed).

## What changed

- `ansible/files/tony-dell/local-bin/dell-restic-backup.sh` + `dell-restic-offsite-copy.sh` — byte-identical copies of the live `~/.local/bin/` scripts on tony-dell (md5 `ed4e6b9a…` / `b42b6eac…` verified both sides). No secrets embedded — they only reference `~/.config/secrets/restic-*.env` paths, which stay host-local per secrets rules. Schedules, repo passwords, restic flags untouched.
- `ansible/playbooks/tony-dell-base.yml`:
  - new `dell_userbin_scripts` var + "Deploy tony-owned ~/.local/bin scripts" task → `/home/tony/.local/bin`, owner/group `tony`, mode `0755`, gated on `tony_dell_base_apply`. Separate from the existing `/usr/local/bin` root-owned loop because the `dell-restic-*` user units `ExecStart=%h/.local/bin/...`.
  - new `dell_backup_mount` var + "Ensure /dell-backup fstab entry" task via `ansible.posix.mount` with `state: present` — manages only the fstab line (`UUID=88d73722-7d55-4c22-bce8-18dad157caa5 /dell-backup ext4 defaults,nofail,x-systemd.device-timeout=5 0 2`). `state: mounted` deliberately avoided: the USB drive is a supported absent-at-boot state and `mounted` would fail the play when unplugged.
  - `/etc/fstab` added to `dell_etc_targets` stat report; header comment updated.
- `docs/ssot/jobs/infrastructure/2026-12-05-tony-dell-restic-backup-codify.yml` — job trail (layout, secrets note, verification, rollback, lessons).

## Verification

- `ansible-playbook -i inventory/hosts.yml playbooks/tony-dell-base.yml --limit tony-dell -e tony_dell_base_apply=true --check --diff` run on the tony-dell controller from a synced copy of this worktree's `ansible/` + `scripts/` (repo layout mirrored under `/tmp/chaba-dispatch/`): `ok=25 changed=1 failed=0 unreachable=0`, `DRIFT-AUDIT … drift=no "in sync"`.
  - Only diff: mode `0775 → 0755` on the two new `~/.local/bin` scripts (content identical; group-write on executables not needed — this is the single expected pending change, copy-module auto-appliable by converge-check).
  - `ansible.posix.mount` fstab task: `ok`, no change — live fstab already matches.
- ansible-lint 26.11.1 (same major as CI profile) on the full `ansible/` tree: **0 failures, 470 warnings** — all warnings are the pre-existing baseline covered by `.ansible-lint` `warn_list`; the touched playbook alone shows only 2 pre-existing warnings.
- converge-check pair: `tony-dell-base.yml` remains in the `CONVERGES` safe set; both new tasks are check-mode clean. Post-merge the pair stays clean.
- Card comms posted at start and end via board-api `/comment`.

## Not done (by design)

- No live apply — dispatch scope is codify + verify; the `0755` mode tighten lands via the normal converge path (or a manual `tony_dell_base_apply=true` run).
- Backup schedules, restic repo passwords, restic flags unchanged.

## How to verify

```
cd ansible && ansible-playbook -i inventory/hosts.yml \
  playbooks/tony-dell-base.yml --limit tony-dell \
  -e tony_dell_base_apply=true --check --diff
# expect: only mode 0775->0755 on the two dell-restic scripts; DRIFT-AUDIT drift=no
```

lessons:
- `ansible/files/tony-dell/local-bin/` feeds BOTH `/usr/local/bin` (root) and `~/.local/bin` (tony) destinations — check the unit's `ExecStart` path before assuming which deploy loop a script belongs to.
- `tony-dell-base.yml` resolves `scripts/tony-dell-wan-failover.*` via `playbook_dir/../../scripts` — a partial ansible/-only copy of the repo fails that task; mirror repo layout (`ansible/` + `scripts/`) when running the playbook from a scratch dir on the controller.
- `ansible.posix.mount` with `state: present` is the right tool for fstab lines on removable media — `state: mounted` fails when the device is absent.
- mn01 has no ansible/ansible-lint; a throwaway `uv venv` + `uv pip install ansible ansible-lint` + `ansible-galaxy collection install -r ansible/requirements.yml` reproduces the CI lint locally (set `ANSIBLE_VAULT_PASSWORD_FILE` to any file — syntax-check never decrypts).
