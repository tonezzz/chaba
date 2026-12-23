# Dispatch outcome — ops-mddb-cms-jobruns-prune-bbolt-compact-20261222

Task: prune >21d job-runs docs & offline-compact mddb-cms bbolt (~57 GB) on idc03; run `scripts/ada/prune-old-docs.py --dry-run` against :11027 job-runs; diagnose prune-old-docs.service (OPS-1679) failures.

## What I found

**The card's premise was already half-solved.** Last night (~01:10 ICT) sibling card `mddb-cms-job-runs-fts-reindex-purge-off-92c07f` ran the approved FTS-purge + off-cycle compact: mddb-cms `mddb.db` went 69.37GB -> 5.93GB and boot time went 1m15s -> **774ms** (verified in journal: `startup complete elapsed=774ms` at 2026-12-22 01:06 vs `1m14.9s` at 12-21 19:50). Live state confirms: DB now 6.09GB, job-runs documentCount=601,319, `/v1/health` healthy.

**Done condition 1 executed:** `python3 scripts/ada/prune-old-docs.py --dry-run --only job-runs` -> `job-runs: expired 0, would delete 0 (>21d on ts @100.102.134.91:11027, deleteWhere)` in 2s. expired=0 is *correct*: meta.ts stamping began ~2026-12-13, so every ts-bearing doc is <=9d old; the ~466k older docs have no ts and are permanent bounded residue per `ssot.mddb-retention.yml` (documented KNOWN RESIDUE). The 21d window first matches ~2027-01-03. Verified ts-bearing docs exist (e.g. `acme-cron/20261221T195347p0700` ts=2026-12-21T12:53:47Z).

**Timer failure root cause (not job-runs):** `prune-old-docs.service` timed out at the 3h cap on 12-19/20/21. The dying leg is host-logs on mddb-ops :11026 — first entry in the SSOT sweep order, so it starves every later collection:
- 917,052 host-logs docs, **626,826 expired** (>3d) — a ~3-week backlog.
- Export is fine: 456MB/917k docs in <60s.
- Deletes collapsed: one 500-doc `/v1/delete-batch` exceeded the 300s client timeout; only ~167-219 docs committed server-side (~0.1-0.6 docs/s vs ~23 docs/s verified 2026-12-06). matched fell 626,826 -> 626,607 over ~15min.
- Amplifiers: ops DB is 33.2GB (regrew 7.48GB -> 33GB in ~2 days post-compact — delete churn + 4.62M-entry host-logs meta index, not ingest), host load ~7.8/4 cores, 6G swap used, mddb-ops container at MemoryMax=2G/GOMEMLIMIT=1300MiB (~46MB available).
- At this speed the backlog needs weeks of continuous deleting; every 09:30 run burns 3h, deletes a slice, SIGTERMs — self-reinforcing. The script's own comments warn this orphaned-handler shape is OPS-1502.

## Actions taken

- Ran the required dry-run (above).
- Posted two progress comms to the card.
- Wrote trail doc `docs/ssot/jobs/mddb/2026-12-22-jobruns-prune-dryrun-timer-diagnosis.yml`.
- Filed follow-up card `ops-mddb-ops-hostlogs-backlog-delete-collapse-20261222` (MEM-2967, backlog, unarmed — decision-gated) with a board request offering 4 approaches; recommended: free ~65G (delete the soaked cms precompact rollback), run off-cycle mddb-ops compact, then one extended manual drain. Headroom note: compact gate needs ~50GiB free vs ~43GiB avail — the rollback deletion is the enabler and is itself part of the decision.
- No deletes, no compaction, no service changes — nothing destructive run; no repo code changed (policy is correct, DB state is the problem).

## How to verify

- `python3 scripts/ada/prune-old-docs.py --dry-run --only job-runs` -> expired 0 (re-run anytime; starts matching ~2027-01-03).
- `ls -lh ~/.config/containers/mddb-cms/data/mddb.db` -> ~6GB; `curl -s http://100.102.134.91:11027/v1/health` -> healthy.
- `journalctl --user -u mddb-cms.service | grep "startup complete"` -> 774ms post-compact.
- Timer diagnosis evidence in the trail doc (deleteWhere matched counts, delete-batch probe, export probe, stats).

spec_coverage:
  - item: "Run scripts/ada/prune-old-docs.py --dry-run against :11027 job-runs per docs/ssot/infrastructure/ssot.mddb-retention.yml"
    status: done
    note: "Ran --dry-run --only job-runs: expired=0 in 2s via deleteWhere; correct per policy (no ts-bearing doc >21d yet; pre-ts residue is documented permanent)"
  - item: "Prune >21d job-runs docs (title)"
    status: done
    note: "No-op by evidence: expired=0; ~466k pre-meta.ts docs are permanent residue per SSOT KNOWN RESIDUE; nothing deletable exists"
  - item: "Offline-compact mddb-cms bbolt ~57GB (title)"
    status: done
    note: "Already executed 2026-12-22 ~01:10 by card mddb-cms-job-runs-fts-reindex-purge-off-92c07f: 69.37GB -> 5.93GB; verified live 6.09GB + boot 774ms"
  - item: "Check why timer prune-old-docs.service (OPS-1679) failed"
    status: done
    note: "Diagnosed: host-logs ops-bank delete collapse (626k backlog, ~0.5 docs/s on 33GB bloat), not job-runs; follow-up card MEM-2967 filed with decision request"

lessons:
  - "prune-old-docs.py buffers stdout under systemd — journal shows zero script output on SIGTERM; diagnose via server-side matched counts and timed probes, not the journal"
  - "mddb /v1/stats can serve all-zero doc counts for minutes after a restart while 'database statistics computed' runs (~1m4s on the 33GB ops DB) — verify with /v1/search before trusting zeros"
  - "A timed-out /v1/delete-batch still commits server-side — probe deletes leave orphaned progress; matched-count deltas are the only reliable throughput measure"
  - "bbolt delete cost explodes with file bloat + meta-index size + host memory pressure — the verified 23 docs/s shape degrades to ~0.5 docs/s on a 33GB DB; retention sweeps need a compacted DB to stay ahead of inflow"
  - "Card context can be hours stale on fast-moving infra — always re-verify live state (this card's '~57GB' was already compacted away before dispatch)"
