# Dispatch outcome — test-embed-pool-render-stale-dead-hosts

## What was wrong
`tests/ops/test_embed_pool_render.py` pinned the embed-pool membership as of
2026-12-06 (two primaries, only con01 overflow, kk-mac/tony-dell dead). Since
then `docs/ssot/infrastructure/ssot.embed-pool.yml` changed deliberately:

- idc02 demoted primary → overflow (MEM-1880, CPU load)
- kk-mac re-enabled 2026-12-08 via `upstream: http://127.0.0.1:11447`
  (kkmac-admission-shim) — the test's "dead host" `127.0.0.1:11447` now
  legitimately renders
- tony-dell re-enabled 2026-12-07 via `upstream: http://127.0.0.1:11446`
  (ssh tunnel) — its tailnet bind must still not render
- idc03 stays `enabled: false` (local exclusion), macbook stays disabled

Result: 4 of 8 tests failed on master — `test_enabled_membership`,
`test_disabled_hosts_never_render`, `test_plan_shape_for_shim_host`,
`test_validation_catches_enabled_without_pool_model` (tony-dell was
already enabled, so the fixture flip was a no-op).

## Fix (commit 949faf7fffc on dispatch/20261212-200910-test-embed-pool-render-fast-ga)
Reconciled the test with current SSOT intent — the SSOT was right, the test
list was stale:

- primaries = `[http://100.75.102.88:11434]` (tony-omen only)
- overflows = idc02, con01, `127.0.0.1:11447` (kk-mac shim), `127.0.0.1:11446`
  (tony-dell tunnel)
- dead-host list now covers only truly-absent URLs: idc03 local
  (`100.102.134.91:11434`), macbook (`100.77.76.112`), and the tailnet binds
  of override-routed hosts (`100.108.217.17`, `100.68.142.13`)
- validation fixture switched to `macbook` (the only `enabled: false` host
  lacking bge-m3)

## Verify
```
python3 -m pytest tests/ops/test_embed_pool_render.py -q   # 8 passed
```
Commit went through the pre-commit fast gate cleanly (no `--no-verify`).

## Lessons
- Tests that pin live-pool membership go stale every time ssot.embed-pool.yml
  host flags/roles change — the SSOT is the SSOT; when a pool member is
  re-enabled the "never renders" list must be re-derived, not patched ad hoc.
- Fixture pick for "enabled host missing model" validation: choose a host
  that is currently `enabled: false` — flipping an already-enabled host is a
  silent no-op and the assertion fails for the wrong reason.
