# Dispatch outcome — mddb-upgrade-21914-eval (2026-12-06)

## Result

**Recommendation: GO (staged rollout), for replication/stability reasons — NOT for the delete-path incident class.** Card deliverable posted as board comment; full report at `docs/reports/2026-12-06-mddb-2.19.14-upgrade-eval.md`.

## Key findings

- Upstream range is v2.19.0–v2.19.14 (no 2.18.11+). **Nothing in the range touches delete-batch batching, deleteWhere, bbolt freelist/compaction, or write timeouts** — the Dec 3–6 mddb-ops degradation class is unaddressed; `mddb-ops-compaction-cadence` remains the required mitigation.
- v2.19.8 (GO-050) is the substantive release: upstream binlog retention + in-tx follower LSN persist + batched follower apply (≤1024 entries/tx) — directly fixes the measured idc02 ~15–25 docs/s HDD-bound apply lag, and **supersedes two of our fork patches** (blrotate, lsn-persist) which can be dropped from the merge build.
- SRCH-023 vector-index disk checkpoints cut restart index-load from ~117s to ~10s on indexed collections.
- Embed queue parks instead of dropping when full — must regression-test against our circuit-breaker/fail-fast fork patches.
- Breaking changes to audit before rollout: 404 on search of nonexistent collection; BUSL-1.1 licence from 2.19.0; replication protocol 3 (followers before leader, clean stops — unclean leader stop forces full-snapshot resync).
- Fleet images verified in stacks/ansible: all prod banks on `localhost/mddb:2.18.10-merge`; idc01 pair still 2.15.4-* (separate future jump).

## Staged plan (in report + card comment)

cms :11027 → ops :11026 → idc02 embed :11028 → replication followers → leader :11023 last; per-bank rollback via quadlet `Image=` repin to `2.18.10-merge`; verification probes enumerated in report.

## How to verify

- `docs/reports/2026-12-06-mddb-2.19.14-upgrade-eval.md`
- Card comms on `mddb-upgrade-21914-eval` (final entry has the condensed recommendation).

lessons:
- GitHub releases HTML pages paginate ~10/page and truncate bodies; `raw.githubusercontent.com/.../CHANGELOG.md` gives the full structured history in one fetch — use it for release-range evals.
- api.github.com returned 403 from this environment; raw file + releases pages were the workaround.
- mddb `-merge` image = upstream tag + fork patches; always diff fork deltas against new upstream before assuming an upgrade is a tag bump — here 2.19.8 GO-050 upstreamed two patches we carried locally.
- Replication upgrade ordering is followers-first-then-leader and unclean leader stops force full snapshots — bake into any mddb rollout runbook.
