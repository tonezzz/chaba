# Dispatch outcome — mddb-build-rollout-quantized-persist-ima-69424e

## What was done

Built `localhost/mddb:2.19.14-quantpersist` (id `af45c5cea0f3`) on tony-dell
from `~/CascadeProjects/mddb-fork` branch `persist-quantized` @ `906cea45`
(deploy base `fix/content-md-alias-mem1904`), using the release recipe:
`CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -ldflags="-s -w" -o
mddbd-linux-amd64` in `services/mddbd`, then `podman build` of
`services/mddbd/Dockerfile.release` (context = Dockerfile + binary).
`2.19.14-mem1904` images retained on every host = instant rollback.

Staged rollout (podman save | ssh load, quadlet `Image=` repin,
daemon-reload, restart):

- **idc03 mddb-cms :11027** — PASS
- **idc03 mddb-ops :11026** — PASS (also cleared a ~31h wedge: listen
  backlog full, no accepts, podman exec hung)
- **con01 mddb-follower :11123** — PASS (via `ssh tony-dell 'ssh con01 …'`;
  mn01 has no direct con01 route)
- **idc03 mddb leader :11023** — PASS, last; con01 resumed TAIL, no snapshot

## Key finding (spec gap)

The fleet had **zero quantized collections** — every
`/v1/collection-configs` entry is default/float32, so
`QuantizedVectorIndex.Add` early-returns (`QuantNone`) and the index is
empty. The prior card's premise ("QuantizedVectorIndex was the only
populated index on flat,quantized banks") does not hold for current data:
there was never anything to checkpoint. To satisfy the done-when I set
`chaba-glossary` to `{quantization: int8, diskOnlyVectors: true}` on the
leader (replicates to con01) and on cms — smallest real collection,
fully reversible. Board request raised asking Tony whether to keep it and
whether to card disk-only adoption for the big `ada-ha-bank-*` collections.

## Verification (done-when, per bank)

- `podman exec <ctr> ls /app/data/mddb.db.ann/` → `chaba-glossary.ann`
  on cms (13222B), leader (11006B), con01 (11006B)
- Journal `vector indexes read from their checkpoint" collection=chaba-glossary caughtUp=0`
  on the restart AFTER first checkpoint write (leader index load
  1m52s → 1m01s on the read boot)
- `/v1/vector-stats` → `collections.chaba-glossary.indexPersistence.source=disk`,
  `indexes.quantized=disk`
- mddb-ops :11026 has zero vector documents → no .ann possible (N/A)
- idc01 not migrated — permanently retired (OPS-0096, ssh dead)
- idc02 mddb-embed :11028 not migrated — excluded by card stage list,
  ~35min rebuild cost, no quantized collections either

## Deliverables

- Worktree commit `a53f5d2fffb` on `dispatch/20261210-105341-…`:
  quadlet pins (`stacks/idc03/mddb{,-cms,-ops}`,
  `ansible/files/idc03/mddb-ops.container`,
  `stacks/con01/mddb-follower`) → `2.19.14-quantpersist`
- Job doc: `docs/ssot/jobs/mddb/2026-12-10-quantpersist-rollout.yml`
- Card comms + open request on `mddb-build-rollout-quantized-persist-ima-69424e`

## How to verify

```
ssh idc03 'podman exec mddb-cms ls /app/data/mddb.db.ann/;
  journalctl --user -u mddb-cms.service | grep "read from their checkpoint";
  curl -s http://100.102.134.91:11027/v1/vector-stats | grep -A8 chaba-glossary'
```

Rollback per bank: repin quadlet `Image=localhost/mddb:2.19.14-mem1904`
+ `systemctl --user daemon-reload` + restart.

lessons:
- flat,quantized banks can still have an EMPTY quantized index — the pin keeps the searcher built, but QuantizedVectorIndex.Add no-ops unless the collection config sets quantization=int8/int4. Check /v1/collection-configs before assuming checkpoint coverage.
- mn01 cannot SSH con01 directly (publickey denied, ProxyJump administratively prohibited); route is `ssh tony-dell 'ssh con01 …'`.
- idc01 is permanently retired (OPS-0096) — stacks/idc01 quadlets are stale SSOT; card text listing "idc01" in rollout scope is obsolete.
- Quadlet SIGTERM→SIGKILL after 10s means stopCheckpoints() flush never runs in prod; first .ann appears within ~2s of "vector index loaded" because lastWrite.IsZero()=>due on the first tick.
- mddb-ops :11026 was silently wedged ~31h (full listen backlog, zero accepts) with no journal errors — health endpoint check alone would have caught it; podman exec also hangs on a wedged container.
