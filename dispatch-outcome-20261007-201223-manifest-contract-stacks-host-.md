# dispatch 20261007-201223 — manifest contract + stack-preflight + retrofit

## What changed

**`scripts/stack-preflight.py`** — completed the manifest contract. New
gates/fields:

- `ports[]` (`addr:port[/udp]` or bare `port`): for each declared socket,
  `ss` on the host reports **free** (ok), **held by own unit** (ok —
  pid→cgroup resolution, or `systemctl --user is-active` fallback for
  userns-hidden rootless-podman sockets), or **held by a foreign
  unit/proc** → FAIL naming the owner. `PublishPort=` in sibling
  `*.container` files is auto-derived too.
- `unit:` field (default `<id>.service`) drives ownership checks.
- `status: retired` manifests gate that the unit stays down — used for
  the masked idc01 mddb leader tombstone.
- New `vol:<podman-volume>` requires type; `state:` now reports
  `present` vs `created`; `--all` sweeps every `stacks/*/*/stack.yml`.
- Fixed a crash (loop var shadowed the manifest path).

**Retrofit manifests added** (repo = canonical stack state):

- `stacks/idc02/mddb/` — first idc02 stack dir. Quadlet copied from live
  with the inline replication secret swapped for
  `EnvironmentFile=%h/.config/secrets/mddb.env` (idc01 convention);
  stale live Description noted.
- `stacks/idc02/caddy-edge/` — quadlet + manifest (wildcard :80/:443,
  `tony-ha.surf-thailand.com` → tailnet backends).
- `stacks/idc01/caddy-edge/stack.yml` — standby twin.
- `stacks/idc01/mddb/stack.yml` — `status: retired` tombstone.
- `ports:` backfilled on all 16 pre-existing manifests.

**Live-host changes** (minimal, reversible):

- idc02: created `~/.config/secrets/mddb.env` (600) by extracting the
  secret on-host — value never printed or copied. Live unit untouched.
- idc03: removed stray empty dir `~/podman volume ollama-data` (created
  by the earlier sweep's mkdir-on-non-path bug; manifest now uses `vol:`).

## Result

- `python3 scripts/stack-preflight.py --all` → **20/20 PASS**, including
  `--apply-verify` on new manifests (idc02 mddb health+follower verified).
- Negative test: a fake manifest declaring `127.0.0.1:8001` on idc03 fails
  `held by ada-pi-pwa.service`, exit 1.
- `ssot-validate-all.mjs`: 1644/1644 valid, 0 errors.
- Trail: `docs/ssot/jobs/infrastructure/2026-10-07-stack-manifest-contract.yml`.

## Verify

```
python3 scripts/stack-preflight.py --all                # 20/20 PASS
python3 scripts/stack-preflight.py stacks/idc02/mddb/stack.yml --apply-verify
```

## Not done / follow-ups

- idc02's `camwall-edge`, `mddb-ops`, `open-jev`, `ada-lab` have no
  manifests (outside card's retrofit list).
- Live idc02 `mddb.container` keeps its inline secret + stale
  Description until a real redeploy from the repo copy.
- Remaining 7-gate legs (units-in-repo check, SSOT-row check, drift-audit
  leg) are not yet automated in preflight.
