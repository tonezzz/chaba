# tony-dell Devin startup-then-close — diagnosis (2026-11-30, read-only)

## Symptom
`devin-watchdog.service` fires every 10 minutes. When auto-restart is enabled,
it launches `app-devin-desktop-<pid>.scope`, which starts normally and then
ends ~10-12 seconds later. `code.lock` is left pointing at a dead PID.

## Evidence
- Journal (tony-dell user): watchdog at 19:40:00, scope `app-devin-desktop-1592826.scope`
  started 19:40:07, ended 19:40:17 ("Consumed 15.322s CPU time over 10.765s wall
  clock time"); watchdog itself finished 19:40:17.
- Watchdog log: `Auto-restarting devin-desktop on DISPLAY=:0 xa=/run/user/1000/gdm/Xauthority`
  at 19:40:05, then the same pattern every ~30 min (restart cooldown).
- `~/.config/Devin/code.lock` = 1592826; `ps -p 1592826` -> no such process.
- App logs for 20261130T194006: main.log ends 19:40:09 (update idle),
  renderer.log ends 19:40:16.4 with `resolveAuthority(devin-cloud) invoking...`,
  devinWebapp.log shows ACP socket open, session initialized at 19:40:16.4.
  No error, crash, or kill signature in app logs.
- `devin-watchdog.service` has no `KillMode=` override (systemd default is
  `control-group`).

## Root cause
The watchdog is a `Type=oneshot` unit. Its auto-restart path launches the app with
`setsid /usr/bin/devin-desktop &`. `setsid` detaches the process group but NOT the
cgroup: the child remains in the watchdog service's cgroup. About 10 seconds later
the watchdog oneshot main process exits; systemd stops the unit and, with the
default `KillMode=control-group`, kills every remaining process in that cgroup —
including the freshly launched Devin app. That is why the app always dies ~10-12s
after a successful-looking startup, and why no application-level error is logged.

## Proposed fix (not applied)
Add a drop-in for `devin-watchdog.service` with `KillMode=none` so the detached app
survives the oneshot's exit. Preferred delivery: extend the existing Ansible
playbook `ansible/playbooks/deploy-devin-watchdog.yml` (ansible-first). Rollback:
remove the drop-in and `daemon-reload`. Verify: trigger one watchdog run, then
confirm `code.lock` PID stays alive past 15s and the `app-devin-desktop-*.scope`
remains active.

## Separate blocker
The session host is out of disk space ("No space left on device" writing shell
output files), so child session creation failed with "Worktree bootstrap failed".
Investigation was done directly with read-only MCP calls instead.
