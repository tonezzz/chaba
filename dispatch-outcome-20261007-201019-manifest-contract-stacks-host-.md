# dispatch 20261007-201019 — manifest contract + stack-preflight retrofit

Card: `service-onboarding-standard` (adopted by Tony 2026-10-07: "Yes — adopt + start retrofit").

## What changed

**scripts/stack-preflight.py** — completed the contract the spec required:

- **Ports-free gate** (was missing): collects host ports from manifest
  `ports[]` (`"8080"`, `"ip:8080"`, `"53/udp"`) plus `PublishPort=` lines in
  `*.container` quadlets in the same dir, then `ss` on the host. Free -> ok.
  Bound -> ok only when the service's own unit (`unit:` field, default
  `<id>.service`) `is-active=active` — i.e. re-deploy of a live service.
  Bound with the unit down -> FAIL (squatter).
- **`status:` semantics**: `deployed` (all gates), `standby` (all gates,
  verify skipped, ports expected free), `retired` (single gate — unit must
  NOT be active; used for the masked idc01 leader).
- **Sweep mode**: pass a directory (`stacks`, `stacks/idc03`) to walk every
  `stack.yml` — the drift-audit leg of the standard.
- Host reachability cached per run; `state` gate now reports `present` vs
  `created` instead of always printing "created".

**New manifests (retrofit list now complete)**:

- `stacks/idc02/mddb/` — `stack.yml` + `mddb.container` pulled verbatim
  from live (units-in-repo gate; repo convention keeps
  `MDDB_REPLICATION_SECRET` inline — same as idc01/idc03).
- `stacks/idc01/caddy-edge/stack.yml` — standby edge, ports 80/443.
- `stacks/idc01/mddb/stack.yml` — `status: retired` for the masked old
  leader; documents never-unmask (dual leaders fork the stream).
- `stacks/mn01/ada-ha-tony/stack.yml` + `ada-ha-michael/stack.yml` —
  `status: standby` (units installed, disabled+inactive; caddy proxies to
  idc03 primaries).

**Docs**:

- `docs/ssot/jobs/infrastructure/2026-10-07-service-onboarding-standard.yml`
  — the adopted 7-gate standard, full manifest contract, port-gate
  semantics, deploy order ("manifest first, preflight green, then units"),
  retrofit record, and the not-yet-retrofitted candidate list.
- `docs/ssot/ssot.windsurf.common.md` — short "Service manifests" block
  under Deploy Discipline so every future session sees the rule.
- `docs/ssot/infrastructure/ssot.secrets.yml` — fixed two drifted
  mddb-replication-secret slots found while writing manifests: idc03 uses
  `~/.config/secrets/mddb-follower.env` (not mddb.env), idc02 carries the
  secret inline in `~/.config/containers/systemd/mddb.container` (the
  documented mddb.env does not exist there).

## Result

`python3 scripts/stack-preflight.py stacks --apply-verify` → **21/21
manifests green** (secrets exist, requires edges connect, state dirs
present, ports correctly attributed to owning units, verify passes on
every deployed service).

## Drift observed (not fixed — recorded in the jobs yml)

- idc02 mddb quadlet `Description` says "follower of idc01" — cosmetic;
  `MDDB_REPLICATION_LEADER_ADDR` correctly points at idc03.
- idc02 `100.123.163.11:11025` is bound by a `rootlessport` publisher not
  declared by the mddb unit — flagged in the manifest for follow-up.

## How to verify

```bash
python3 scripts/stack-preflight.py stacks                # sweep, expect 21/21
python3 scripts/stack-preflight.py stacks/idc02/mddb/stack.yml --apply-verify
git status                                              # new stack.yml files + preflight diff
```
