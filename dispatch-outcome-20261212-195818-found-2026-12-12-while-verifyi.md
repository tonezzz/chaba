# Dispatch outcome — mn01-podman-conmon-k8s-file-logtag-crashloop

## Verdict: already fixed upstream (no-op verification)

The reported crash-loop was real, but it was already diagnosed and fixed
earlier the same day (2026-12-12 ~17:28 +07) by the mcp-fleet sweep
dispatch. Evidence trail:

- Job doc: `docs/ssot/jobs/infrastructure/2026-12-12-mcp-fleet-sweep-omen-dns-mn01-quadlets.yml`
  (card `mcp-fleet-open-findings-omen-probe-fails-55fbd5`) records the same
  root cause — conmon 2.1.13 rejects `--log-tag` for `k8s-file` — and the
  fix: `LogDriver=journald` added to the two affected quadlets.
- Fix commit: `c0853539a56` "mcp-fleet sweep: fix omen probe fails, mn01
  quadlet crash-loop, devin lane coverage" — present in this worktree;
  `stacks/mn01/{google-home-mcp,notebooklm-mcp}/*.container` both carry
  `LogDriver=journald` (line 7).

## Live verification on mn01 (via ssh, read-only checks)

- `systemctl --user`: `google-home-mcp.service` and
  `notebooklm-mcp.service` both `active/running`,
  ActiveEnterTimestamp 2026-12-12 17:28:47 +07, NRestarts frozen at 2508
  (no new churn since the fix).
- `podman ps`: both containers "Up 3 hours"; the other three mn01
  containers (icloud-mcp, xmeye-vms-vnc, mn-ha-dev) up 3 days, healthy.
- All 5 files in `~/.config/containers/systemd/*.container` carry
  `LogDriver=journald` — no other rootless quadlet is silently affected.
- Endpoint check: `POST http://100.106.196.22:8004/mcp` → 200 OK
  (journal shows successful MCP initialize/tools-list from fleet clients;
  bare GET → 400 is correct MCP streamable-HTTP behavior, not a fault).
- `podman inspect` confirms `LogConfig.Type=journald`, empty tag.

## Root cause recap (for the record)

`~/.config/containers/containers.conf` on mn01 sets
`log_driver = "k8s-file"` + `log_tag = "{{.Name}}/{{.ID}}"` (Ansible-managed).
podman 5.7.0 passes `--log-tag` to conmon 2.1.13, whose k8s-file driver
rejects it → `Main process exited status=126`, crash-loop ~2500 restarts
since ~2026-12-07/09. Same failure class as OPS-1514 on tony-dell.

## What changed

Nothing — zero commits. This card duplicated a finding already fixed and
verified by the earlier sweep. Posted card comms with the verification
evidence and a `no-op:` marker for the merge-sweep gate.

## How to verify

- `ssh mn01 'systemctl --user status google-home-mcp notebooklm-mcp'` →
  active (running), NRestarts static.
- `curl -X POST http://100.106.196.22:8004/mcp` → 200/4xx-with-body, not
  connection-refused.
- `ssh mn01 'grep -L LogDriver ~/.config/containers/systemd/*.container'`
  → empty output.

## Follow-up already carded

`mn01-containers-conf-k8s-file-log-driver-d5ed5d` (queued for dispatch)
covers the residual footgun: the global `containers.conf` default remains
k8s-file+log_tag, so any future quadlet without an explicit
`LogDriver=journald` will crash-loop again. Decision needed there:
flip global default to journald vs drop `log_tag` vs rely on
per-quadlet overrides.

lessons:
- This card was a duplicate capture of a finding fixed hours earlier by a sibling dispatch — check `docs/ssot/jobs/` for same-day job docs before treating a "found" card as new work.
- mn01's crash-loop was already resolved at 17:28 via `LogDriver=journald` quadlet overrides; the global containers.conf footgun is deliberately split onto its own card (mn01-containers-conf-k8s-file-log-driver-d5ed5d) — don't re-fix it here.
- Bare `GET /mcp` returning 400 is correct streamable-HTTP MCP behavior; verify with POST or journal 200s before declaring an endpoint broken.
