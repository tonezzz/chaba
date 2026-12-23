# Dispatch outcome — mddb-ops-host-logs-retention (MEM-1701 option b)

## What changed (commit 1bd95a7 on dispatch/20261204-191828-mem-1701-decision-was-a-c-comp, NOT pushed)

- **`docs/ssot/infrastructure/ssot.mddb-retention.yml`** (new) — declared
  retention policy: per-collection `max_age_days` + `ts_key` + bank +
  enforcement path across three banks (leader :11023 residue, ops :11026,
  ada_ops :11025). host-logs 3d via bulk export+delete-batch on ops + 14d
  residue on leader; ada-ha-events/snapshots-* 30d on both ops bases;
  device-telemetry 7d declared under `external_enforcement` (own prune
  job); `not_pruned` list + maxRevisions=10 reference. Registered in
  `ssot.index.yml` (both sections) and cross-referenced from the
  `prune-old-docs` entry in `ssot.jobs.yml`.
- **`scripts/ada/prune-old-docs.py`** — loads `sweeps:` from the SSOT file
  at run time (built-in `POLICY` remains as non-checkout fallback);
  `main()` iterates declared (collection, bank, ts_key, days, path)
  entries — the hardcoded leader-residue special case is now a declared
  entry. `sweep_bulk` export now retries the WHOLE stream x3 — the server
  kills long exports mid-flight (observed `IncompleteRead` live).
- **`scripts/ada/host-logs-drain.py`** — new `--delay N` pacing between
  delete-batch chunks so live writes keep bbolt write-lock slots.
- **`tests/ada/test_lane_retention.py`** — updated host-logs bases
  assertion + new SSOT-consistency test. 35 tests pass.
- **`docs/ssot/jobs/mddb/2026-12-04-ops-retention-policy.yml`** — full
  job record: verified state, policy, script changes, drain restart,
  dry-run evidence, done-when status, verify commands, cleanup items.

## Live actions on idc03 (verified)

- Found the 09:30 `prune-old-docs` run had pruned **0** host-logs docs —
  export died at ~8.8min on the pre-compact 62G DB.
- Diagnosed a **write-latency collapse** (18:14–20:10 +07): every
  /v1/add|/v1/ingest ran 120–280s past the 120s write timeout. Root cause:
  the Nov-30 drain (running 4d7h) retrying timed-out 500-doc
  delete-batch chunks — orphaned server-side txs stacking on the single
  bbolt write lock. Killed it, restarted `mddb-ops` via the health-gated
  `ops-daily-restart.sh`; post-restart ingest probe = 0.1s, **0 write
  timeouts since**.
- Fresh enumeration post-compaction: **593,822 docs, 475,745 expired
  >3d** (~84% backlog; ~39k/day inflow).
- **Dry-run evidence** (new script + SSOT on idc03 /tmp): `host-logs:
  expired 472703/584837, would delete 472703 (>3d on ts @…:11026,
  export+delete-batch, export 79s)`; leader residue `expired 0`.
- **Drain restarted**: `host-logs-drain.py delete --chunk 200 --delay 1`
  on the fresh 475,745-key file, nohup on idc03
  (`~/mddb-ops-drain-out-20261204/drain.log`), ~18–23 docs/s, ETA ~7h,
  0 write timeouts observed while running. Daily 09:30 `prune-old-docs`
  timer (already deployed, unlimited timeout) takes over for steady state.

## Done-when status

- Retention policy declared in SSOT: **yes**
- Job deployed: **yes** (prune-old-docs.timer live on idc03; script+policy
  reach it on merge via chaba-repo-sync — until then live copy has the
  BULK path but not the SSOT loader/retry)
- host-logs doc count bounded: **in progress** — backlog draining now;
  steady-state bound ≈ 39k/day × 3d ≈ ~120k docs
- Write latency stable without daily restarts: **not yet verified** —
  healthy right now (0 timeouts) but needs drain completion + observation;
  daily 04:30 restart stays armed as backstop (retiring it is a follow-up)

## Verify

- `python3 -m pytest tests/ada/test_lane_retention.py` (35 pass)
- `python3 scripts/render-jobs.py --check` (OK 223 jobs)
- idc03: `tail ~/mddb-ops-drain-out-20261204/drain.log`;
  `POST /v1/stats {}` on :11026 — host-logs documentCount should fall
  589,815 → ~120k; `journalctl --user -u mddb-ops | grep -c "write timeout"`
- Cleanup left on idc03 (in job doc): `~/mddb-ops-drain-out*/`,
  `/tmp/{prune-old-docs-v2.py,retention-ssot,host-logs-export-keys.py,
  retention-dryrun*.log,expired-keys-fresh.jsonl}`,
  `mddb.db.precompact-20261204` (62G rollback — delete after stable days)

lessons:
- delete-batch chunks that exceed the 120s server write timeout still commit server-side but stack orphaned write txs on the single bbolt lock — that is what collapsed mddb-ops writes to 120-280s on 2026-12-04; pace drains (chunk=200 + --delay) and restart the service to clear the queue.
- /v1/export has no pagination/filter on mddb 2.18.10 and the server kills long streams mid-flight under congestion — retry the WHOLE export, not just the connect.
- host-logs keys wrap ~11.6d (rt_us[-12:]) so key-range deletes are unsafe; exact-key export→delete-batch is the only bulk path.
- bbolt freelist/bytes never shrink on delete — retention stops growth; byte reclaim needs -compact-db (offline) which is what made the export fast again (92s vs 8.8min fail on 62G).
