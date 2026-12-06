# Dispatch outcome — mddb-21914-fleet-rollout

## What changed / was found

Executed the staged fleet rollout of `localhost/mddb:2.19.14-merge`
(fork branch `upgrade/2.19.14` in `~/CascadeProjects/mddb-fork`,
rebased onto upstream v2.19.14 with fork patches cherry-picked per
`docs/reports/2026-12-06-mddb-2.19.14-upgrade-eval.md`). All 5 banks
verified healthy on 2.19.14; replication converged at lag 0.

Deliverables:
- `docs/reports/2026-12-06-mddb-2.19.14-fleet-rollout.md` — full
  per-stage evidence, backup inventory, patch keep/drop decisions,
  watch items.
- Quadlet `Image=` pins → `2.19.14-merge` in 5 files (idc03 leader,
  idc03 cms, idc03 ops ansible file, idc02 embed, con01 follower) —
  committed in this worktree.
- Fork commits `078b9f1b` + `96e9c9f3` on `upgrade/2.19.14`
  (heartbeat wire-shape tolerance for followers-first rollout).
- Evidence comments posted per stage on card
  `mddb-21914-fleet-rollout`.

## Result

PASS — all stages green:

1. cms :11027 — healthy, probes pass, 404 semantics confirmed.
2. ops :11026 — healthy, write latency in baseline band,
   FREELIST_SYNC honored.
3. idc02 embed :11028 — embed round-trip hit 0.80; index rebuilt
   (~35min background); queue `dropped:0` under provider outage.
4. con01 follower — upgraded pre-leader, one-time full snapshot
   (expected), tail-resumed, lag 0.
5. leader :11023 — clean stop, `.meta` sidecar created, follower
   resumed TAIL not snapshot, confirmed_lsn = leader_lsn =
   267912804, heartbeat_capable true, stats 264k docs/66 cols.

Pre-upgrade backups verified on every bank (container `/v1/backup`
plus host-side gz copies in `~/mddb-backups/`). `2.18.10-merge`
images retained everywhere for instant rollback.

## How to verify

- `curl http://idc03.taila0626a.ts.net:11023/v1/health` → version
  2.19.14; same for :11026, :11027, idc02:11028, con01:11123.
- `curl http://con01.taila0626a.ts.net:11123/v1/replication/status`
  → connected, lag 0, healthy.
- Rollback per bank: repin quadlet `Image=localhost/mddb:2.18.10-merge`,
  `systemctl --user daemon-reload && systemctl --user restart <unit>`.

## Notes / watch items

- Embed provider (proxy :11436) was degraded fleet-wide during the
  rollout — pre-existing, unrelated to upgrade; new queue parked
  instead of dropping (`dropped:0`), breaker/fail-fast kept writes
  fast.
- An `idc03-memory-guard` ansible run restarted the leader mid-rollout;
  followers tail-resumed cleanly (validates LSN persistence).
- idc02/idc01 disk pressure and stale `mddb-ops:11025` backup entry
  noted in the report; BUSL licence flag and idc01 2.15.4 pair remain
  open follow-ups.

lessons:
- Fork heartbeat bool on proto field 8 collides with upstream `term` — mixed-version replication needs wire-shape tolerance in the NEW follower, not just matching protos.
- `podman` SIGTERM on mddb with FREELIST_SYNC stops in <1s; a 10s systemd TimeoutStopSec is plenty — unclean stops only happen when something SIGKILLs.
- `/v1/backup` on multi-GB DBs: the in-container integrity check can stall for many minutes; pulling the staged `.tmp` file and gzipping host-side is faster and equally consistent.
- Upstream 2.19.x subsumes most fork replication fixes (GO-050) — diff each patch against rewritten files before porting; only heartbeat semantics and embed-queue policy needed manual ports.
- `vector-stats`/`stats` counts lag boot by minutes on large DBs (`countsPending:true`) — don't misread `docs 0` as data loss.
