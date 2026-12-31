# Dispatch outcome — ops-mddb-ops-hostlogs-backlog-delete-collapse-20261222

Date: 2026-12-24 ~21:13-21:30 +07, host con01, executor devin (second
dispatch on this card today; first was 18:29, merged c848dc67).

## What I found

The approved plan (Tony's ★ 2026-12-22: compact off-cycle, then extended
drain) is executing correctly — this session was a read-only progress
verify; no deletes/compaction run (gate respected).

- Drain alive and effective: `prune-old-docs.py --only host-logs
  --budget-seconds 0` PID 1785463 (nohup since ~19:02 +07), one
  ESTABLISHED conn to :11026, sleeping between batch responses — normal
  (script logs only at sweep end).
- Delete path recovered post-compact and staying recovered:
  host-logs documentCount 674,403 @19:12 → 592,816 @21:16 (−81,587 in
  ~2h ≈ **11 docs/s net** of ~1/s inflow); metaIndexCount 3.50M → 2.99M.
- Fresh dry-run count: **expired 314,353 / 593,156** (was 402,691 /
  685,729 at 15:10). Gross delete ≈12 docs/s.
- ETA ≈ 8h → backlog clears ~05:00-06:00 +07 2026-12-25, ahead of the
  09:30 nightly timer. Even on overrun, per-chunk deletes are
  idempotent and overlap is safe.
- mddb-ops healthy: up since 18:59:46 compact restart, 0 restarts,
  cpu ~74%, mem ~117MB (vs the 2G cap implicated in the earlier wedge).
- Watch item: mddb.db regrowing under delete churn — 6.53GB → 7.24GB in
  ~2h (+0.3GB/h). Drain end lands ~9-10GB, far from the 28-33GB collapse
  zone, but a post-drain compact is likely worthwhile; the 28.6GB
  `mddb.db.precompact-1798112500` rollback is still retained (soak ~2h).

## What I did

- Verified drain liveness, rate, and backlog via /v1/stats fresh samples
  + a `--dry-run --only host-logs` count (read-only; no deletes).
- Confirmed no flock on prune-old-docs.service — noted overlap is safe.
- Posted verified-state comms to the card.
- Trail doc: `docs/ssot/jobs/mddb/2026-12-24-ops-hostlogs-drain-progress-verify.yml`

## Verify

- `ssh idc03 'pgrep -af "prune-old-docs.py --only"'` → PID 1785463.
- `curl http://100.102.134.91:11026/v1/stats` → host-logs
  documentCount falling ~11/s; check again in ~8h for completion
  (expect <~290k total, expired ≈ 0 modulo new expirations).
- `/tmp/hl_purge.log` on idc03 fills with the per-collection summary at
  sweep end.
- Spec-gap card `ops-mddb-ops-hostlogs-backlog-delete-collaps-spec-gap-238a7a`
  owns drain-completion verification — it should find the drain done or
  nearly done.

## Spec coverage

spec_coverage:
  - item: "GATE — no deletes/compaction/drops until Tony picks an approach"
    status: done
    note: "Tony picked compact-then-drain 2026-12-22; this session ran zero mutations (dry-run count only)."
  - item: "Compact ops bank off-cycle (mddb-ops-compact lane)"
    status: done
    note: "Executed 2026-12-24 ~19:00 by prior dispatch (28.59GB -> 6.53GB); this session verified post-state healthy."
  - item: "Extended drain of the host-logs expired backlog"
    status: partial
    note: "In flight and healthy: 314,353 expired remaining @21:19, ~11 docs/s net, ETA ~05:00-06:00 +07 — completion is a wait-state; tracked by spec-gap card ops-mddb-ops-hostlogs-backlog-delete-collaps-spec-gap-238a7a."
  - item: "Compact lane headroom enabler (~50GiB free needed)"
    status: done
    note: "idc03 / at 151G free (49% used); no headroom pressure."
  - item: "Root-cause context: delete collapse is DB-state, not job-runs"
    status: done
    note: "Re-confirmed: delete path holds ~12 docs/s gross on the 6.5GB compacted DB with no code change."

## Follow-ups (named, not done here)

- Post-drain: consider another compact lane run (delete churn regrew DB
  ~0.3GB/h; metaIndexCount still ~3M on ~590k docs — possible index
  leak per revision) and then free the 28.6GB precompact rollback.
- If drain speed degrades before finishing, suspect meta-index cost or
  the fork — 'fork/script fix' option stays open.
- Compact-lane drain-gate matches only `host-logs-drain.py`; a
  `prune-old-docs.py --only host-logs` drain does not trip it.
- host-logs inflow ~95k/day vs ~30k assumed in retention notes —
  ssot.mddb-retention.yml math may need updating.

lessons:
  - "/v1/stats recomputes every ~5m but takes ~40s per compute on a multi-GB DB — a 'stale' statsAgeSeconds of thousands is normal between computes; wait for the next computedAt before declaring the server wedged."
  - "prune-old-docs.py --dry-run --only <coll> gives a fresh expired/total count in ~20-60s (one export) — cheap read-only progress probe while a drain runs; do NOT run a second real drain concurrently."
  - "A sleeping single-threaded drain with one ESTABLISHED socket and an empty log is normal mid-sweep — verify progress via documentCount deltas, not process state or log size."
  - "Delete churn on the compacted ops DB regrows ~0.3GB/h — plan a post-drain compact + rollback cleanup; 'compact once' is not the end state while the backlog drains."
