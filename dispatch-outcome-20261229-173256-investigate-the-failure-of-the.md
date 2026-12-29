# Dispatch outcome — timer-alert-idc02-caddy-inode-watch

## What happened

`caddy-inode-watch.service` on idc02 (user oneshot, fired every 5 min by
`caddy-inode-watch.timer`) failed `203/EXEC` on every run since first fire
2026-12-26 21:14 (~570 failures). Two stacked defects, both fixed live on
idc02 at ~17:33 +07 on 2026-12-29:

1. **ExecStart path wrong** — unit pointed at
   `/usr/local/bin/caddy-inode-watch`, which never existed. Script lives
   at `~/.local/bin/caddy-inode-watch` (installed 21:16, two minutes after
   the first failure — path baked wrong from birth). Repointed to
   `ExecStart=%h/.local/bin/caddy-inode-watch` + `daemon-reload`.
2. **Watch target stale** — even with the right path the script watched
   `~/CascadeProjects/chaba-tony-dell/stacks/web` (leftover from an
   abandoned directory-bind-mount plan). `web.service` actually
   bind-mounts `~/web-srv/caddy/Caddyfile` single-file ro, so the watchdog
   would have silently no-opped forever. Repointed `CA_FILE`/`CA_DIR` to
   `/home/tony/web-srv/caddy/`, reset the inode state file.

Backups on-host: `caddy-inode-watch.service.bak-20261229`,
`caddy-inode-watch.bak-20261229` (both under the respective dirs).

## Verified

- Manual `systemctl --user start` → `ExecMainStatus=0`; journal shows
  "Caddyfile inode changed: -> 3974263" (first-seen baseline → designed
  web.service restart; web stayed active, `ActiveEnterTimestamp` 17:33:54).
- Second run: "inode unchanged: 3974263", rc=0.
- **Timer-fired run 17:38:54 → Result=success, ExecMainStatus=0.**
  `systemctl --user status caddy-inode-watch.service` now reports a clean
  oneshot. Done-condition exceeded (fixed, not just diagnosed).

## Overlap check

Related but distinct backlog cards (the stale-inode hazard itself, not
this watchdog): `web-srv-caddy-stale-bind-mount` (idc02 converge no-op),
`caddy-dell-web-git-replace-stale-inode` (tony-dell). This fix makes the
idc02 watchdog actually guard `~/web-srv/caddy/Caddyfile`; those cards
remain the real bind-mount fix. Card comms note links them.

## Deliverables

- Live fix on idc02 (host-local unit + script — no repo diff possible;
  both are uncataloged manual installs, flagged by
  runner-tooling-catalog-gaps).
- Runbook/record: `docs/ssot/jobs/ops/2026-12-29-caddy-inode-watch-idc02-fix.yml`.
- Card comms updated with diagnosis + fix + verification.

spec_coverage:
  - item: "inspect journal via journalctl --user -u caddy-inode-watch.service on idc02"
    status: done
    note: "203/EXEC every 5min run confirmed live; first failure 2026-12-26 21:14, still failing at dispatch start"
  - item: "review CMS timer-timeline-idc02"
    status: done
    note: "no stored page found via board-api /report search — treated as timer-sentinel timeline view; live journalctl evidence used instead"
  - item: "check overlap with stale inode / caddy backlog cards"
    status: done
    note: "web-srv-caddy-stale-bind-mount + caddy-dell-web-git-replace-stale-inode are the bind-mount fix; this card's watchdog is the mitigation — linked in comms"
  - item: "document root cause in card comments OR fix so status reports clean run"
    status: done
    note: "both: root cause documented on card AND fixed+verified — timer-fired run 17:38:54 Result=success"

lessons:
  - "Host-local systemd units can be born broken: caddy-inode-watch.service shipped with ExecStart=/usr/local/bin path that never existed — always verify ExecStart target exists at install time."
  - "Watchdog scripts rot silently: caddy-inode-watch pointed at an abandoned stacks/web path while web.service moved to ~/web-srv/caddy — a 'healthy' exit-0 no-op is worse than a loud failure."
  - "systemd %h specifier in user-unit ExecStart survives $HOME/path drift better than hardcoded /home/tony or /usr/local paths."
