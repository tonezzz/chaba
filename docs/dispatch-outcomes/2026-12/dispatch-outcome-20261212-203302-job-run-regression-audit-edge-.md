# Dispatch outcome — jobrun-regress-audit-edge-upstreams-con01

## What the regression actually was

`audit-edge-upstreams` on con01 was not broken — exit=1 is its designed
signal for dead/degraded edge upstreams. The 83-run rc-streak (since
~2026-12-08) was a pile-up of real stale bindings left by migrations:

| Finding | Root cause | Fix applied |
|---|---|---|
| tony-omen serve :2299 → 127.0.0.1:9 dead | stray foreground `tailscale serve` process since Dec-08 | killed PID; mount gone |
| idc02 serve :8448 → 127.0.0.1:8377 dead | jack-enroll backend retired 2026-11-24, mount left | `tailscale serve --https=8448 off` (via ansible ad-hoc, needs become) |
| idc03 serve /apps/ha/ada-dev → :8005 dead | lane moved to omen (SYS-0151/OPS-1511), removal documented pending | mount removed; routes.yml mount commented RETIRED |
| idc03 serve :18443 → :18001 dead + idc02 or-panel degraded | spend-hook moved idc03→idc02 2026-12-06 (MEM-1879) | idc03 mount removed; idc02 serve :18443→127.0.0.1:18001 added; or-panel-api route repointed + Caddyfile redeployed/reloaded (healthz 200 e2e) |
| mn01 → 100.106.196.22:8377 dead | vms-snap dep-failed during xmeye-vms restart, never retried | `systemctl --user start vms-snap` — active, listening |
| idc02 caddy → idc03:11440 dead | embed-nest route live since 11-24 but bridge never deployed | deployed embed-nest-bridge.service on idc03 (canonical unit in ansible/files), wired into pool defer tier via new `pool.extra_defer_upstreams` in ssot.embed-pool.yml + embed-pool-render.py; converged via embed-pool-converge.yml |
| idc02 caddy → frigate:5000 dead | `expect_down: true` route (on-demand NVR) — audit had no expect_down awareness | patched scripts/audit-edge-upstreams.py to skip expect_down upstreams |
| idc02 caddy → idc03:11023 refused | transient; MDDB leader listening on recheck | self-resolved |

## Repo changes (commit 09e56fbdd3f on dispatch branch)

- `ssot.routes.yml`: or-panel-api → idc02:18443; ada-dev serve mount retired
- `ansible/files/idc02/web-srv/Caddyfile` + `stacks/web/public/apps/routes.json`: regenerated
- `ansible/files/idc03/user-units/embed-nest-bridge.service`: new canonical unit
- `ssot.embed-pool.yml` + `scripts/embed-pool-render.py` + `tests/ops/test_embed_pool_render.py`: `extra_defer_upstreams`
- `ssot.audit.hosts.yml`: embed-nest-bridge declared expected active on idc03
- `scripts/audit-edge-upstreams.py`: expect_down awareness
- `docs/ssot/jobs/infrastructure/2026-12-12-edge-upstream-regression-remediation.yml`: full job doc

## Verification

- `python3 scripts/audit-edge-upstreams.py --all` (patched script): **exit 0 — 111 ok, 0 dead, 0 degraded, 2 skipped**
- or-panel chain live-verified: web :8099 `/apps/or-panel/api/healthz` → 200
- embed-nest-bridge `/health` → 200 on 100.102.134.91:11440; pool `/health` shows it in defer_upstreams
- pytest: test_embed_pool_render (8) + test_audit_edge_upstreams (8) pass; pre-commit SSOT validation passed

## Incidents / notes

- **I caused a ~4 min outage on idc03:443**: `tailscale serve --https=443 /apps/ha/ada-dev off` removes the ENTIRE :443 web config, not just that path. All six remaining mounts were rebuilt with `tailscale serve --bg --set-path=` and verified 200 within minutes. Recorded in the job doc lessons.
- `tailscale serve --https=X <target>` runs foreground by default (that is what the omen stray was); persistent mounts need `--bg`.
- idc02 `tailscale serve` changes require root — used `scripts/ansible-run.sh ad idc02 -m command` (vault become).
- Until this merges and con01's chaba-repo-sync pulls it, the job runs the pre-patch script; every live finding is fixed so at most the frigate row can still fail in the interim.
- Worktree was GC'd mid-session; recreated via `git worktree add` on the same dispatch branch — no work lost.

lessons:
- `tailscale serve --https=443 <path> off` removes the whole :443 config — rebuild all mounts with `--bg --set-path=` to drop a single path.
- `tailscale serve --https=X <target>` is foreground by default; persistent mounts need `--bg`.
- embed-pool-shim env lives in the rendered zzzzzz drop-in (ssot.embed-pool.yml), not the base unit — base-unit Environment= edits are silently shadowed.
- ssot.routes.yml `expect_down` must be honored at every live-config probe layer, not just check-routes.py.
- idc02 tailscale serve needs root; use scripts/ansible-run.sh ad-hoc with become.
