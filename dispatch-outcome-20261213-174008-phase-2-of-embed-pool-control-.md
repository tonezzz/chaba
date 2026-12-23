# Dispatch outcome — embed-pool Phase 2: capacity-aware racing (MEM-1883)

Card: `embed-pool-capacity-aware-racing` — Phase 2 of embed-pool-control-plane.
Prior failures were all dispatch-admission/start failures (staged opencode
envelope unexecutable); no prior work existed. This run implemented the full
spec repo-side. Commit `5f85fb70fba` on
`dispatch/20261213-174008-phase-2-of-embed-pool-control-`.

## What changed

- **`scripts/embed/embed-pool-capacity-producer.py`** (new) — per-host
  producer in the nest-mgr publish pattern: measures `embed_ready`
  (ollama `/api/version` + bge-m3 in `/api/tags`), `load_per_core`
  (5m loadavg / cores), `queue_depth` (ESTABLISHED conns to the probe
  port via `/proc/net/tcp{,6}` — the shim's one-conn-per-call makes this
  the real in-flight queue). Reads `ssot.embed-pool.yml` for the raced
  `upstream` URL; `--probe` overrides the local endpoint for proxied
  legs. Publishes JSON record (contentMd + scalar meta) to MDDB
  collection `embed-pool-capacity`, key = ssot host name.
- **`scripts/nest/embed-pool-shim.py`** — capacity weighting: new env
  block (`EMBED_POOL_CAPACITY_*`, `EMBED_POOL_SAT_*`), daemon thread
  refetches the MDDB collection every TTL_S (30s); saturated
  (load/core ≥ 2.0 or queue ≥ 8) or `embed_ready=false` upstreams join
  each race tier 4s late instead of t=0 — same late-join mechanism as
  the defer tier. Dead-cooldown (`_alive`) is untouched and remains the
  hard floor; records stale >600s or missing = unknown = no penalty;
  all-penalized pool races everything; `CAP_URL` unset = feature off.
  `/health` gains a `capacity` block + per-upstream `cap_ok`; `_first()`
  proxies sort penalized upstreams last.
- **`docs/ssot/infrastructure/ssot.embed-pool.yml`** — new `pool.capacity`
  block (collection, mddb_url, cadence, thresholds) — the single
  declaration the renderer consumes.
- **`scripts/embed-pool-render.py`** — emits the 7 capacity env lines
  into the shim drop-in when `pool.capacity` is present.
- **`docs/ssot/infrastructure/ssot.jobs.yml`** — five `every: 2min`
  systemd jobs: `embed-pool-capacity-{tony-omen,idc02,con01,tony-dell}`
  on their hosts, `embed-pool-capacity-kk-mac` on idc03 probing the
  :11447 admission shim (kk-mac is macOS — no job host). idc03/macbook
  stay disabled → no producer. Generated units committed under
  `systemd/generated/`.
- **`tests/ops/test_embed_pool_capacity.py`** — 18 tests: doc parsing
  (contentMd + meta fallback), staleness, saturation thresholds,
  all-penalized fallback, `/proc/net/tcp` queue counting, producer
  collect shape, render env emission.
- **Trail doc** `docs/ssot/jobs/infrastructure/2026-12-13-embed-pool-phase2-capacity.yml`
  with apply/verify/rollback.

## Verification done

- `pytest tests/ops` — 450 passed; `embed-pool-render.py --check` OK;
  `render-jobs.py` regenerated cleanly (482 jobs).
- **Live producer run on idc02** published
  `embed-pool-capacity|idc02` = `{embed_ready:false (ollama down —
  matches shim dead-cooldown), load_per_core:1.46, queue_depth:0}`.
- Shim-side `_refresh_capacity` + `_cap_ok` exercised against live MDDB:
  idc02 correctly flagged not-ready; unknown upstreams pass.
- Consumer-proof baseline captured (card part c): leader :11023
  `queue.depth=3/1000`, mddb-embed :11028 `depth=0/4000` — trending
  target for post-deploy verification.

## NOT done (needs approval / next step)

- **No deploy**: units are declared+generated but not installed; the
  shim drop-in env is rendered but not converged. Activation = install
  the 5 timers on their hosts +
  `ansible/playbooks/embed-pool-converge.yml --limit idc03
  -e embed_pool_apply=true` (restarts embed-pool-shim — production
  mddb embed funnel). Card's done-when has no install-evidence fields,
  so the card will sit in review until a human/approved run installs —
  flagged in the trail doc.
- Phase 3 (dynamic join/leave) untouched per spec.

## How to verify

```
python3 scripts/embed-pool-render.py --check
python3 -m pytest tests/ops/test_embed_pool_capacity.py -q
python3 scripts/embed/embed-pool-capacity-producer.py --host idc02 --dry-run
# after apply:
curl -s http://100.102.134.91:11436/health | jq .capacity
```

lessons:
- embed_ready=false is a first-class capacity signal, not an error — idc02's ollama is down and the producer correctly publishes ready=false; dead-cooldown already parks hard failures, capacity weighting covers the "up but saturated" case it can't see.
- queue_depth via /proc/net/tcp ESTABLISHED-on-listen-port is dependency-free and works through ssh tunnels/admission shims — it counts whatever arrives at the probed port.
- This card's lane_envelope was ops-readonly/report-class but the spec is real code — ~15 dispatch attempts died on staged-profile admission before routing was switched to executor=devin; job-class cards shouldn't be staged into read-only report envelopes.
