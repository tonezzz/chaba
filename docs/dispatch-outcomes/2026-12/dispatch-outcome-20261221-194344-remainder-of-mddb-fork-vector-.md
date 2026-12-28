# Dispatch outcome — remainder of mddb-fork-vector-skip-embed-skip-collections (deploy)

Spec-gap dispatch covering the single uncovered item: **deploy** — build
image, repin quadlet, restart mddb-cms, verify journal/health/search/
vector-stats. Executed end-to-end on 2026-12-21 ~19:44–20:00 +07.

## What changed

- **Image built** on tony-dell from worktree
  `~/CascadeProjects/mddb-fork-wt-vectorskip` @ `00554d29`
  (`feat/vector-skip-embed-skip-collections`, contains writegate tip
  38e1a9d0 + embed-storm-resilience base):
  `CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -ldflags="-s -w"`
  → `services/mddbd/mddbd-linux-amd64` (38 MB, `strings` verified
  `MDDB_VECTOR_SKIP_COLLECTIONS`), then
  `podman build -t localhost/mddb:2.19.14-vectorskip --build-arg TARGETARCH=amd64 -f Dockerfile.release .`
  → image `ad72a781e1e0` (86 MB, `mddbd version 2.19.14` verified).
- **Shipped** `podman save | ssh idc03 podman load` — loaded on idc03.
- **Repinned** `Image=` in live
  `~/.config/containers/systemd/mddb-cms.container` (pre-edit backup at
  idc03:`/tmp/mddb-cms.container.bak-20261221`) and canonical
  `stacks/idc03/mddb-cms/mddb-cms.container`; `daemon-reload` +
  `systemctl --user restart mddb-cms` at 19:48:51+07.
- **Chaba commit** `c0f1924769b` on `dispatch/20261221-194344-...`:
  quadlet repin + trail doc
  `docs/ssot/jobs/mddb/2026-12-21-mddb-vector-skip-embed-skip.yml`
  updated to `status: deployed-verified` with full evidence.

## Result — verified live

Restarted into `localhost/mddb:2.19.14-vectorskip`. Journal + endpoints:

- `19:51:45` `collections excluded from the vector index by the skip
  list; stored vectors untouched collections=[job-runs]`
- `19:52:10` `vector index loaded documents=22574 collections=19
  elapsed=1m43.8s` — vs the 18:47 boot on writegate:
  `documents=354294 collections=20 elapsed=3m29.4s`. Zero job-runs
  vector-load work; no `built from the stored vectors` line for
  job-runs (absent from load entirely).
- `GET /health` → 200 in ~16 ms.
- `POST /v1/search` job-runs `query:""` + `filter:{ts:{gte:...}}`
  (the consumer pattern in `scripts/lib/jobruns.py`) → 200 in ~10 s.
- `/v1/vector-stats` after stats walk: `index_ready=true`,
  job-runs `embedded_documents=0, total_chunks=0,
  total_documents=586770` — stored docs kept, vector counts zeroed.

## Context / notes

- Deployed while :11027 was **already write-wedged** — the wedge
  watchdog's `/v1/add` canary had been timing out since ~19:10 and both
  probes failed at 19:46. Restart is the documented wedge recovery, the
  dispatch explicitly owned this deploy item, and rollback is one repin
  away (`localhost/mddb:2.19.14-writegate` retained on idc03).
- Fork branch `feat/vector-skip-embed-skip-collections` @ `00554d29` is
  pushed to github fork + tony-dell remotes but **not merged to
  fork/main** (`f080ccb1`) — merge status belongs to the parent card,
  outside this spec-gap's deploy item.
- Side-finding carded: `mddb-cms-stats-ttl-live-canonical-drift`
  (MEM-2943, backlog) — live quadlet `MDDB_STATS_TTL=86400` vs canonical
  `3600` (canonical change 2026-12-18 never reached live); left live
  value untouched.
- Pre-existing, unrelated: ollama embed API (:11436) returning 504s
  during post-restart catch-up; embed jobs requeue per writegate design.

## How to verify

1. `ssh idc03 'journalctl --user -u mddb-cms --since "19:49" | grep
   "skip list"'` → `collections=[job-runs]`.
2. `podman ps` on idc03 → image `localhost/mddb:2.19.14-vectorskip`.
3. `curl http://100.102.134.91:11027/v1/vector-stats` → job-runs
   `embedded_documents: 0`.
4. Canonical pin: `grep Image= stacks/idc03/mddb-cms/mddb-cms.container`
   → `localhost/mddb:2.19.14-vectorskip`.

## spec_coverage

```yaml
spec_coverage:
  - item: "deploy: build image (writegate precedent: go build + podman build Dockerfile.release on tony-dell, save|load to idc03)"
    status: done
    note: "localhost/mddb:2.19.14-vectorskip ad72a781e1e0 built @00554d29 on tony-dell worktree, loaded on idc03, version-verified"
  - item: "repin quadlet (live ~/.config/containers/systemd/mddb-cms.container + canonical stacks/idc03/mddb-cms/mddb-cms.container)"
    status: done
    note: "Image=localhost/mddb:2.19.14-vectorskip both places; daemon-reload; commit c0f1924769b"
  - item: "restart mddb-cms"
    status: done
    note: "systemctl --user restart 19:48:51+07; active on new image; startup complete 19:50:28"
  - item: "verify journal: job-runs ABSENT from vector load (skip-list line, no 'built from the stored vectors' for job-runs)"
    status: done
    note: "19:51:45 skip line collections=[job-runs]; 19:52:10 load documents=22574 collections=19 (was 354294/20)"
  - item: "verify /health + /v1/search job-runs meta-filtered listing 200"
    status: done
    note: "health 200/16ms; search query=''+filter{ts:gte} 200/~10s (jobruns.py consumer pattern)"
  - item: "verify /v1/vector-stats no longer counts job-runs documents"
    status: done
    note: "job-runs embedded_documents=0 total_chunks=0 total_documents=586770; index_ready=true"
  - item: "parent-card items (fork code change, env-driven config, unit tests) — delivered by earlier dispatch 20261221-184400, not re-done here"
    status: done
    note: "eb84aad3+9cf3b79b+00554d29 on feat/vector-skip-embed-skip-collections; see dispatch-outcome-20261221-184400-goal-in-the-mddb-fork-checkout.md"
```

lessons:
- mddb Dockerfile.release COPYs a prebuilt `mddbd-linux-${TARGETARCH}` binary from the build context — `go build -o mddbd-linux-amd64` inside services/mddbd first, then `podman build --build-arg TARGETARCH=amd64 -f Dockerfile.release .` from that dir.
- /v1/vector-stats returns `collections:{}` + `statsPending:true` for minutes after restart on idc03 — poll until the key disappears before judging per-collection counts.
- job-runs /v1/search only answers in reasonable time WITH the consumer meta-filter (`filter:{ts:{gte}}`); bare query="" scans 586k docs and can exceed 30s under load — test the real consumer pattern.
- Live quadlets on idc03 are hand-maintained, NOT rendered from stacks/ — repo and live drift independently (found MDDB_STATS_TTL 86400-vs-3600 drift this way; carded MEM-2943).
- Deploying during an active wedge is sometimes the right call: :11027 was already failing write canaries, restart is the documented recovery, and the vectorskip image strictly reduces restart cost.
