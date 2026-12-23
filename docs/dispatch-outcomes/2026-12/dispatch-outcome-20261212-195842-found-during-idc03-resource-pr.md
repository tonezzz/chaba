# Dispatch outcome — idc03-memory-guard drop-in Environment= dead config (MEM-2207)

Card: `idc03-memory-guard-drop-in-environment-i-351ac9`
Branch: `dispatch/20261212-195842-found-during-idc03-resource-pr` (2 commits, not pushed)

## What changed

Run 1 of this dispatch (rate-limited mid-flight) committed `ec22b55`; this run
finished the live apply and added `7b23115`.

- `ansible/playbooks/idc03-memory-guard.yml` — removed the four dead
  `Environment=` lines from the mddb `60-idc03-memory.conf` drop-in, fixed the
  stale mddb-cms comment (GOMEMLIMIT=2000→1500), added an ENV BOUNDARY header
  section stating quadlet env lives in `stacks/idc03/<svc>/<svc>.container`,
  and dropped masked `litellm.service` from `guard_units` (see below).
- `stacks/idc03/mddb/mddb.container` — `GOMEMLIMIT` 3000→2800MiB (the guard's
  intended value, kept below cgroup `MemoryHigh=3800M`), with boundary comment.
  Embeddings stay OFF — deliberately disabled 2026-12-07 after the embed storm;
  the gemini-ollama-proxy drop-in override was never going to apply anyway and
  the embed fleet is still degraded (mddb-cms embed calls timing out today).
  Restore block remains commented in the file.
- `ansible/playbooks/mddb-ops-maintenance.yml` — converge lane repointed from
  the deleted `ansible/files/idc03/` mirror to `stacks/idc03/mddb-ops/`
  (OPS-2071 single canonical); `ansible/files/idc03/mddb-ops.container` deleted.
- `docs/ssot/infrastructure/ssot.services.yml` — recorded the dead-env finding,
  synced mddb/mddb-cms image pins to `localhost/mddb:2.19.14-quantpersist`.
- `ansible/playbooks/idc03-memory-guard.yml` (commit `7b23115`) — removed
  `litellm.service` from `guard_units`: the unit has been **masked** on idc03
  since 2026-12-08 (MEM-1879 move to idc02; idc03 copy is the rollback path).
  `set-property` cannot target a masked unit and the play failed mid-run before
  its verify asserts. The litellm drop-in is still installed as the dormant
  bound for the unmasked rollback copy (its quadlet has no `Memory*` lines);
  live caps on idc02 are enforced by `stacks/idc02/litellm/litellm.container`
  itself (`MemoryMax=5G`, `MemorySwapMax=2G`).

## Live apply performed on idc03 (verified)

- `container-quadlet-converge.yml --limit idc03` — deployed mddb.container,
  daemon-reloaded. Only mddb.container changed; mddb-cms/mddb-ops quadlets
  were already identical to stacks canonicals.
- `systemctl --user restart mddb.service` — container recreated; `/health` 200,
  vector index rebuilt in ~50s.
- `mddb-ops-maintenance.yml` converge (run 1) — mddb-ops GOMEMLIMIT=1300MiB live.
- `idc03-memory-guard.yml --limit idc03` (approved run, twice) — live drop-ins
  rewritten without `Environment=` lines; final run `ok=18 failed=0`, all
  effective-cgroup asserts passed.

## Verified end state (`podman inspect .Config.Env`, ground truth)

| bank      | GOMEMLIMIT | GOGC | embedding                    | /health |
|-----------|------------|------|-------------------------------|---------|
| mddb      | 2800MiB    | 150  | OFF (deliberate, documented)  | 200     |
| mddb-cms  | 1500MiB    | 150  | ollama (quadlet config)       | **000 — wedged, see below** |
| mddb-ops  | 1300MiB    | 150  | n/a                           | 200     |

No guard drop-in under `~/.config/systemd/user/` contains `Environment=` anymore
(the only remaining hits are `mddb-vector-reindex.service.d/*`, a non-quadlet
oneshot where `Environment=` legitimately reaches the process).

## Follow-on finding handed to parent card

`mddb-cms.service` is functionally down: `/health` and `/v1/stats` time out at
30s. Its cgroup sits at ~2053MiB **above** `MemoryHigh=2048M` with
`memory.events high=2,949,027` throttle events since the 19:18 restart
(~850/s — permanent direct-reclaim). anon=2027MiB vs `GOMEMLIMIT=1500MiB`;
the 2.19.14-quantpersist non-heap footprint exceeds the 2026-11-27-era guard
caps. No oom_kill yet. Reported on
`idc03-resource-pressure-load-20-swap-9-4-afe9dc` — needs a cap-retune or
working-set decision; not changed here (resource-policy call, parent card scope).

## How to verify

```
ssh idc03 'for c in mddb mddb-cms mddb-ops; do podman inspect $c \
  --format "{{range .Config.Env}}{{println .}}{{end}}" | grep GOMEMLIMIT; done'
# expect: 2800MiB / 1500MiB / 1300MiB
scripts/ansible-run.sh playbooks/idc03-memory-guard.yml --check --diff --limit idc03
scripts/ansible-run.sh playbooks/container-quadlet-converge.yml --check --diff --limit idc03
# both should be no-ops now
```

## lessons:

- systemd drop-in `Environment=` on quadlet-generated units never reaches the
  container — `podman inspect .Config.Env` is the only ground truth; env belongs
  in the `.container` file under `stacks/<host>/<svc>/`.
- `systemctl set-property` fails hard on masked units — guard/unit lists go
  stale when services migrate; check `systemctl --user list-unit-files` for
  `masked` before assuming a curated list is still live (litellm masked
  2026-12-08 after the MEM-1879 idc03→idc02 move broke this playbook).
- Dispatch retry after a rate-limit kill: check `git log`/`git status` first —
  run 1 had already committed the repo half; only the live apply remained.
- `memory.events high` counter + `memory.current` vs `MemoryHigh` diagnoses a
  memory.high-throttled wedge faster than logs — mddb-cms showed ~2.9M high
  events and answered 000 on /health while `systemctl is-active` said active.
