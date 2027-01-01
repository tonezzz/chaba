# Dispatch Outcome — michael-ha-usb-ssd-boot-spare-sd

Task ID: `20261231-153134-physical-access-card-cannot-be`
Card: `michael-ha-usb-ssd-boot-spare-sd` (HOM-3690)
Status: **Blocked on physical site visit** (`$TASK_DIR/needs-input.txt` written; no code/config changes committed)

## Summary of Findings (Live Pre-Flight Check, 2026-12-31)

- **Physical hardware blocker confirmed:** Purchasing the SATA/NVMe-USB enclosure + SSD, flashing HAOS 18.5 with `rpi-imager`, setting Pi 5 bootloader USB boot order, physically swapping/attaching media, flashing/storing a spare 32G+ SD on-site, and attaching photos cannot be executed remotely.
- **Live `michael-ha` health verified (via `tony-dell` -> `michael-ha`):**
  - `ha host info`: HAOS 18.5 (`rpi5-64`), `disk_total: 28.5` GB, `disk_used: 16.5` GB, `disk_free: 10.9` GB.
  - `ha os info`: `boot: A` (`18.5`), `data_disk: SK32G-0xcabda65d`.
  - `uptime`: `51 days, 5:03` (0 unexpected reboots; no undervoltage/mmc/ext4 errors in recent logs) — confirms UPS remains **not indicated**.
  - `ha mounts info`: `dell_backup` CIFS mount active (`100.68.142.13` / `michael-ha-backups`).
- **Off-device backup verified on `tony-dell`:** `/dell-backup/michael-ha/automatic_backup_2026_12_2_2026-12-30_02.46_43325002.tar` (`1.1G`, 2026-12-30) is present on the share host.
- **Site-visit technical notes for Tony:**
  1. Port-22 `core_ssh` lacks `lsblk` and `rpi-eeprom-config`; port-2222 host SSH (`ssh -p 2222 -i ~/.ssh/michael-ha root@michael-ha`) provides `lsblk` (currently `mmcblk0` 29.7G only) and still lacks `rpi-eeprom-config`.
  2. Because Pi 5 factory `BOOT_ORDER=0xf461` tries SD before USB, keeping the old SD inserted as fallback requires setting USB-first boot order (`0xf14` / `0xf164`) via Raspberry Pi Imager's Pi 5 Bootloader USB Boot utility image (or boot menu) before expecting USB SSD boot with SD inserted.

## How to Verify (After Site Visit)

1. From `tony-dell`, run `ssh -p 2222 -i ~/.ssh/michael-ha root@michael-ha 'lsblk -o NAME,SIZE,TYPE,TRAN,MOUNTPOINT'` and confirm root/journal partitions are on `usb` transport (not `mmc`).
2. Run `ssh -i ~/.ssh/michael-ha root@michael-ha 'ha host info && ha os info'` and confirm `disk_total` reflects the SSD capacity and `data_disk` is the USB SSD.
3. Confirm spare 32G+ SD is flashed with HAOS 18.5 and stored on-site, and attach photos/notes to the card.

```yaml
spec_coverage:
  - item: "1. USB SSD boot (buy enclosure+SSD, flash HAOS 18.5, set USB boot order, restore backup, keep SD fallback)"
    status: not-done
    note: "Blocked on physical site visit to Michael's house; parked via needs-input.txt (pre-flight live state + backup verified)"
  - item: "2. Spare flashed SD (flash second 32G+ card with HAOS 18.5 and store on-site)"
    status: not-done
    note: "Blocked on physical site visit to Michael's house"
  - item: "3. UPS assessment (revisit only if reboot events appear)"
    status: done
    note: "Verified live 2026-12-31: 51d 5h continuous uptime, 0 undervoltage/mmc errors -> UPS remains not indicated"
```

lessons:
  - "Physical-access cards queued into unattended dispatch should park via $TASK_DIR/needs-input.txt rather than failing retries or emitting spec-gap duplicates."
  - "On michael-ha HAOS 18.5, lsblk is only available on port-2222 host SSH (not port-22 core_ssh), and rpi-eeprom-config is absent from HAOS so Pi 5 BOOT_ORDER changes need rpi-imager bootloader utility media."
