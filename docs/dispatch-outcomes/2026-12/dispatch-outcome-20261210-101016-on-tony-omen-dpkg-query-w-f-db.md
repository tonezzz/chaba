# Dispatch outcome — tony-omen-purge-stale-nvidia-package-rem-250547

Card: `tony-omen-purge-stale-nvidia-package-rem-250547` (OPS-1885)
Date: 2026-12-10 · Runner: con01 → target: tony-omen (tailscale ssh + ansible become)

## What was done

Enumerated rc-state nvidia packages on tony-omen and purged them via a new
scoped Ansible playbook, `ansible/playbooks/tony-omen-nvidia-rc-purge.yml`
(hosts pinned to `tony-omen`, `--limit` asserted, gated on
`nvidia_rc_purge_approved=true` + `card_id`, denylist assert protects
`linux-modules-nvidia-595-open-7.0.0-44-generic`). Ran through
`scripts/ansible-run.sh` (become via sudo.ws + host vault — tony-omen sudo
is passworded, ansible vault is the path).

**Enumeration found 11 rc packages, not the card's 14** — the three 580-era
names (`libnvidia-compute-580`, `nvidia-dkms-580`,
`nvidia-kernel-common-580`) were already fully absent (purged during the
earlier omen-gpu-driver-mismatch work). Purged set:

- `linux-modules-nvidia-595-open-7.0.0-{27,28,29,30,31,34,38,42,43}-generic` (9)
- `nvidia-dkms-595-open` (595.99.02)
- `nvidia-persistenced` (620.70.10)

The purge list was computed at runtime from `db:Status-Status ==
'config-files'`, so installed packages could not be caught by a stale name
list. `--check --diff` resolved exactly these 11 (0 newly installed);
real run `changed=1`, apt history.log shows `Purge:` of all 11 at
10:14:54–10:15:23 +07.

## Verification (all spec items)

- `nvidia-smi`: GTX 1650, driver **595.112.07**, 2332/4096 MiB, 97% util;
  `/proc/driver/nvidia/version` NVRM 595.112.07 — clean.
- `ollama /api/ps`: `bge-m3:latest size_vram=664000265` (>0, fully
  VRAM-resident); `llama3.2:1b` also resident.
- Re-enumeration: **zero** rc-state nvidia packages remain; 27 installed
  nvidia packages intact; `linux-modules-nvidia-595-open-7.0.0-44-generic`
  still installed, and `-7.0.0-48-generic` also installed so the pending
  kernel-48 reboot keeps GPU modules.
- `dpkg --audit` clean; `apt-get check` (become) clean; no new apt/dpkg
  errors (only benign "dir not empty" warnings for orphaned depmod dirs —
  see below; dracut regenerated initrd.img-7.0.0-48 cleanly).

## Files changed (this worktree, dispatch branch — not pushed)

- `ansible/playbooks/tony-omen-nvidia-rc-purge.yml` — new scoped playbook
  (idempotent; re-run without the approved var = read-only preflight).
- `docs/ssot/jobs/infrastructure/2026-12-10-omen-nvidia-rc-purge.yml` —
  job trail: enumeration, apply, verify, rollback, lessons.

## Follow-ups filed

- **OPS-2159** `tony-omen-dead-kernel-modules-dir-cruft` (backlog, low):
  orphaned depmod metadata dirs `/lib/modules/7.0.0-{27..43}-generic` —
  no package owns them (`dpkg -S` empty), ~11 `modules.*` files each, no
  `.ko`. Found via the purge's "directory not empty" warnings.
- Noted, not carded: omen has 92 pending upgrades + reboot-required for
  kernel 7.0.0-48 (pre-existing unattended-upgrade state, normal flow).

## How to verify

```
ssh tony-omen 'nvidia-smi; curl -s localhost:11434/api/ps'
ssh tony-omen "dpkg-query -W -f='\${db:Status-Status} \${Package}\\n' | grep -i nvidia | grep -v ^installed"   # expect empty
cd ansible && ../scripts/ansible-run.sh playbooks/tony-omen-nvidia-rc-purge.yml --limit tony-omen   # preflight, changed=0
```

lessons:
- ansible `command`/`shell` tasks are SKIPPED under `--check` unless `check_mode: false` — a check-mode plan run silently sees empty registered vars.
- tony-omen sudo needs a password; privileged ops go through ansible become (sudo.ws via group_vars/sudo_rs + host_vars vault) from any controller with `~/.config/secrets/ansible-vault-password`.
- Card package lists go stale: 3 of the 14 spec'd rc packages were already purged — always re-enumerate `db:Status-Status` and compute the apply list at runtime.
- `apt purge` of rc `linux-modules-nvidia-*` warns "directory /lib/modules/<kver> not empty" — those are orphaned depmod dirs owned by no package (carded OPS-2159), harmless.
