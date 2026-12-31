# Fleet Network Benchmark Baseline (2026-12-31)

- **as_of:** `2026-12-31` (`10:02–14:24 +07:00`)
- **scope:** Home LAN 4-host wired Gigabit fleet (`tony-dell`, `tony-omen`, `tony-macbook`, `mn01`), remote/IDC/cloud VPS (`idc03`, `idc02`, `con01`), remote macOS (`kk-mac`), and Tailscale mesh
- **volatility:** baseline snapshot (re-run refresh commands below for live state)
- **owner:** `tony`
- **canonical_refs:**
  - `scripts/ops/net-cable-bench.py` (`ops.net_cable_bench` in `docs/ssot/infrastructure/ssot.tools.yml`)
  - `scripts/ops/net-bench-report.py`
  - `ansible/playbooks/network-speed-bench.yml`
  - `ansible/playbooks/tony-omen-net-pref.yml` + `ansible/files/tony-omen/ecmp-up`
  - `ansible/playbooks/iperf3-lan-ufw.yml`
  - `docs/ssot/infrastructure/ssot.tony-omen-multi-wan.yml`
  - `docs/ssot/infrastructure/ssot.security.{tony-dell,tony-omen,mn01}.yml`
  - Cards: `SYS-3649` (`network-cable-speed-bench-tool`), `OPS-3700` (`network-cable-speed-bench-tool-spec-gap`)
  - Fix commits: `6fb003a1126` (`wan_speed()` spacing/`-4` + `tony-omen-net-pref.yml`), `575221b5b07` (`iface_addr4()` home-CIDR preference + `--connect-timeout 10`)

---

## 1. Home LAN Wired Fleet — L1, Routing Guard & WAN (4/4 `PASS`)

All four hosts link at **1000 Mb/s Full Duplex** with **`+0` NIC errors**, **0 flaps in 24h**, **0% packet loss**, and wired winning both IPv4 and IPv6 default routes.

| Host | Wired NIC (src IP) | Link / Flaps / Errs | `v4 / v6` Guard | GW Ping (`192.168.2.1`) | TS RTT (from dell) | WAN DL Avg (x3) | WAN UL Avg (x2) | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `mn01` | `enp1s0` (`192.168.2.74`) | `1000M Full`, `0` / `+0` | PASS / PASS (`m100 < m600`) | `0.63 ms` (0% loss) | `1 ms` direct | `757.4 Mbps` (`756/774/742`) | `401.8 Mbps` (`397/407`) | **PASS** |
| `tony-macbook` | `enx6c1ff7d34427` (`192.168.2.78`) | `1000M Full`, `0` / `+0` | PASS / PASS (`m20 / m100`) | `0.53 ms` (0% loss) | `<1 ms` direct | `747.2 Mbps` (`698/726/818`) | `418.2 Mbps` (`407/429`) | **PASS** |
| `tony-dell` | `enp0s31f6` (`192.168.2.67`) | `1000M Full`, `0` / `+0` | PASS / PASS (`m100`) | `0.52 ms` (0% loss) | local | `744.7 Mbps` (`730/720/784`) | `476.9 Mbps` (`462/492`) | **PASS** |
| `tony-omen` | `eno1` (`192.168.2.86`) | `1000M Full`, `0` / `+0` | PASS / PASS (`m10 / m100`) | `0.53 ms` (0% loss) | `1 ms` direct | `735.8 Mbps` (`646/777/785`) | `446.0 Mbps` (`477/415`) | **PASS** |

- **Note on prior historical counters:** `mn01` (`enp1s0`) carried pre-existing historical counters (`tx_errors: 2380`, `align_errors: 82`, `tx_dropped: 5900`) and `tony-dell` (`enp0s31f6`) carried `rx_crc_errors: 2`, `rx_missed_errors: 1104`, `tx_dropped: 270` from before today's clean links. Every counter remained **`+0`** under full-Gigabit stress testing.
- **Note on Ansible playbook:** `network-speed-bench.yml --mode lan --limit tony-dell:tony-omen:tony-macbook` returned `PASS 3 / WARN 0 / FAIL 0`.

---

## 2. Home LAN 6-Pair Full-Gigabit `iperf3` Mesh (TCP `5201`, 5s each direction)

Enabled via `ansible/playbooks/iperf3-lan-ufw.yml` (`iperf3` installed on `tony-macbook`; UFW allows `5201/tcp` strictly from `192.168.2.0/24` on `tony-dell`, `tony-omen`, `mn01`; no persistent daemon; idempotency verified `drift=no / changed=0` on all 4 hosts).

| Pair (`A` ↔ `B`) | `A → B` Send / Recv | Retr (`A → B`) | `B → A` Send / Recv | Retr (`B → A`) |
| --- | --- | --- | --- | --- |
| `tony-dell` ↔ `tony-omen` | `938.5 / 932.1 Mbps` | `0` | `923.8 / 917.8 Mbps` | `1` |
| `tony-dell` ↔ `tony-macbook` | `937.9 / 931.5 Mbps` | `0` | `945.6 / 939.8 Mbps` | `0` |
| `tony-dell` ↔ `mn01` | `936.6 / 932.4 Mbps` | `0` | `945.2 / 939.7 Mbps` | `0` |
| `tony-omen` ↔ `tony-macbook` | `904.6 / 900.1 Mbps` | `0` | `902.9 / 898.3 Mbps` | `69` |
| `tony-omen` ↔ `mn01` | `944.7 / 940.1 Mbps` | `0` | `942.4 / 936.8 Mbps` | `0` |
| `tony-macbook` ↔ `mn01` | `940.0 / 936.2 Mbps` | `0` | `945.5 / 940.3 Mbps` | `0` |

**Post-test NIC error deltas (~7 GB transferred across all 4 wired interfaces):**
- `tony-dell` (`enp0s31f6`): **ALL `+0`**
- `tony-omen` (`eno1`): **ALL `+0`**
- `tony-macbook` (`enx6c1ff7d34427`): **ALL `+0`**
- `mn01` (`enp1s0`): **ALL `+0`**

All 6 pairs saturate **898–946 Mbps** (near theoretical TCP-over-GbE maximum of ~941 Mbps payload) with zero PHY/CRC/drop errors.

---

## 3. Remote / IDC / Cloud / macOS Hosts & Tailscale Tunnel Throughput

Tailscale mesh status at `10:01`: **9/9 online peers direct UDP, zero DERP relays.**

| Host | Location / NIC | Errors | `v4 / v6` | GW Ping | TS RTT (from dell) | WAN DL Avg | WAN UL Avg | TS TX (`dell→rem`) | TS RX (`rem→dell`) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `idc03` | Bangkok IDC VPS (`eth0`) | `+0` | v4 only | `0.42 ms` (0% loss) | `6 ms` direct v4 | `306.9 Mbps` | `326.6 Mbps` | **`334.8 Mbps`** | **`340.7 Mbps`** |
| `idc02` | Remote IDC VPS (`eth0`) | `+0` | v4 only | `6.75 ms` (`max 19.6`, `mdev 5.42`) | `19 ms` direct v4 | `214.2 Mbps` | `312.9 Mbps` | **`271.2 Mbps`** | **`312.6 Mbps`** |
| `con01` | Contabo EU VPS (`eth0`) | `+0` | v4 + v6 | *ICMP blocked* | `203 ms` direct v6 | `384.1 Mbps` | `323.4 Mbps` | **`68.0 Mbps`** | **`42.2 Mbps`** |
| `kk-mac` | Remote macOS Wi-Fi (`en1`) | `0` | v4 + v6 | `3.21 ms` (0% loss) | `21 ms` direct v6 | `540.1 Mbps` | `425.5 Mbps` | *offline/asleep at 14:24* | *offline/asleep at 14:24* |

Other online Tailscale peers (RTT only, no shell benchmark):
- `michael-ha`: `11 ms` direct UDP
- `chaba-phone`: `104 ms` direct UDP (LAN Wi-Fi power-save)
- `idc01`: disabled / offline (70d+)

---

## 4. Verified Weakpoints & Architectural Guidance

1. **`con01` Tailscale single-stream throughput (`68 / 42 Mbps`):** Even though `con01`'s local EU uplink is strong (`384 DL / 323 UL Mbps`), its **203 ms RTT** from Bangkok caps single-stream TCP inside Tailscale to `42–68 Mbps`. Avoid large single-stream transfers or chatty sequential RPCs between home and `con01`.
2. **`idc02` weakest server uplink & jitter:** Lowest WAN download (`214.2 Mbps`), jittery gateway (`6.75 ms` avg / `19.6 ms` max / `5.42 ms` mdev), and slightly lower Tailscale TX (`271.2 Mbps`) vs. `idc03` (`334.8 Mbps`). Zero guest NIC errors → provider/hypervisor-side. Prefer **`idc03`** (`6 ms`, `0.42 ms` gw, `335/341 Mbps` Tailscale) for latency-sensitive or heavy-download workloads.
3. **`idc02` & `idc03` IPv4-only:** Both hold direct IPv4 Tailscale paths cleanly, but have no IPv6 fallback path.
4. **Home LAN — zero weakpoints:** All 4 wired hosts saturate Gigabit (`898–946 Mbps` LAN, `736–757 Mbps` WAN DL) with `+0` errors and wired winning both IPv4 & IPv6.
   - Minor note: `tony-omen ↔ tony-macbook` had `69` retransmits on the reverse run (`902.9 Mbps` vs `938–945 Mbps` elsewhere) — likely brief CPU/USB scheduling contention on `r8152` USB adapter or `tony-omen` load, zero NIC errors.

### Minor Open Follow-Ups
- `tony-omen` `eno1` still holds legacy secondary IP `192.168.1.86/24` (harmless now that `net-cable-bench.py` prefers `192.168.2.0/24`).
- `net-cable-bench.py` flags `con01`'s ICMP-blocked gateway (`00:c0:1d:c0:ff:ee`) as `ping.gw FAIL` — add a VPS/no-gw-ping flag if `net-cable-bench` is extended to cloud hosts.
- Phase 3 of `OPS-3700` (`network-cable-speed-bench-tool-spec-gap`): fold zero-bandwidth L1 speed + error delta + wired-beats-Wi-Fi metric check into `ansible/playbooks/network-drift-audit.yml` and surface latest JSON in `sysdiag`.

---

## 5. Refresh Commands

```bash
# Single host (L1 + routing + pings + Cloudflare WAN)
python3 ~/CascadeProjects/chaba/scripts/ops/net-cable-bench.py --host <host> --mode wan

# Fleet playbook (read-only, --limit scoped)
~/CascadeProjects/chaba/scripts/ansible-run.sh playbooks/network-speed-bench.yml \
  --limit tony-dell:tony-omen:tony-macbook:mn01 -e network_speed_bench_mode=lan

# Drift-check LAN-only iperf3 UFW rule
~/CascadeProjects/chaba/scripts/ansible-run.sh playbooks/iperf3-lan-ufw.yml \
  --check --diff --limit tony-dell:tony-omen:tony-macbook:mn01

# Drift-check tony-omen wired-over-Wi-Fi route preference
~/CascadeProjects/chaba/scripts/ansible-run.sh playbooks/tony-omen-net-pref.yml \
  --check --diff --limit tony-omen
```
