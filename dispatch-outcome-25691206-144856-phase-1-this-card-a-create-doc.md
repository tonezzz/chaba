# dispatch outcome — embed-pool-control-plane Phase 1

## What changed (commit 91737574b08 on dispatch/25691206-144856-phase-1-this-card-a-create-doc)

Phase 1 of the embed-pool control plane (card embed-pool-control-plane / MEM-1881):

- **`docs/ssot/infrastructure/ssot.embed-pool.yml`** (new) — the registry.
  Every embed-capable host declared with `{tailnet_ip, port 11434,
  models[], gpu, role primary|overflow, enabled}`: tony-omen + idc02
  (primary, enabled), con01 (overflow, enabled), kk-mac (overflow,
  `enabled: false` — host offline, was the dead `127.0.0.1:11447` leg
  with 1878 consecutive failures), idc03-local + tony-dell + macbook
  (`enabled: false` with reasons — deliberate exclusion / wrong vector
  space + loopback bind / unverified). `pool.legacy_dropins` lists the 5
  hand-managed drop-ins the converge removes.
- **`scripts/embed-pool-render.py`** (new) — renderer in the
  systemd-governance.py pattern: enabled primaries →
  `EMBED_POOL_UPSTREAMS`, enabled overflows → `EMBED_POOL_DEFER_UPSTREAMS`,
  plus `EMBED_POOL_TIMEOUT_S`/`EMBED_POOL_DEFER_AFTER_MS` from SSOT.
  `--check` validates; `--host <h>` emits the drop-in plan JSON.
- **`ansible/playbooks/embed-pool-converge.yml`** (new) + `embed_pool_shim`
  inventory group (idc03) — writes `zzzzzz-embed-pool-ssot.conf` (sorts
  after all legacy env drop-ins), deletes the 5 legacy drop-ins,
  daemon-reload + restart via handlers, then asserts live `/health`
  membership == SSOT. Apply-gated on `embed_pool_apply=true`.
- **`scripts/ops/converge-check.py`** — registered
  `(embed-pool-converge.yml, idc03, embed_pool_apply)`; `.d/` paths keep
  it digest-only like systemd-governance.
- **Declare-verify symmetry**: `ssot.audit.hosts.yml` embed-pool-shim.service
  note rewritten to the rendered state + `related_ssot` entries;
  `ssot.jobs.yml` gained an `embed_pool:` block (shim is a persistent
  service, not a jobs entry); `ssot.index.yml` + ansible-change-procedure
  playbook_registry updated.
- **`tests/ops/test_embed_pool_render.py`** — 8 tests, all pass.
- **Trail**: `docs/ssot/jobs/infrastructure/2026-12-06-embed-pool-control-plane.yml`.
- **Phase 2 carded**: `embed-pool-capacity-aware-racing` (MEM-1883,
  backlog) — capacity producers + capacity-weighted racing.

## Verified

- `embed-pool-render.py --check` → OK (2 primaries, 1 overflow, 7 hosts).
- Rendered drop-in == live pool **minus** the dead kk-mac leg:
  primaries `100.75.102.88` + `100.123.163.11`, deferred `100.72.146.39`.
- `ansible-playbook playbooks/embed-pool-converge.yml --limit idc03`
  report mode: clean, all mutations skipped.
- `--check --diff -e embed_pool_apply=true`: diff shows exactly the 5
  legacy drop-ins → absent + new rendered drop-in; handlers/verify skip
  under check mode.
- pytest: new tests pass; converge-check + render-jobs suites pass
  (the `GeneratedTree` failure is the known pre-existing manifest drift
  on clean HEAD — unrelated, no jobs changed).

## NOT done (gate)

The live converge was **not applied** — it restarts embed-pool-shim.service
on idc03, the single funnel for all mddb embed traffic; production deploys
need explicit approval. To apply:

```
scripts/ansible-run.sh playbooks/embed-pool-converge.yml --limit idc03 \
  -e embed_pool_apply=true
curl -s http://100.102.134.91:11436/health   # expect no 127.0.0.1:11447
```

Consumer proof (card constraint): `/v1/vector-stats` depth trending down
on mddb leader :11023 + mddb-embed :11028 — check after the apply.

lessons:
- embed-pool-shim env lived in 5 stacked drop-ins where only the
  lexicographically-last file wins — "current config" required reading
  every file; a rendered single drop-in + legacy_dropins deletion list
  is the fix pattern (same as systemd-governance).
- systemd drop-in sort order matters: rendered file must sort AFTER
  legacy env drop-ins (`zzzzzz-` > `zzzzz-`) or the old values win.
- ansible handlers run after all tasks — verify tasks need
  `meta: flush_handlers` first, and must skip `ansible_check_mode` or
  --check --diff runs report false failures.
- Live ground truth beat SSOT notes: idc03 local ollama HAS bge-m3
  pulled (audit note was stale) — it's excluded by policy, not
  capability; always probe /api/tags before declaring models[].
