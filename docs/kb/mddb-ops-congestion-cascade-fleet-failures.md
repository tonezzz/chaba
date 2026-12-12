---
category: operations
status: verified
created: 2026-12-12
source: auto-kb
---

# mddb-ops saturation cascades into unrelated fleet job failures

## What it is

idc03 (4 vCPU / 16 GB) hosts the mddb leader **and** mddb-ops (no-embed
telemetry instance, `:11026`) plus doc-archive, jev, netdata, caddy-edge,
and the whole job fleet. When the box saturates, `mddb-ops` stops
answering in budget and *every consumer fails at once* — the failures
look unrelated until you trace them to the same endpoint.

## Verified 2026-12-12 (sweep)

- idc03: load ~20 (r=25 runnable, us=70%), swap 9.4 G used / ~330 MB
  free, disk 89%. Top consumers: 3× `mddbd` (~14–28 % CPU, ~4.6 GB RSS
  total), `tailscaled` 37 % CPU, doc-archive uvicorn 23 %, jev serve
  21 %, board-janitor 35 %.
- mddb-ops logs: `search rejected: concurrency limit reached
  inUse=4 capacity=4` (rejectedTotal > 780 in one burst).
- `POST /v1/ingest` from mn01 hung > 60 s (client-side timeout; server
  likely still completed the write — the known false-fail pattern).
- Downstream failures, all same root cause:
  - `log-shipper` + `log-shipper-severe` @mn01 — consec=24, cursor held
    ("1 failed" per run, 0 shipped). The cursor-held design worked as
    intended: honest failure, replay next run — no data loss.
  - `jevnest-kk-mac-capacity-producer` @tony-dell — consec=6
    `TimeoutError`: `kk_mac_admission.py` reads KK-Mac heartbeat via
    `http://100.102.134.91:11026/v1/search` (mddb-ops), not kk-mac
    directly.

## Diagnostic pattern

When several fleet jobs on DIFFERENT hosts fail with timeouts in the
same window, check the shared dependency first: `curl -w '%{time_total}'
http://100.102.134.91:11026/v1/...` and the container's
`podman logs --since 1h mddb-ops | grep 'concurrency limit'` on idc03,
plus `uptime`/`vmstat`/`swapon` for memory pressure.

## Notes

- mddb-ops write timeout is already 300 s server-side; client budgets
  must outlive it (log-shipper uses 320 s) — do NOT "fix" false-fails by
  adding retries; re-posting a timed-out batch double-writes.
- Cards: OPS-2189 (capacity), MEM-2190 (disk/retention).
