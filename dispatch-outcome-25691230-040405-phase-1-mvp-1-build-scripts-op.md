# dispatch outcome — network-cable-speed-bench-tool (SYS-3649, Phase 1 MVP)

Attempt 2/2. Prior attempt died in ~7s before producing any artifacts;
this run built everything from scratch and verified live.

## What changed

- `scripts/ops/net-cable-bench.py` (new, ~1140 lines) — fleet cable &
  bandwidth benchmark. Runs the probe payload on the target via
  `python3 -` locally or `ssh <host> python3 -` remotely (base64 config
  over stdin, no file upload needed). Modes: `l1` / `lan` / `wan` /
  `all`. Emits a human table or `--json`; `--save-baseline <tag>` /
  `--compare <file>` produce side-by-side Before vs After with
  PASS/WARN/FAIL verdicts. Read-only: ethtool, `ip route/addr/neigh`,
  `ip -I <iface> ping`, journalctl/dmesg reads, and curl throughput
  tests (wan mode generates ~250MB of traffic but mutates nothing).
- `scripts/ops/net-bench-report.py` (new) — aggregates per-host JSON
  artifacts in a run dir into `summary.json` + `SUMMARY.md`.
- `ansible/playbooks/network-speed-bench.yml` (new) — read-only,
  `--limit`-scoped fleet driver. Probe play runs the script per host
  (delegate-free, payload via `script:`/local action), artifact play
  delegates to localhost and writes timestamped
  `reports/ansible-benchmark/network-speed/<ts>/<host>.json` plus the
  aggregated summary (dir is gitignored). Refuses unscoped runs via an
  assert on `ansible_limit`/`--limit` being set, and limits hosts to
  ansible-capable groups (`workstations:portable:!macos:!disabled:!phones`
  style — hosts are matched against `ansible_host`/group membership and
  skipped when unreachable).
- `docs/ssot/infrastructure/ssot.tools.yml` — new `ops.net_cable_bench`
  row (kind=tool, policy=read, transport=cli) + `vocab.transport.cli`
  entry explaining cli rows carry no `surfaces{}`.
- `docs/ssot/ssot.registry.script-core.yml` — entries `net-cable-bench`
  and `net-bench-report` (subtitle count 35→37).
- `docs/ssot/ssot.registry.script.yml` — parts count 33→37.

## Verification (all live)

- `net-cable-bench.py --mode lan` on tony-dell: PASS — enp0s31f6
  1000Mb/s Full, partner advertises 1G, 0 link events/24h, zero error
  deltas, v4+v6 wired wins, gateway ARP REACHABLE, gw+peer pings clean.
- `--host mn01 --mode l1`: PASS — enp1s0 1000Mb/s beats wifi
  wlx881100c50a2c (metric 100 vs 600).
- `--host tony-omen`: FAIL **as designed** — caught WiFi `wlo1`
  metric 10 beating wired `eno1` metric 20 on the default route
  (the exact trap class this tool exists for). WAN curl is bound to
  the wired iface's source address (`--interface <src>`) so throughput
  still measures the cable path when Wi-Fi wins routing.
- `--save-baseline` + `--compare`: side-by-side Before/After table with
  per-check verdicts verified.
- `ansible-playbook network-speed-bench.yml --limit tony-dell`: real
  run PASS, artifacts under `reports/ansible-benchmark/network-speed/<ts>/`
  incl. `summary.json`/`SUMMARY.md`.
- Same playbook `--limit tony-omen`: FAIL verdict correctly captured for
  the WiFi-beats-wired state.
- `--check` mode: probe task reports "Check mode is not supported"
  artifact but does not fail the play (read-only preview; acceptable).
- All touched YAML files parse clean; script `py_compile`s clean.

## Bugs fixed during the run

- YAML folded scalar `>-` in the playbook folded a newline into a
  literal space → artifacts landed in `reports/ansible-benchmark/
  network-speed/` (leading space). Fixed by stamping `bench_out_dir`
  once via `set_fact` (play vars template lazily per-task, so a var
  containing `{{ bench_ts }}` would have stamped a different ts per
  task). Stray dir removed.
- WAN test initially followed the default route (Wi-Fi on tony-omen);
  added `iface_addr4()` + `curl --interface <src-ip>` binding.

## spec_coverage

- item: "scripts/ops/net-cable-bench.py — local or SSH, JSON + table output"
  status: done
  note: scripts/ops/net-cable-bench.py; verified local + --host mn01/tony-omen; --json and table both emit.
- item: "L1 health: ethtool negotiated speed/duplex"
  status: done
  note: l1.speed check, e.g. enp0s31f6 1000 Mb/s Full on tony-dell.
- item: "link-partner advertised modes (100M vs 1G)"
  status: done
  note: l1.partner advertises list + partner_max_mbps; check warns when partner max < negotiated.
- item: "recent kernel downshift/carrier-flap count"
  status: done
  note: kernel_link_events() counts link up/down + carrier off/lost in journalctl -k (fallback dmesg -T) over --window-hours; renegotiated speeds on 'up' lines capture downshift symptom (ethtool exposes no downshift counter).
- item: "pre/post NIC error deltas (rx_crc_errors, rx_errors, tx_errors, align_errors, rx_missed, tx_dropped, collisions)"
  status: done
  note: /sys/class/net/<iface>/statistics + ethtool -S snapshots before/after traffic; l1.errors check fails on growth.
- item: "L2/L3 routing guard: wired wins ip -4/-6 route get over Wi-Fi"
  status: done
  note: route.v4/route.v6 checks; caught tony-omen WiFi metric 10 > eno1 metric 20 as FAIL.
- item: "gateway ARP matches home 192.168.2.0/24"
  status: done
  note: route.gateway (home-cidr check, default 192.168.2.0/24) + route.arp (ip neigh lladdr/state).
- item: "20-pkt wired-bound ping to gateway + peer"
  status: done
  note: ping -I <iface> -c 20 to gateway and --peer (default 192.168.2.200); loss/rtt checks.
- item: "Cloudflare 50MB DL x3 / UL x2 (--mode wan)"
  status: done
  note: speed.cloudflare.com/__down?bytes=50MB x3 + __up POST x2, bound to wired src addr; wan check PASS>=50Mbps else WARN.
- item: "--save-baseline <tag> and --compare <file> side-by-side Before vs After + PASS/WARN/FAIL"
  status: done
  note: verified end-to-end; baselines under reports/net-cable-bench/ (gitignored via reports/*, or --baseline-dir).
- item: "ansible/playbooks/network-speed-bench.yml — read-only, --limit scoped, respects portable/macos/disabled groups"
  status: done
  note: read-only tasks only; hosts limited to ansible-playbook groups minus macos/disabled/phones; unscoped runs refused by assert.
- item: "timestamped artifacts to reports/ansible-benchmark/network-speed/<ts>/"
  status: done
  note: per-host JSONs + summary.json + SUMMARY.md; verified on tony-dell and tony-omen runs.
- item: "Register in NestTools (ssot.tools.yml) and script registry (ssot.registry.script.yml)"
  status: done
  note: ops.net_cable_bench row + vocab.transport.cli in ssot.tools.yml; net-cable-bench + net-bench-report entries in ssot.registry.script-core.yml (parts-index counts bumped in ssot.registry.script.yml).
- item: "Phase 2 follow-up (UFW iperf3 rule) / Phase 3 follow-up (fold into network-drift-audit + sysdiag)"
  status: not-done
  note: explicitly separate cards/phases per spec — not part of this dispatch.

## lessons

- Ansible play vars template lazily per-task: a var holding `{{ bench_ts }}`
  stamps a different timestamp in every task that uses it — stamp once
  via `set_fact` early and reference the frozen value.
- YAML `>-` folded scalars turn the trailing newline into a space — a
  path written as a folded block can silently gain a leading space in
  its first path segment; prefer `>-` with the whole value on one
  logical line or quote the path.
- `curl --interface <src-ipv4>` (not iface name) pins egress to a
  specific NIC unprivileged — needed when Wi-Fi wins the default route
  but the bench must measure the wired path.
- The `script:`/`raw` ansible module path is the reliable way to run a
  controller-side python probe on remote hosts — no file staging, works
  over plain ssh.
- Pre-commit fast gates can fail on stale tests unrelated to your diff
  (tests/ops/test_git_worktree_gc.py was broken by e446469's live-guard
  and failed for every commit) — check provenance against master before
  reaching for --no-verify; a small fixture fix (backdate mtimes past
  WT_GC_LIVE_HOURS) unblocked the gate for everyone.
