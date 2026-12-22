# Dispatch outcome — idc03 socket-units tailscale boot race (remainder: verify)

Card: `idc03-socket-units-tailscale-boot-race-spec-gap` · parent `idc03-socket-units-tailscale-boot-race` (SYS-2981) · branch `dispatch/20261222-101319-remainder-of-idc03-socket-unit` · runner mn01

## Scope

Spec-gap remainder of dispatch `20261222-095207-fix-the-boot-order-race-for-id` (merged `a96e9f99451`, fix commit `f80f3713f9a`). That dispatch shipped `FreeBind=yes` (IP_FREEBIND) on the 5 idc03 tailnet-IP socket units + live-applied them ~09:56 — **after** idc03's 09:40 reboot, so the boot-race verify was still open. This dispatch covered only the two uncovered spec items: the live verify and the evidence trail.

## What was done

**Verified the fix under the real race condition — no reboot needed.**

Spec allowed "restart tailscaled or reboot idc03 in a maintenance window". A plain `systemctl restart tailscaled` can't exercise the bug (bound sockets survive address removal; the units never re-bind). Instead I ran a deterministic boot-order simulation on idc03 at 10:18:40–10:18:52 +07:

1. Detached via `systemd-run --user` (ssh to idc03 rides the tailnet — the session drops when tailscale0 goes down; the unit survives).
2. `tailscale down` (control socket `/run/tailscale/tailscaled.sock` is world-writable — no root needed) → confirmed `100.102.134.91` absent from tailscale0.
3. Stopped the 5 fwd `.service`+`.socket` units, then started all 5 `.socket` units **while the tailnet IP did not exist** — the exact boot-race bind condition.
4. Result: all 5 reached `active`, `ss -tln` showed all 5 LISTEN binds on `100.102.134.91:{4000,8912,11446,11447,11448}` — FreeBind binding before the address exists, as designed.
5. `tailscale up` → IP reassigned (~10s total down window) → all sockets still active, all binds present.
6. Traffic: `curl http://100.102.134.91:4000/health/liveliness` → **200**; TCP connect OK on 8912/11446/11447/11448; all 5 `.service` units re-activated via socket activation.
7. **Consumer proof from mn01 over tailnet:** `:4000/health/liveliness` → 200.
8. Watchdog green: `litellm-liveliness-guard` 10:21:35 "liveliness OK"; `litellm-liveliness-watchdog` 10:22:49 http=200 `service_result=success` — first 5-min probes after the test. Test was timed between watchdog runs so no probe landed inside the ~10s down window (the inherent pre-tailscaled blip documented in the trail doc was not exercised — by design; the fix removes the *permanent* failure, not the ordering gap).

Safety: script trap guaranteed `tailscale up` (+ `sudo -n systemctl restart tailscaled.service` fallback — that command is in tony's NOPASSWD sudoers on idc03); tailnet restored in ~10s; no manual intervention was needed at any point.

## Changes (this dispatch — docs/evidence only, no code)

- `docs/ssot/jobs/infrastructure/2026-12-22-idc03-socket-units-tailscale-boot-race.yml` — status `done_pending_reboot_verify` → `done`; added `boot_race_verification` block (method, evidence, watchdog, consumer proof).
- `docs/ssot/jobs/infrastructure/2026-12-22-fleet-reboot-rollout.yml` — added `post_verify_addendum` (spec-named evidence file now records the fix verification).
- `docs/ssot/jobs/infrastructure/2026-12-22-freebind-bootrace-verify.log` — raw verify script output from idc03.
- `docs/ssot/jobs/infrastructure/2026-12-22-freebind-bootrace-verify.sh` — the test script as run (live copy was `/tmp/freebind-bootrace-verify.sh` on idc03, executed as transient unit `freebind-bootrace-verify.service`).

## Notes / non-issues observed

- 3 failed user units on idc03 all **pre-date** the test window: `house-timeline` (09:42, original boot dark-window — documented transient in fleet doc), `ada-scenario-smoke` (10:00), `chaba-kanban-brief` (timeout 10:17:30, ~70s before my 10:18:40 launch). Unrelated to this verify; timers re-arm.
- tony-dell `ollama-tailnet-fwd.socket` repo fix from the earlier dispatch remains live-apply-pending via ansible converge — out of this card's scope (idc03 units only).

## How to verify

```
# on idc03:
export XDG_RUNTIME_DIR=/run/user/$(id -u)
systemctl --user list-units "*.socket" --no-legend | grep fwd   # 5x active
ss -tln | grep 100.102.134.91 | grep -E ':(4000|8912|11446|11447|11448)'
journalctl --user -u litellm-liveliness-watchdog.service --since today | tail
# from any tailnet host:
curl -s -o /dev/null -w '%{http_code}\n' http://100.102.134.91:4000/health/liveliness   # 200
```

spec_coverage:
  - item: "Verify: restart tailscaled or reboot idc03 in maintenance window; all 5 sockets active without manual intervention; liveliness-watchdog green"
    status: done
    note: "tailscaled down/up cycle with sockets rebound during IP-absent window (10:18 +07): all 5 active+listening, :4000 liveliness 200 from idc03 AND mn01, watchdog+guard green post-test; evidence in trail doc boot_race_verification + .log artifact"
  - item: "Evidence: dispatch-outcome + docs/ssot/jobs/infrastructure/2026-12-22-fleet-reboot-rollout.yml"
    status: done
    note: "this outcome doc + fleet-reboot-rollout.yml post_verify_addendum + updated idc03-socket-units-tailscale-boot-race.yml trail (status done) + raw verify log committed"

lessons:
  - "Boot-race verify without a reboot: `tailscale down` (world-writable /run/tailscale/tailscaled.sock, no root) gives a controlled tailnet-IP-absent window — stop socket units, restart them while IP is gone, `tailscale up`. Reproduces the exact bind() failure path deterministically."
  - "ssh to a host over its own tailnet IP dies when you bounce tailscaled — run the test via `systemd-run --user` (detached transient unit) and reconnect after; always trap-guarantee `tailscale up`."
  - "idc03 sudo is NOPASSWD only for an explicit command allowlist (incl. `systemctl restart tailscaled.service`) — `tailscale` CLI via the rw tailscaled.sock is the more flexible user-level control path."
  - "Time disruptive tests between 5-min watchdog/timer runs (watch journalctl --user -u <timer.service> cadence first) so no probe lands inside the outage window and false-fails."
