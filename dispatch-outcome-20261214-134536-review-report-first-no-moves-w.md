# Dispatch outcome — idc03-capacity-review (2026-12-14)

## What was done
Read-only capacity inventory of idc03 (4 cores, load ~7.7 ≈ 94% CPU busy, RAM 9.6/15G).
Measured via `systemd-cgtop -b -n2 -d5 --depth=5` (5s window), `ps` lifetime averages,
`systemctl --user list-units/timers`, `podman ps/inspect`, `ssot.jobs.yml` job census
(163 jobs declared for idc03, ~35 at ≤15min cadence), and `ssot.mddb-write-door.yml`
for bank→instance mapping. con01/mn01 headroom verified by direct ssh.

**No changes were made** — report-only per card spec. Deliverable posted as a card
comment on `idc03-capacity-review` (top-10 consumer table + relocation candidates +
phased recommendation). Full comment text also preserved at /tmp/capacity-comment.md
on idc02 (ephemeral) — key content summarized below.

## Findings (summary)

Top consumers: mddb-cms :11027 (~109% CPU, 1.3G), netdata (~100% = 1 core),
chaba-board-api (~77%), tailscaled (~22–35%), mddb leader :11023 (bursty, 2.2G RSS),
mddb-ops :11026 (~52% lifetime avg, 729M, 25G data), doc-archive, jevos (952M),
ada-voice uvicorn, ambient 163-timer job churn.

Bank map (from ssot.mddb-write-door.yml):
- leader :11023/:11024+MCP:9000 = ada-ha-bank-*, documents, devin-lesson-bank (8.4G)
- ops :11026 = host-logs, device-telemetry, ops-digests (25G)
- cms :11027 = ada-cms-pages, chaba-lessons (10G)
- ada_ops :11025 already lives on idc02 (precedent for offload)

Relocation candidates ranked: (1) netdata — can't poll remote; slim config or
replace with remote-pull (node_exporter+Prometheus on con01), ~1 core relief;
(2) daily/weekly batch-job fleet → con01 (~0.5–1.5 cores in batch windows + kills
the silent-timeout cluster); (3) mddb-cms → con01 (~1.1 core + 1.3G, 10G move);
(4) mddb-ops → con01/idc02 (~0.5–0.7 core + 729M + 25G disk, high effort);
(5) mddb-panel — trivial move, ~0 relief.

**Correction to card premise:** mn01 is NOT current headroom — load ~14.9 on 4
cores, only 7G RAM. con01 (8c, load 0.3–2.5, 15G avail) is the only safe target.

Keep on idc03: board-api (write door/flock/writer locality), mddb leader (embed
leader + MCP), tailscaled, idc03-self watchdogs, dispatch infra.

Recommendation posted: Phase 1 = netdata slim/replace + batch-job relocation to
con01; Phase 2 = mddb-cms → con01; Phase 3 (optional) = mddb-ops offload.
Estimated combined relief: load ~7.7 → ~4–5, ~3.5G RAM freed.

## How to verify
- Card comms on `idc03-capacity-review` contain the full table.
- Reproduce: `ssh idc03 'systemd-cgtop -b -n2 -d5 --depth=5 --order=cpu'`,
  `ssh idc03 'systemctl --user list-timers'`, jobs census via
  `docs/ssot/infrastructure/ssot.jobs.yml` (`host: idc03` entries).

## Follow-ups (for Tony / next cards)
- Any actual unit/job migration = separate card after Tony picks phases.
- mn01 capacity assumption in the card brief is stale — worth noting if mn01 is
  ever proposed as an mddb host again.

lessons:
- `ps %cpu` is lifetime-average, not instantaneous — pair it with a `systemd-cgtop -b -n2 -d5` window before ranking consumers, or transient jobs distort the table.
- netdata agent cannot poll remote hosts (local-collect + stream-push only); "remote monitoring" means replacing with a pull model (node_exporter/Prometheus) or slimming the agent — streaming to a parent keeps the local cost.
- mn01 was assumed to have headroom but showed load ~14.9/4c — always re-verify target-host load at review time; the premise in a card brief can be stale.
- mddb bank→instance map lives in docs/ssot/infrastructure/ssot.mddb-write-door.yml (`mddb_banks:` + `routes:`), not in the unit files — check there first for "which bank is hot" questions.
- ssot.jobs.yml job cadence is split across `on_calendar` and `every` keys — a census that only reads on_calendar misses ~49 idc03 jobs.
