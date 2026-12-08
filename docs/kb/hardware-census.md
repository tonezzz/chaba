# Hardware Census — fleet drive health & hardware inventory

Playbook: `ansible/playbooks/hardware-census.yml` (added 2026-12-08)
Template: `ansible/playbooks/templates/hardware-census-summary.j2`
Artifacts: `reports/ansible-benchmark/hardware-census/<ts>/` (gitignored)

## What it answers

- **What hardware does each host have?** — kernel/OS/CPU model+cores/RAM,
  dmidecode chassis, full `lsblk` tree, GPU (lspci), USB devices.
- **Are the drives healthy?** — per-disk SMART (SATA/SAS through USB
  bridges) or NVMe smart-log: overall-health, power-on hours, reallocated
  / pending / uncorrectable sectors, UDMA CRC errors, temperature, NVMe
  wear %, spare, media errors.

Use it before trusting any pulled/old drive (the 2026-12 old-HDD reuse
project), for periodic fleet drive-health baselines, or whenever
"is disk X okay?" comes up — it covers every inventory host in one run.

## Run it

```bash
# from a checkout with ansible/ + scripts/ansible-run.sh (macbook, tony-dell OK)
cd ~/CascadeProjects/chaba
scripts/ansible-run.sh playbooks/hardware-census.yml --limit tony-dell   # one host
scripts/ansible-run.sh playbooks/hardware-census.yml                     # whole fleet
ansible-playbook playbooks/hardware-census.yml --check                   # bare probe OK (read-only)
```

`--limit` scopes the probe; skipped hosts show `state: skip` in summary.
become is required for smartctl/dmidecode — hosts that cannot elevate
yield `state: unreachable` (not a play failure). Self-host detection is
built in (controller probes itself via `ansible_connection=local`).

## Read the output

- `<ts>/<host>.json` — full probe: `system`, `chassis`, `block` (flat
  lsblk), `drives[]` (per-disk SMART fields + `health` + `flags`),
  `temps`, `gpus`, `usb`.
- `<ts>/summary.yml` — per-host `state` (worst drive health) + compact
  drive rows `{name, model, size_gb, tran, health, flags}`.

Drive `health` verdicts:

| level | meaning |
|---|---|
| `ok` | SMART PASSED, no defect flags |
| `warn` | reallocated sectors, UDMA CRC (cable/bridge, not media), NVMe wear ≥90%, low spare, ≥55°C |
| `crit` | SMART FAILED, pending/uncorrectable sectors, NVMe media errors, NVMe critical warning |
| `unknown` | SMART unreadable — QEMU virtio disks, Apple NAND, dumb USB bridges. Expected on VPS/macOS, investigate on real hardware |

## Baseline (first run 2026-12-08)

| host | state | notes |
|---|---|---|
| tony-dell | warn | sdb HGST 1TB USB `interface_crc_errors` (marginal cable/bridge — the `dell-backup` disk); nvme0n1 Samsung 970 EVO+ 60°C `hot` |
| tony-omen | warn | nvme0n1 Kingston NV2 1TB 63°C `hot` — DRAM-less budget SSD, runs warm under load |
| mn01 | ok | Micron_1100 SATA SSD |
| con01/idc02/idc03 | ok | QEMU virtio disks — SMART n/a by design |
| tony-macbook | ok | Apple SSD — SMART unreadable by design |

## Limits / gotchas

- **No history** — artifacts are point-in-time and gitignored. For
  trending, re-run periodically and diff `power_on_hours`,
  `reallocated_sectors`, `pct_used` across `<ts>` dirs (or promote a
  digest into `docs/ssot/infrastructure/ssot.hardware.yml` §Fleet Drive
  Health — that file is the distilled state agents should read).
- USB docks without SAT passthrough → `unknown`; try a different
  adapter/cable before condemning the drive.
- NVMe `power_on_hours` from `nvme smart-log` can read oddly low on some
  firmwares — treat as approximate.
- The probe never writes to hosts; it cannot fix anything. Mutating
  follow-ups (wdparm head-parking, smartd entries, reformat) are separate
  governed ansible runs.
