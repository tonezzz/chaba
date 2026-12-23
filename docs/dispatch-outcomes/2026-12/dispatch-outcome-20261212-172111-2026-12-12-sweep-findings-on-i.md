# Dispatch outcome — idc03 resource pressure / mddb-ops wedge (OPS-2189)

Card: `idc03-resource-pressure-load-20-swap-9-4-afe9dc`
Date: 2026-12-12 (all times +07 / Asia/Bangkok)

## What was found (verified live on idc03 via mcp-debug)

- **mddb-ops (:11026) was wedged ~19h.** Its mddbd (PID 4032063) and the
  container's fuse-overlayfs sat in D-state on
  `mem_cgroup_handle_over_high`: cgroup `memory.current` 1.65G >
  `memory.high` 1.5G. Last journal entries Dec 11 22:18 (search
  concurrency rejections, `inUse=4 capacity=4`, rejectedTotal>780), then
  silence. `/v1/*` all timed out; `/health` unreachable.
- **Config root cause:** quadlet `GOMEMLIMIT=2000MiB` sits ABOVE the
  idc03-memory-guard drop-in `MemoryHigh=1536M` — the Go GC target lives
  inside the cgroup throttle zone, so the process spends its life in
  direct reclaim. Same day it logged `/v1/ingest` handlers at 2h56m and
  `/v1/export` at 1h3m before wedging.
- **Why the daily restart didn't save it:** `mddb-ops-daily-restart`
  (04:30) skipped with `backup-running` — `mddb-backup.service` was
  "activating" 02:34→06:34 because its `podman exec` into the wedged DB
  hung until the 2h unit timeout. Circular: wedged DB → hung backup →
  skipped restart → stayed wedged.
- **Disk 90%:** `/home/tony` = 216G; mddb data 93G total (mddb 46G,
  mddb-ops 36G regrown since the Dec-6 compact, mddb-cms 11G),
  restic-offsite 38G, mddb-backups 30G. `mddb-backup` SKIPPED the mddb
  leg (34G free < 86G required headroom) then timed out. ~25G was freed
  by someone mid-session (freeBytes 40G→65G).
- **CPU leaders (instantaneous `top`):** tailscaled 75% (chronic —
  6d22h CPU / 18d uptime ≈ 37% of a core; NOT exit node, no advertised
  routes — worth its own look), doc-archive uvicorn 50-83% driven by
  con01 `mirror-to-ha-www.sh` bulk PDF mirror (legitimate job, restarted
  ~18:07), mddb-cms mddbd ~58%, jev serve ~17%, netdata ~9%.
- **NEW BUG (carded MEM-2207):** `idc03-memory-guard.yml` drop-in
  `[Service] Environment=` vars never reach quadlet containers — systemd
  env applies to the podman client only, not the OCI env spec.
  `podman inspect .Config.Env` proves live mddb runs GOMEMLIMIT=3000MiB
  (intended 2800) and the MDDB_EMBEDDING_PROVIDER=gemini-ollama-proxy
  override never applied.

## What was done

- **Live (reversible):** `systemctl --user restart mddb-ops.service` on
  idc03 at 17:26 — wedged D-state processes SIGKILLed, fresh container
  healthy in ~25s, `/health` 200, reads fast (host-logs-state search
  20ms). A second restart occurred ~18:20 (actor unknown — possibly
  another sweep agent or manual).
- **Repo (this worktree, committed on dispatch branch, NOT pushed):**
  `ansible/files/idc03/mddb-ops.container` +
  `stacks/idc03/mddb-ops/mddb-ops.container` — `GOMEMLIMIT` 2000MiB →
  1300MiB so the GC target sits ~236M under `MemoryHigh=1536M`.
  Deploy path: `ansible/playbooks/mddb-ops-maintenance.yml` converge lane
  from tony_dell (quadlet copy + restart-on-change + health gate) —
  **needs approval; not run by this dispatch**.
- **Trail doc:** `docs/ssot/jobs/ops/2026-12-12-idc03-resource-pressure-mddb-ops-wedge.yml`
- **Card filed:** `idc03-memory-guard-drop-in-environment-i-351ac9`
  (MEM-2207) for the dead drop-in env bug.
- **Board request raised:** capacity direction — tune-first (recommended)
  vs resize VPS vs reduce co-tenants; includes approval ask for the
  GOMEMLIMIT deploy.

## Result vs DONE-WHEN

- load <8 sustained: **NOT met** (13–24 during session, trending down).
- mddb-ops ingest p95 <30s: **NOT met** — `/v1/add` single doc 76.4s,
  `/v1/ingest` batches timed out at 60–300s. Writes land but ~40-70x
  slower than healthy; both idc03 shipper lanes failed post-restart
  with cursor held (honest backpressure — shipper design worked).
- log-shipper + jevnest green: **NOT met** — will recover only when box
  pressure and/or DB size drop; mn01 shipper + jevnest producer were
  already failing before the restart.

## How to verify

- `ssh idc03 'systemctl --user status mddb-ops.service'` — active, new
  container since ~18:20.
- `curl http://100.102.134.91:11026/health` → `status:healthy`.
- Write probe: `curl -X POST .../v1/add` into `host-logs-state` — was
  76s at 18:25 (target <30s).
- Repo diff: `git show` on this worktree's dispatch commit — two
  container files + trail doc.
- Board: request `idc03-capacity-direction-...` pending Tony's pick;
  card MEM-2207 in backlog.

lessons:
  - quadlet containers: env must live in the .container file — systemd drop-in `Environment=` never reaches the OCI env spec (`podman inspect .Config.Env` is ground truth).
  - `GOMEMLIMIT` must sit BELOW the cgroup `MemoryHigh` or the process lives in `mem_cgroup_handle_over_high` D-state; check both together.
  - `ops-daily-restart`'s backup-running guard can skip for hours when mddb-backup hangs on a wedged DB — a health-gated restart or backup exec timeout would break the circle.
  - `ps %cpu` is lifetime average — use `top -b -n1` for instantaneous; card-reported "tailscaled 37%" was lifetime.
  - mcp_raw on idc03 allows only single-command prefixes (no pipes/loops/`;`) and SSH flakes under load — batch probes, expect retries.
