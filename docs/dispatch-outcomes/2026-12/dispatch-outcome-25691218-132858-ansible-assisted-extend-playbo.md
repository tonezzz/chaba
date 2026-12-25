# Dispatch outcome — mddb-scheduled-compaction (SYS-0067)

## What changed

Commit `9a80ffd5c1d` on `dispatch/25691218-132858-ansible-assisted-extend-playbo` (3 files, +441/-13):

- `ansible/playbooks/mddb-ops-maintenance.yml` — compact lane gained a
  size/bloat trigger gate, est-live headroom bound, kill-switch, and
  result-JSON persistence (details below).
- `docs/ssot/infrastructure/ssot.jobs.yml` — `emit_metrics` +
  `emit_metrics_from` added to `mddb-ops-compact`, `mddb-cms-compact`,
  `mddb-leader-compact`; notes updated. job-emit.py reads the manifest
  at runtime → **no unit reinstall needed**; `render-jobs.py --host
  tony_dell` produces zero diff.
- `docs/ssot/jobs/infrastructure/2026-12-18-mddb-scheduled-compaction.yml`
  — full job record (context, verified state, rollback, follow-ups).

## Design (what the spec asked vs what exists)

The weekly timers already existed (ops Sun/cms Mon/leader Wed on
tony-dell, all firing rc=0) — the gap was they compacted
unconditionally with a 1.2x-**file** headroom rule: the 12-14 cms run
skipped while bloated, and 12-18 needed Tony's manual approval. Now:

1. **Size/bloat pre-check** — per-bank `size_floor_bytes`/`hard_bytes`
   (ops 12/50GiB, cms 20/50GiB, leader 12/35GiB). Between floor and
   hard, compaction requires est_reclaim = file − live_est ≥ 4GiB AND
   ≥30% of file. `live_est` = last compaction's compact-to size in
   `~/var/chaba/mddb-compact-state.json` on idc03 (mddbd exposes no
   freelist/live-bytes metric — verified in mddb-fork source; the
   baseline self-corrects every run). No baseline → legacy proceed.
2. **Headroom realism** — gate + pre-swap assert now bound 1.2x
   est_live = max(live_est, 40% of file), not 1.2x file. This is what
   let today's 37.6G ops DB compact with 51G free instead of skipping
   for want of ~56G.
3. **Cadence/downtime** — unchanged weekly off-peak slots; skips are
   exit-0 with reason (saves ~15–60min outage on clean DBs).
4. **job-runs.jsonl logging** — every gated run writes
   `~/var/chaba/mddb-compact-latest-<target>.json` on idc03 → fetched
   to `reports/mddb-compact/` on the controller → `emit_metrics` lifts
   status/skip_reason/reclaim_bytes/df deltas/docs/probe into the
   job-runs envelope (jsonl + MDDB job-runs).
5. **Escape hatches** — `~/var/chaba/mddb-compact.off` on idc03 (wins
   over everything), `-e mddb_compact_force=true` (bypasses only the
   trigger; safety gates stay), `-e mddb_compact_size_gate=false`
   (legacy unconditional), manual `--tags compact` lane unchanged.

## Verified (done-when evidence)

- **Compaction without approval**: live run 13:38–14:01 +07 via
  `scripts/ansible-run.sh playbooks/mddb-ops-maintenance.yml --limit
  idc03 --tags compact -e mddb_ops_compact_apply=true` (the timer's
  exact exec path) — gates auto-passed with est_live=15.05G, old rule
  would have skipped. `mddbd -compact-db`: **37,629,308,928 →
  7,466,680,320B (-80%, reclaim 30.16G)**, docs 820,420→820,493, health
  200, write probe 0s, rc=0 dur=1365s. Ledger + board comment +
  job-runs `ansible-run` entry all landed.
- **Skip path**: cms target → "SKIP: db 10.78G below floor 20GiB",
  rc=0 ~40s, `status:"skipped"` result JSON fetched intact.
- **Metrics chain**: `job-emit.py --job mddb-ops-compact --dry-run`
  lifted all emit_metrics keys from the fetched result file.
- Baseline on idc03 self-corrected to ops live_bytes=7,466,680,320;
  leader/cms seeds preserved.

## Notes / caveats

- Physical disk reclaim is deferred by design: the 37.6G
  `mddb.db.precompact-*` rollback is retained (keep-newest-1); df avail
  went 50.9→43.4G during the run and frees when the rollback is pruned
  or deleted per the retention card. Separately, today's manual cms
  compact left a **79.4G precompact rollback** in mddb-cms/data — still
  Tony's call (disk-relief card).
- `mddb-follower-compact` (con01) playbook does NOT have the gate —
  different post-checks (ro replica); noted as follow-up in the job doc.
- True live-vs-file bloat% would need an mddbd freelist metric
  (mddb-fork); the compact-to baseline is the documented proxy.
- After merge, `chaba-repo-sync.timer` on tony-dell carries the new
  playbook to the exec checkout; next fires Sun 06:30 (ops — will
  likely skip, freshly compacted), Mon 07:00 (cms — skip, 10.8G <
  floor), Wed 07:00 (leader — skip, 8G < floor).

lessons:
- mddbd exposes no freelist/live-bytes metric (checked mddb-fork handlers + /metrics) — the compact-to file size persisted as a baseline is the only cheap live-vs-file proxy; seed it from documented compaction results.
- The old 1.2x-FILE headroom gate self-blocks exactly when compaction matters most (bloated file + tight disk); bounding by est-live (max(last compact-to, 40% of file)) keeps a real safety margin without the false skip.
- emit_metrics/emit_metrics_from needs NO unit reinstall — job-emit.py resolves keys from ssot.jobs.yml at runtime; render-jobs output was byte-identical.
- `--check --diff` cannot exercise the compact lane (command/uri tasks skip → every gate reads unreachable); it still validates jinja plumbing and result-JSON rendering.
- Ansible `fetch flat:true` keeps the remote basename — name the remote result file to match what emit_metrics_from expects, or metrics silently miss.
