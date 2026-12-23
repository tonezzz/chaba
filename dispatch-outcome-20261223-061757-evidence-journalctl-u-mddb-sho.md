# Dispatch outcome — embed-pool-shim dead-upstream marks never recover

Card: `embed-pool-shim-dead-upstream-marks-neve-ba5d78`
Branch: `dispatch/20261223-061757-evidence-journalctl-u-mddb-sho` (commit `9aeb6b1f24a`)

## What was found

Live `/health` on idc03 :11436 confirmed the card's config: 1 primary
(`http://100.75.102.88:11434` = tony-omen), 5 deferred upstreams
(idc02, con01, kk-mac admission shim, dell tunnel, embed-nest-bridge),
`timeout_s=16`, `defer_after_ms=2500`, capacity weighting enabled.

Root cause in `scripts/nest/embed-pool-shim.py`: **park marks
(`dead_until` / `slow_until`) could only clear by *winning* an
`/api/embed` race.** `_record(u, ok=True)` is the only path that zeroes
them, and race losers are cancelled via `stop.set()` +
`_abort_inflight` and deliberately not recorded. A healthy upstream that
is slower than the current winner gets aborted before it can record a
win, so `consec >= DEAD_AFTER` persisted indefinitely — its post-cooldown
"half-open" retry was just another normal race entry it kept losing.
One unlucky timeout re-parked it for another 60s. With the sole primary
(tony-omen) saturated and deferred members parked or timing out, every
race ran to the 16s deadline → 504 ×478/3h until a restart cleared the
in-memory marks (post-restart idc02 won in 5.1s).

Secondary gap: when capacity marks **every** alive primary penalized,
`_split_by_capacity` collapses to "race all" but deferred upstreams
still waited the full `DEFER_AFTER_S` (2.5s) behind doomed primaries.

## What changed (commit 9aeb6b1f24a)

- `scripts/nest/embed-pool-shim.py`
  - New `_probe_loop`/`_probe_pass`: every `EMBED_POOL_PROBE_INTERVAL_S`
    (default 30s) the shim fires one tiny `/api/embed`
    (`{"model": EMBED_POOL_PROBE_MODEL=bge-m3:latest, "input":"ok"}`,
    `EMBED_POOL_PROBE_TIMEOUT_S=12`) at the next parked upstream,
    round-robin. A 2xx clears `dead_until`+`slow_until`+`consec`+`slow`;
    a failure re-parks via `_record`. At most one probe per pass —
    negligible load.
  - `_race`: when capacity marks every alive primary penalized, deferred
    upstreams spawn at t=0 instead of after `DEFER_AFTER_S` — saturated
    primary yields to the healthy overflow tier. No-op when `CAP_URL`
    unset or any primary is preferred.
  - `_call` gained `timeout=` param; `/health` exposes
    `probe_interval_s`/`probe_timeout_s`/`probe_model`.
- `tests/embed/test_pool_shim_defer.py`: +5 regression tests
  (`SaturatedPrimaryYield` ×2, `ProbeRecovery` ×3).
- `docs/ssot/infrastructure/ssot.embed-pool.yml`: documented probe envs
  (script defaults; renderer emits no probe env yet) + yield behavior.
- `docs/ssot/jobs/mddb/2026-12-23-embed-pool-shim-park-mark-recovery.yml`:
  full root-cause + deploy note trail.

## Verification

- `python3 -m unittest tests.embed.test_pool_shim_defer
  tests.ops.test_embed_pool_capacity` → **31 tests, OK** (was 26 before;
  +5 new).
- Pre-commit SSOT validation + ssot-optimize gate: passed.
- Live pool is currently healthy post-restart (idc02 winning defer-tier
  races, last_ms ~6.9s); the fix activates on next
  `systemctl --user restart embed-pool-shim` after merge+repo-sync —
  the running process keeps old code until then (noted in job trail).

spec_coverage:
  - item: "Evidence: journalctl 504s x478/3h, :11436 504 at timeout_s=16 while direct idc02 succeeded; pool config omen-only primary + deferred tier; restart resolved via idc02 in 5.1s"
    status: done
    note: "Evidence confirmed against live /health (1 primary, 5 deferred, timeout 16, defer 2500ms); root cause identified in shim mark-recovery path."
  - item: "dead-upstream marks should auto-recover (probe/retry)"
    status: done
    note: "_probe_loop/_probe_pass — parked upstreams get a direct tiny embed every 30s; 2xx clears all park marks independent of race wins."
  - item: "saturated primary should yield to healthy deferred upstreams"
    status: done
    note: "_race fires deferred tier at t=0 when every alive primary is capacity-penalized."

lessons:
  - "embed-pool-shim park marks (dead_until/slow_until) cleared ONLY by winning a race — a healthy-but-slower upstream lost every race to abort and could never recover; fixed with a half-open prober (EMBED_POOL_PROBE_INTERVAL_S=30)."
  - "Race losers are cancelled on purpose and record nothing — correct for failures, but it also means 'eligible again after cooldown' is not a real half-open probe; don't assume cooldown expiry = recovery."
  - "When ALL alive primaries are capacity-penalized, deferred upstreams now join at t=0 — check /health capacity.records before assuming defer_after_ms is the only gate."
  - "embed-pool-shim runs from the host's exec checkout — code merges need `systemctl --user restart embed-pool-shim` on idc03 to take effect; repo-sync alone doesn't reload the process."
