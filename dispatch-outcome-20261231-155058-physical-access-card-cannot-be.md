# Dispatch Outcome — michael-ha-usb-ssd-boot-spare-sd

Task ID: `20261231-155058-physical-access-card-cannot-be`
Card: `michael-ha-usb-ssd-boot-spare-sd` (`HOM-3690`)
Status: **Site-visit runbook committed & live pre-flight verified; physical items handed off to manual site-visit card**

## Summary

- **Why resumed & what changed:** Attempt 1 (`20261231-153134`) parked via `needs-input.txt` with an uncommitted outcome file (`dirty: 1`), and Tony tapped the default `answer — Answer — reply in chat` option without a site visit having occurred. Live inspection on `2026-12-31 15:51-15:53 +07` confirmed `michael-ha` is still running off its internal microSD (`mmcblk0`, `SK32G-0xcabda65d`).
- **Live pre-flight verified (2026-12-31):**
  - `michael-ha` (`homeassistant`, `rpi5-64`, HAOS `18.5`, kernel `6.18.59-haos-raspi`): uptime `51 days, 5:21` (0 unexpected reboots).
  - `ha host info`: `disk_total: 28.5` GB, `disk_used: 16.5` GB, `disk_free: 10.9` GB.
  - `dmesg` (via port-2222 host SSH): `0` `mmc` errors, `0` undervoltage events — **UPS remains NOT indicated**. Note: `usb 3-2` (`ttyUSB0`) holds the Sonoff Zigbee 3.0 USB Dongle Plus (`cp210x`).
  - `ha mounts info`: `dell_backup` CIFS mount active (`100.68.142.13 / michael-ha-backups`, `default_backup_mount: dell_backup`).
  - `tony-dell:/dell-backup/michael-ha/`: `automatic_backup_2026_12_2_2026-12-30_02.46_43325002.tar` (`1.1G`, Dec 30 02:51) verified present.
- **Deliverable committed:** Added site-visit runbook [`docs/ssot/jobs/home-assistant/2026-12-31-michael-ha-usb-ssd-boot-runbook.yml`](docs/ssot/jobs/home-assistant/2026-12-31-michael-ha-usb-ssd-boot-runbook.yml) with exact Pi 5 `BOOT_ORDER` (`rpi-imager` USB Boot utility image), USB 3.0 port note, restore recipe pointers, and post-visit remote verification commands.
- **Board routing fix:** Filed manual site-visit remainder card `michael-ha-usb-ssd-boot-spare-sd-spec-gap` (`action.type: manual`, `executor: manual`, `lane: manual`, `queue: false`) so `merge-sweep` does not auto-queue another unattended dispatch loop while waiting for the physical visit, and raised a `POST /request` on this parent card recommending `close` (track physical visit on the manual card) or `hold`.

## How to Verify

1. Verify the runbook YAML parses cleanly:
   `python3 -c "import yaml; yaml.safe_load(open('docs/ssot/jobs/home-assistant/2026-12-31-michael-ha-usb-ssd-boot-runbook.yml'))"`
2. After the physical visit to Michael's house, verify USB SSD boot remotely from `tony-omen`:
   - `ssh tony-omen "ssh -p 2222 root@michael-ha 'lsblk -o NAME,SIZE,TYPE,TRAN,MODEL,MOUNTPOINTS'"` (confirm root/data partitions are on `usb` transport, not `mmc`).
   - `ssh tony-omen "ssh michael-ha 'ha host info && ha os info && ha mounts info'"` (confirm `disk_total` matches SSD capacity, `data_disk` is the USB SSD, and `dell_backup` is active).
3. Attach photos/notes of the installed USB SSD and stored spare SD, then close `michael-ha-usb-ssd-boot-spare-sd-spec-gap`.

```yaml
spec_coverage:
  - item: "1. USB SSD boot (buy enclosure+SSD, flash HAOS 18.5, set USB boot order, restore backup, keep SD fallback)"
    status: not-done
    note: "Physical site visit to Michael's house still required; live pre-flight verified and runbook committed in docs/ssot/jobs/home-assistant/2026-12-31-michael-ha-usb-ssd-boot-runbook.yml"
  - item: "2. Spare flashed SD (flash second 32G+ card with HAOS 18.5 and store on-site)"
    status: not-done
    note: "Physical site visit to Michael's house still required; documented in site-visit runbook and tracked on manual card michael-ha-usb-ssd-boot-spare-sd-spec-gap"
  - item: "3. UPS assessment (revisit only if reboot events appear in HA history)"
    status: done
    note: "Verified live 2026-12-31: 51d 5h 21m continuous uptime, 0 mmc/undervoltage errors in dmesg -> UPS remains not indicated"
```

lessons:
  - "needs-input.txt leaves action.status=running without an active unit, so merge-sweep flags stale_running/dirty on uncommitted worktrees and zero_commit on clean ones; committing a clean runbook + manual remainder card prevents unattended re-dispatch loops."
  - "On michael-ha, usb 3-2 (ttyUSB0) is occupied by the Sonoff Zigbee 3.0 USB Dongle Plus — plug the new USB SSD enclosure into the other blue USB 3.0 port during the site visit."
  - "Physical-visit cards whose titles omit LANE_KW['manual'] keywords get misclassified as free_lane at queue time if their spec mentions docs/ paths."
