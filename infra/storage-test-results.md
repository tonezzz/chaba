# Storage check: Ansible vs scripts — test results

Controller: idc02 (100.123.163.11). Date: 2026-11-23.
Read-only: ansible `disk-headroom.yml` audit + `disk-trend-watch.py` probe (no card writes).

## Methods
- Ansible: `ansible/playbooks/disk-headroom.yml` — one df probe per host (parallel), evaluates every real mount against (a) flat CRIT 90%, (b) SSOT `max_root_disk_percent` on `/`, (c) 15 GiB absolute floor on `/`.
- Script: `scripts/ada/disk-trend-watch.py` probe — flat CRIT 90% on any real mount (no per-host threshold, no absolute floor). Trend/slope not exercised (instantaneous only).

## Results

| Host | / pct | / avail GiB | SSOT max_root | Script verdict | Ansible verdict | Match? |
|------|-------|-------------|---------------|----------------|-----------------|--------|
| con01 | 52 | 140.5 | (default 90) | ok | ok (3 mounts) | yes |
| idc02 | 45 | 160.1 | (default 90) | ok | ok (3 mounts) | yes |
| idc03 | 90 | 31.2 | (default 90) | CRIT / | CRIT: / | yes |
| mn01 | 32 | 150.7 | 85 | ok | ok (2 mounts) | yes |
| tony-dell | 88 | 25.8 | 85 | ok | warn: / | **no** (ansible extra) |
| tony-omen | 47 | 51.7 | 85 | ok | ok (4 mounts) | yes |
| tony-macbook | offline | - | 90 | unreachable | unreachable (offline_ok) | yes |

15 GiB floor: no host currently below 15 GiB free on `/`.

## Findings
- Parity on flat 90% rule: identical (idc03 `/` 90% flagged by both).
- Coverage gap confirmed: `tony-dell` `/` at 88% is below disk-trend's flat 90 crit but above its SSOT-declared `max_root_disk_percent` of 85. Only Ansible enforces the declared per-host threshold; `audit-hosts.py` declares it but never checks it, and `disk-trend-watch.py` uses a flat 90. Ansible surfaces this as a `warn`.
- `tony-omen` `/home` at 79% is below both 90 and its declared 85? Actually declared 85 applies to `/` only (47%), so ok. Flat 90 would also ignore 79.
- Offline hosts (tony-macbook) handled as unreachable by both; Ansible records `offline_ok` flag from SSOT.
- Controller-specific: running from idc02, ansible's SSH to idc02's own Tailscale IP failed (publickey). A local-connection override (`ansible_connection: local`) was used to capture idc02; in a normal fleet run from tony-dell/tony-macbook this is not needed.

## Verdict
Ansible `disk-headroom.yml` is the better *instantaneous declarative guard*: it enforces the SSOT per-host `max_root_disk_percent` + 15 GiB floor that the scripts declare but do not check. The script (`disk-trend-watch.py`) keeps the trend/slope/card/push lifecycle that Ansible cannot do (stateless). They are complementary.
