# Dispatch outcome — mddb-ops host-logs 400k expired docs drain

Card: `mddb-ops-host-logs-400k-expired-docs-del-e01433` (MEM-1538)
Branch: `dispatch/20261130-112016-found-during-mddb-fleet-storag`

## What was found

- mddb-ops :11026 was **down for an unrelated offline compact**
  (`mddb-compact-ops-20261130.service`, run by the parallel mn01
  fleet-retention session after Tony's "proceed" answer): 22.4G → 7.7G,
  completed + service healthy again at 11:36 +07. Not touched by this
  session.
- **Exact expired count: 501,044** of 752,855 host-logs docs (>3d on
  `meta.ts`) — worse than the ~400k estimate. Enumerated on a scratch
  `mddbd` (127.0.0.1:11099) serving a `podman unshare cp` copy of the
  pre-compact `mddb.db`; `/v1/export` NDJSON (373MB) in ~45s, keys
  extracted in 7s.
- **Key-range delete (option b) is impossible**: shipper keys are
  `hostlog/<host>/<rt_us[-12:]>-<hash8>` — `rt_us` truncated to 12 digits
  ≈ 11.6-day wrap, so expired and live keys interleave. Verified in
  `scripts/ada/log-shipper.py:335,424`.
- **Chosen path**: export → client-side `meta.ts` filter → `/v1/delete-batch`
  chunks of exact `{key,lang}` (idempotent, `notFound`-safe). Measured
  ~15-25 docs/s on live :11026 (chunk=500 kept under the 120s server
  write timeout; chunk=5000 was slower per-doc). Live `/v1/export`
  re-verified at 47s **during** the drain — the daily sweep can use this
  path safely.

## What changed (committed on the dispatch branch)

- `scripts/ada/prune-old-docs.py` — new `sweep_bulk` (export+delete-batch)
  used for `BULK = {"host-logs"}`; the daily 09:30 idc03 timer now drains
  host-logs this way once merged (deleteWhere remains for ada-ha-* and
  the frozen leader residue).
- `scripts/ada/host-logs-drain.py` — standalone keys/delete helper used
  for the one-shot backlog drain.
- `docs/kb/mddb-prune-compact.md` — new "Procedure D — bulk-expiry drain".
- `docs/ssot/jobs/infrastructure/2026-11-30-mddb-ops-host-logs-drain.yml`
  — full runbook: verified state, rejected options, drain command, verify
  steps, cleanup items.

## Result / state right now

- One-shot drain of all 501,044 expired keys is **running on idc03**
  (nohup python, `~/mddb-ops-drain-out/drain2.log`, pid via
  `pgrep -af host-logs-drain`). ETA ~7-9h at ~15-20 docs/s; partial
  progress is safe — re-running the same command resumes (deleted keys
  return `notFound`). First ~20k keys were already removed by throughput
  tests.
- mddb-ops healthy throughout; shipper writes unaffected.
- Cleanup still owed on idc03 after drain verification:
  `~/mddb-ops-drain-out/` (expired-keys.jsonl 32MB + logs) — scratch
  container, 22G db copy, and 373MB ndjson already removed.

## How to verify

- `ssh idc03 'tail ~/mddb-ops-drain-out/drain2.log'` — progress lines
  every 20 chunks.
- `X-Total-Count` on `POST :11026/v1/search {"collection":"host-logs",
  "query":"","limit":1}` should fall ~750k → ~250k.
- After merge + next 09:30 timer: sweep log shows the
  `export+delete-batch` summary for host-logs.

lessons:
- mddb deleteWhere re-evaluates the meta filter over the WHOLE collection per call (~110s fixed on 750k docs) — fine for small expired sets, unusable for bulk retention; /v1/export + /v1/delete-batch exact keys is the bulk path (~20/s).
- host-logs keys embed rt_us truncated to 12 digits (~11.6d wrap) — key-range deletes can never separate expired from live docs; enumerate exact keys instead.
- /v1/delete-batch chunk=5000 is slower per-doc than 1000 (single big tx); chunk=500-1000 stays under the 120s MDDB_HTTP_WRITE_TIMEOUT.
- Scratch-instance enumeration works well: podman unshare cp the db, run mddbd on 127.0.0.1:<port> with MDDB_HTTP_WRITE_TIMEOUT=3600s (default 30s kills exports/searches), export takes ~45s for 750k docs.
- A `:U` podman mount chowns the host dir to 100999 — keep scratch output dirs separate from the mounted data dir or tony loses write access.
