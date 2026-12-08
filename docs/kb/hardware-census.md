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

## History / trending

Each run appends **one compact JSON line per drive** to
`~/var/chaba/health/hw-census-trend.jsonl` on `tony-dell` (canonical —
the playbook delegates the append there regardless of which checkout
runs it; same dir as `disk-trend.jsonl`). Record fields: `ts, epoch,
host, dev, model, tran, size_gb, overall, health, flags,
power_on_hours, reallocated, pending, crc, temp_c, pct_used,
media_errors`.

Query examples:

```bash
# drive health over time
ssh tony-dell 'grep tony-omen ~/var/chaba/health/hw-census-trend.jsonl'
# NVMe wear progression
ssh tony-dell "grep pct_used ~/var/chaba/health/hw-census-trend.jsonl | tail"
# reallocated-sector emergence (the number that matters)
ssh tony-dell "grep -v '\"reallocated\": null' ~/var/chaba/health/hw-census-trend.jsonl"
```

Override: `-e census_trend_host=<host>` or env `HW_CENSUS_TREND_HISTORY`;
disable with `-e census_trend_feed=false`. No pruning yet — ~15 lines
per run, ≈800KB/yr at weekly cadence.

## Alerting — hw-census-watch.py

`scripts/ada/hw-census-watch.py` turns the trend feed into kanban cards
(`hw-auto-<host>-<dev>.yml`, `column: review`) + board_notify push,
mirroring `disk-trend-watch.py`. It rides the `kanban-sync.timer` tick
(idc03) and fetches the jsonl from `tony-dell` over ssh each run.

What it adds over the playbook's instant grade:

- **Decay deltas** — `reallocated`/`pending`/`media_errors` growing
  vs the earliest sample in the 45d window → crit (active decay),
  even when the instant grade is only warn.
- **Wear slope** — NVMe `pct_used` +10pts over window (floor 70%) → warn.
- **Sustained temp** — last 3 samples all ≥60C, or latest ≥75C → warn.
  Instant 55–64C spikes stay report-only (probe temps are load-spiky).
- Auto-close on recovery; drives absent from the latest run close only
  when their host still reported (flap guard). `unknown` health
  (QEMU/Apple/no-SMART) is never carded.

```bash
python3 scripts/ada/hw-census-watch.py --report      # table, no writes
python3 scripts/ada/hw-census-watch.py --selftest    # fixture end-to-end
python3 scripts/ada/hw-census-watch.py --history F   # local jsonl
```

Env: `HW_CENSUS_TREND_HOST`, `HW_CENSUS_TREND_PATH`,
`HW_CENSUS_WINDOW_D` (45), `HW_CENSUS_TEMP_SUSTAIN_C` (60),
`HW_CENSUS_TEMP_HOT_C` (75), `HW_CENSUS_NOTIFY_CHANNELS` (ha,yomi).

## Limits / gotchas

- **Point-in-time artifacts + append-only trend** — per-run JSONs are
  gitignored; the durable series is `hw-census-trend.jsonl` on tony-dell
  (see History / trending). Distilled fleet state lives in
  `docs/ssot/infrastructure/ssot.hardware.yml` §Fleet Drive Health.
- USB docks without SAT passthrough → `unknown`; try a different
  adapter/cable before condemning the drive.
- NVMe `power_on_hours` from `nvme smart-log` can read oddly low on some
  firmwares — treat as approximate.
- The probe never writes to hosts; it cannot fix anything. Mutating
  follow-ups (wdparm head-parking, smartd entries, reformat) are separate
  governed ansible runs.
