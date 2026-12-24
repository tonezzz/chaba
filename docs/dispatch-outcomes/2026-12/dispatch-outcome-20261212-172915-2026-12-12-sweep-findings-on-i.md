# Dispatch outcome — idc03 resource pressure sweep (OPS-2189 / card idc03-resource-pressure-load-20-swap-9-4-afe9dc)

## What was done
Attempt 2 (attempt 1 on tony-macbook produced zero commits). Verified the
sweep findings live over ssh from idc02 and wrote the full diagnosis to
`docs/ssot/jobs/ops/2026-12-12-idc03-capacity-sweep.yml` (committed on the
dispatch branch). Raised a board `request` on the card with the capacity
decision options — no answer had arrived by session end (answers.jsonl
empty).

## Verified findings (live, ~17:30-17:40 +07)
- Load 14.5→24+ on 4 vCPU and still rising; swap 8.8G/12G; mddb-ops
  :11026 /health times out >15s even ~10min after a manual 17:23 restart.
- **Root cause chain**: mddb-ops bbolt DB regrew 3.33GiB (Dec-6 post-compact)
  → 35.12GiB (Dec-11, growth-check tripped) → ~36G now, ~5-10GiB/day.
  bbolt never shrinks; `MDDB_FREELIST_SYNC=true` amplifies churn.
- **The scheduled fix is blocked**: `mddb-ops-compact` (tony_dell, Sun
  06:30) gates on `df avail >= 2xDB+10GiB` ≈ 82GiB needed vs ~48GiB free —
  it will skip tomorrow and every week until disk is freed. Without
  compaction the DB grows into a full disk.
- mddb-cms (:11027) is the top CPU consumer (~45-103%): embedding retry
  storm — every job-runs doc hits embed-pool-shim :11436, all CPU-ollama
  upstreams 504, 3 attempts/doc then requeue. Symptom of the same
  saturation, ~1 core of churn.
- mn01 log-shipper + severe still failing (cursor honest, no loss);
  jevnest-kk-mac-capacity-producer TimeoutError consec=6 — same endpoint.
- mddb-backup.service failed at 06:34 (start timeout) — backups stale
  since ~Dec-9; ~/mddb-backups = 26G with verified copies already on
  idc02:mddb-backups-idc03 (56G, offload rsync in-flight).
- Disk: 242G/290G. ~/.config/containers 93G (3 mddb data dirs),
  mddb-backups 26G, restic-offsite 38G. journald only 461M, podman
  reclaimable <1G.
- tailscaled: 37% avg CPU, 10,001 CPU-min since Nov 23, ~1.7TB cumulative
  tx to con01 — flagged for a separate look, not the instantaneous driver.

## Deliverable
- Commit `a5ef907366b` on `dispatch/20261212-172915-...`: job doc with
  live evidence, root-cause chain, decision options (a/b/c), verification
  criteria, and follow-up card candidates.
- Board request `idc03-capacity-decision-needed-...` raised with
  recommendation: (A) free disk (prune old mddb-backups) + run compact
  early + then service-cuts-vs-resize; (B) resize first; (C) unverified
  compact-in-place variant.

## How to verify
- `git show a5ef907366b` — the job doc.
- Card comms + open request on the kanban board.
- DONE-WHEN (load<8, ingest p95<30s, shippers green) is NOT met — it
  requires Tony's capacity decision and the compact run; blocked on the
  raised request, not on missing work.

## Lessons
- `mddb-ops-growth-check` (idc02, daily 08:45) works — it tripped
  file_gt on Dec-11 and posted an inbox note; check
  `~/CascadeProjects/chaba/reports/mddb-growth/stats.jsonl` first for
  mddb-ops size history before re-diagnosing.
- The compact lane's `2xDB+10GiB` disk gate means a big DB on a full
  disk can NEVER self-heal — always check `df` headroom vs DB size when
  mddb-ops degrades; freeing ~/mddb-backups (offloaded copies on idc02)
  is the fastest lever.
- mddb-cms burns ~1 core on embed retries whenever fleet CPU is saturated
  (embed-pool upstreams are all CPU ollamas) — expect it as a co-symptom,
  not a separate fault.
- A dispatch "restart the wedged service" gesture made things worse here:
  mddb-ops restart on a 36G DB triggers 25s+ startup + catch-up under
  load; verify DB size/growth trend before touching it.
