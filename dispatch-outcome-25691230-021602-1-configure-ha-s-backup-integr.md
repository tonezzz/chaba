# Dispatch outcome — michael-ha-offdevice-backup

Card: `michael-ha-offdevice-backup` · Session: 25691230-021602-1 · Host work: michael-ha (HAOS 18.5, Pi5) + tony-dell

## What changed

**Live infra (already applied, verified):**
- New podman quadlet `michael-ha-backup-smb.service` on tony-dell (user scope): dockurr/samba:4.23, share `michael-ha-backups` → `/dell-backup/michael-ha`, published tailnet-only `100.68.142.13:445`. Secrets in `~/.config/secrets/michael-ha-backup-smb.env`.
- michael-ha supervisor mount `dell_backup` (cifs, usage=backup) active + `default_backup_mount=dell_backup`.
- HA backup config (WS `backup/config/update`): `agent_ids=[hassio.local, hassio.dell_backup]`, include_all_addons + database + ssl folder, password encryption (`HA_BACKUP_PASSWORD` in `~/.config/secrets/ha-michael-backup-password.env`), schedule weekly **Sun 04:30 Asia/Bangkok** (next 2027-01-03), per-agent retention local=1 / dell_backup=4.
- Host perm fix: `chmod o+rwx /dell-backup/michael-ha` — rootless-podman subuid was getting EACCES on CIFS writes (`upload_failed`).

**Verified live:**
- Backup `21bdc1e7` (2026-12-30 02:46 +07, 1,144,145,920 B): recorded under BOTH agents, `failed_agent_ids=[]`, file confirmed at `/dell-backup/michael-ha/automatic_backup_2026_12_2_2026-12-30_02.46_43325002.tar`.
- `backup/can_decrypt_on_download` → success for `ce88dbfb` (hassio.local) and `21bdc1e7` (**hassio.dell_backup** — proves the off-device copy decrypts with the password).
- Outer tar structure verified on-host: 16 members (homeassistant + 12 addons + ssl + supervisor + backup.json, `protected:true`).
- Per-agent retention confirmed working: prior local backup auto-deleted when the newer one landed (local keeps 1).

**Repo (committed on dispatch branch `dispatch/25691230-021602-1-configure-ha-s-backup-integr`, NOT pushed):**
- `stacks/tony-dell/michael-ha-backup-smb/michael-ha-backup-smb.container` (new quadlet)
- `docs/ssot/jobs/home-assistant/2026-12-30-michael-ha-offdevice-backup.yml` (runbook: architecture, restore recipe, SD-wear decision, lessons)
- `docs/ssot/infrastructure/ssot.home-assistant.michael.yml` (backup: section — dual-agent pipeline)
- Earlier session edits already in-tree: `ssot.secrets.yml` (2 new secret entries), `ssot.audit.hosts.yml` (expected service)

**Follow-up card filed:** `michael-ha-usb-ssd-boot-spare-sd` (HOM-3690, backlog, `ansible: na`, `spec_verified: 2026-12-30`) — physical site visit for USB SSD boot + spare flashed SD; UPS assessed as not-indicated (49d+ uptime, no undervoltage/mmc errors).

## How to verify
- `ls -la /dell-backup/michael-ha/` on tony-dell → weekly `automatic_backup_*.tar` files accumulating (retention 4).
- `systemctl --user status michael-ha-backup-smb.service` on tony-dell → active, listening `100.68.142.13:445`.
- On michael-ha: `ssh root@michael-ha 'ha mounts info'` → dell_backup active; `ha backups` → newest automatic backup with both agents.
- Restore recipe: `docs/ssot/jobs/home-assistant/2026-12-30-michael-ha-offdevice-backup.yml` §restore_recipe.

## Notes / caveats
- A real restore was NOT performed (destructive, restarts HA) — integrity was proven via `can_decrypt_on_download` on both agents instead; spec allowed "or at least a backup integrity check".
- Old unencrypted Nov-10 tar (982MB) still sits on the share — kept as an extra recovery point; delete whenever convenient.
- `cloud.cloud` (Nabu Casa) agent exists but is NOT enabled — optional second off-site copy, Tony's privacy call (noted in job doc).
- If the share is down at backup time the remote copy fails but the local copy still lands (per-agent failure isolation observed on 036083db).

spec_coverage:
  - item: "Configure HA backup integration with off-device target (network share on tony-dell/idc03 or gdrive)"
    status: done
    note: "CIFS share on tony-dell live; backup 21bdc1e7 confirmed on /dell-backup/michael-ha via agent hassio.dell_backup"
  - item: "and a schedule (e.g. weekly + before upgrades)"
    status: done
    note: "Weekly Sun 04:30 +07 automatic_backups_configured=true, next 2027-01-03; pre-upgrade manual recipe (generate_with_automatic_settings / ha backups new) documented in job doc + SSOT"
  - item: "Do one documented restore test (or at least a backup integrity check) and record the recipe"
    status: done
    note: "Integrity check path taken: can_decrypt_on_download OK on local AND remote agents + tar structure verified; full restore recipe recorded (not executed — destructive)"
  - item: "Decide on SD wear mitigation: USB SSD boot and/or spare flashed SD; add UPS if power unreliable"
    status: done
    note: "Decision recorded in job doc sd_wear_decision (keep SD now; USB SSD + spare SD → site-visit card HOM-3690; UPS not indicated); physical work itself is carded, not done remotely"

lessons:
  - "default_backup_mount does NOT redirect hassio.local output — agent_ids must include the mount agent (hassio.dell_backup) or backups stay on the SD."
  - "Rootless podman + dockur/samba: in-container samba uid = host subuid → share dir needs o+w or CIFS writes EACCES while mount looks healthy; verify with podman exec smbclient put."
  - "HA encrypted backup outer .tar is plaintext (backup.json readable, inner members ciphertext) — tar tzf members fails by design; use backup/can_decrypt_on_download to verify."
  - "backup/config/update agents.<id>.retention.copies gives per-agent retention — used local=1 / mount=4 to keep one fast local copy without filling the SD."
  - "can_decrypt_on_download requires {backup_id, agent_id, password} — the password arg is the HA_BACKUP_PASSWORD, not the login token."
