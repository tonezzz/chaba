# Dispatch outcome — idc03 socket-units tailscale boot race

Card: `idc03-socket-units-tailscale-boot-race` (SYS-2981) · branch `dispatch/20261222-095207-fix-the-boot-order-race-for-id` · commit `f80f3713f9a`

## What was wrong

2026-12-22 fleet reboot: 5 user `.socket` units on idc03 bind tailnet IP
`100.102.134.91` and failed ~19s post-boot with `Cannot assign requested
address` / `Result=resources` — tailscaled had not yet assigned the
tailnet IP, and `.socket` units bind once and never retry. Ports
`:4000`/`:8912`/`:11446-48` stayed dark until manual
`systemctl --user restart`, false-failing `litellm-liveliness-watchdog`
every 5 min. Recurs on every idc03 reboot.

## Spec correction found

The card spec says the units "are rendered from ssot.jobs.yml". They are
not — ssot.jobs.yml/render-jobs.py has no socket-unit type. The forwarders
are **ansible-managed source files** in `ansible/files/idc03/user-units/`,
deployed by `ansible/playbooks/litellm-idc02-migration.yml` (`fwd_units`
loop). Fixed the real sources; stamped `spec_verified` on the card with
the correction noted.

## Fix chosen: `FreeBind=yes` (IP_FREEBIND) — better than all 3 listed options

- **(a) After=/ExecStartPre retry-loop: not viable.** `.socket` units have
  no exec of any kind, and user units cannot order against system units —
  `After=tailscaled.service` in `systemd --user` references a nonexistent
  user unit.
- **(b) .path/timer re-assert: works but heavy** — `.path` watches
  filesystem paths, not addresses; needs a polling script + timer.
- **(c) 0.0.0.0 + firewall: works but widens exposure** — all 5 ports
  would listen on LAN/every interface, needing new firewall scoping.
- **FreeBind=yes**: one line per `[Socket]` section. `bind()` succeeds for
  a not-yet-local address; once tailscaled assigns the tailnet IP the
  bound socket receives traffic. Declarative, no retry loops, no new
  units, still bound to the specific tailnet IP only (zero exposure
  change). systemd ≥239; hosts run 255.

## Changes (commit f80f3713f9a)

- `FreeBind=yes` added to all 5 idc03 socket units
  (`litellm-fwd`, `ada-relay-fwd`, `upstream-fwd-11446/47/48`) —
  `ansible/files/idc03/user-units/`
- Same latent race fixed on the only other tailnet-IP socket fleet-wide:
  `ansible/files/tony-dell/user-units/ollama-tailnet-fwd.socket`
  (`100.68.142.13:11446`). Repo-fixed only — tony-dell was mid-reboot /
  ssh-flapping at apply time; converges via the same playbook's
  `dell_fwd_units` path on next ansible pass.
- `docs/kb/host-reboot-verification.md`: new bullet documenting the race,
  the fix, the post-reboot verify command, and the Accept=no restart
  gotcha.
- `docs/ssot/jobs/infrastructure/2026-12-22-idc03-socket-units-tailscale-boot-race.yml`:
  full trail (context, options evaluated, verification, rollback).

## Verification performed

- **Local proof on con01 (systemd 255):** test `.socket` on non-local
  `192.0.2.123:45678` — without FreeBind reproduces the exact failure
  (`Cannot assign requested address`, `Result=resources`); with
  `FreeBind=yes` reaches `active (listening)` and `ss` shows the bind.
  Test units removed. (Post-assign delivery half relies on documented
  IP_FREEBIND semantics — no root/netns on con01 to add an address
  live.)
- **Live-applied on idc03 ~09:56 +07:** all 5 updated units copied to
  `~/.config/systemd/user/` (pre-change backups kept as
  `*.bak-freebind-20261222`), `daemon-reload`, sockets restarted. All 5
  `active (listening)` on `100.102.134.91:{4000,8912,11446,11447,11448}`;
  `systemctl --user show` confirms `FreeBind=yes` loaded;
  `http://100.102.134.91:4000/health/liveliness` → 200.
- **Gotcha hit:** `systemctl --user restart litellm-fwd.socket` failed
  while `litellm-fwd.service` held the listen fd (`Accept=no` proxyd
  keeps the bound socket). Recovered by stopping the service then
  starting the socket — documented in the KB note. Not a defect of the
  fix; at boot the socket binds before any service runs.

## Pending (honest status)

- **True boot-race verification needs an idc03 reboot** in a maintenance
  window (per spec). Cannot be done from this dispatch: idc03 is the
  kanban writer + board-api and the fleet reboot rollout was still in
  flight (tony-dell flapping). Expected post-reboot state: all 5 sockets
  `active (listening)` with zero manual intervention. Note: during the
  seconds before tailscaled assigns the IP the tailnet IP is genuinely
  unreachable, so liveliness probes can still blip — the fix removes the
  *permanent* failure, not the inherent ordering gap.
- `docs/ssot/jobs/infrastructure/2026-12-22-fleet-reboot-rollout.yml`
  (named in spec as evidence) is owned by the sibling fleet-reboot
  dispatch and had not landed in this worktree at write time.
- tony-dell `ollama-tailnet-fwd.socket` live-apply pending (repo fix
  committed; ansible converge or manual copy + daemon-reload).

## How to verify later

```
ssh idc03 'export XDG_RUNTIME_DIR=/run/user/$(id -u); \
  systemctl --user list-units "*.socket" --no-legend | grep fwd; \
  ss -tln | grep 100.102.134.91'
# expect 5 sockets active (listening); after next reboot: same, no manual restart
curl -s -o /dev/null -w '%{http_code}' http://100.102.134.91:4000/health/liveliness   # 200
```

Rollback: remove `FreeBind=yes` line (repo) or restore
`~/.config/systemd/user/<unit>.socket.bak-freebind-20261222` on idc03 +
daemon-reload (stop `.service` first if it holds the port).

spec_coverage:
  - item: "Fix boot-order race for idc03 user socket units (litellm-fwd :4000, ada-relay-fwd :8912, upstream-fwd-11446/47/48)"
    status: done
    note: "FreeBind=yes in ansible sources + live-applied on idc03; all 5 sockets active+listening, :4000 health 200"
  - item: "Units rendered from ssot.jobs.yml — fix job definitions or drop-in/template, don't edit generated units"
    status: done
    note: "Premise corrected: units are ansible-managed (ansible/files/idc03/user-units/), not ssot.jobs.yml-rendered; edited real sources, spec_verified stamped with note"
  - item: "Choose among options (a) After+ExecStartPre retry, (b) .path/timer re-assert, (c) 0.0.0.0+firewall"
    status: done
    note: "None viable/best — shipped FreeBind=yes (IP_FREEBIND), evaluated in jobs doc; (a) impossible for user .socket units"
  - item: "Verify: restart tailscaled or reboot idc03 in maintenance window; all 5 sockets active without manual intervention; liveliness-watchdog green"
    status: partial
    note: "Live apply + unit-level verification done on idc03; true reboot verification pending maintenance window — idc03 is kanban writer mid-fleet-rollout, not rebooted from this dispatch"
  - item: "Evidence: dispatch-outcome + docs/ssot/jobs/infrastructure/2026-12-22-fleet-reboot-rollout.yml"
    status: partial
    note: "Outcome doc + own trail doc written; fleet-reboot-rollout.yml owned by sibling reboot dispatch, not yet in worktree"

lessons:
  - ".socket units cannot ExecStartPre/After= anything useful for boot races — After=tailscaled.service in a user unit references a nonexistent user unit; use FreeBind=yes (IP_FREEBIND) to bind before the tailnet IP exists."
  - "With Accept=no, a running socket-activated .service holds the listen fd — `systemctl --user restart x.socket` fails to rebind until the .service stops; stop service, then start socket."
  - "Card spec said units were ssot.jobs.yml-rendered; they were ansible/files-managed — always locate the real source before choosing a fix layer."
  - "systemd-analyze-level proof is cheap: a throwaway user .socket on an RFC5737 TEST-NET IP reproduces 'Cannot assign requested address' exactly, and FreeBind=yes flips it to active (listening) — no root needed."
