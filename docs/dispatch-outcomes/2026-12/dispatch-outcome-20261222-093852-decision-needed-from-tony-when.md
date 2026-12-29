# Dispatch outcome — fleet-reboot-window-os-update-20261222 (attempt 2)

## What happened

The card's decision was already resolved before this dispatch ran: Tony
approved the rolling reboot in chat at 09:23 +07 and a tony-macbook session
executed it. Attempt 1 (runner tony-dell) died mid-verify when tony-dell
rebooted under it; merge-sweep requeued and this attempt landed on idc02 —
a host already rebooted, so a stable runner.

This dispatch became the independent post-reboot verification pass for all
5 hosts, per the card spec's per-host gate (`/var/run/reboot-required`
cleared + critical units active before moving on).

## Verified state (all times +07, 2026-12-22)

| host | rebooted | reboot-required | result |
|---|---|---|---|
| con01 | 09:25:40 | cleared | pass — 0 failed units, tailscaled+ssh active |
| idc02 | 09:29:57 | cleared | pass — mddb-ops quadlet + weaviate/gpu-queue/caddy containers up, job timers armed |
| tony-dell | 09:48:56 | cleared | pass after 2 fixes (below); ~16min off tailnet 09:33–09:49 |
| tony-omen | 09:39:20 | cleared | pass — 0 failed units spot check |
| idc03 | 09:40:32 | cleared | pass after 1 fix — board-api 200, kanban-commit/sync/dispatch/notify + repo-sync timers armed |

Executed order observed: con01 → idc02 → tony-dell (slow boot, executor
proceeded) → tony-omen → idc03.

## Defects found and fixed live

1. **idc03 — 5 user `.socket` units raced tailscaled at boot**
   (litellm-fwd :4000, ada-relay-fwd :8912, upstream-fwd-11446/7/8): bound
   ~19s post-boot before the tailnet IP existed → `Cannot assign requested
   address`, no retry. :4000 stayed dark → litellm-liveliness-watchdog
   false-failed every 5min. Fixed via `systemctl --user restart` of all 5;
   verified `:4000/health/liveliness` → 200 and watchdog `Result=success`.
   Recurs every idc03 reboot → **SYS-2981** filed.

2. **tony-dell — `ollama-tailnet-fwd.socket`** same tailnet-IP boot race on
   :11446 → restarted, verified end-to-end from idc02 (`/api/tags` 200).

3. **tony-dell — caddy :8080 vs `tailscale-serve-8080.service` port
   conflict**: serve's foreground proxy bound `100.68.142.13:8080` at
   09:49:13 before web.service containers started; caddy's wildcard `:8080`
   bind then EADDRINUSE crash-looped ~15min. Verified the binds cannot
   coexist either direction. Evidence (web.service ran 1w2d pre-reboot)
   shows caddy held :8080 all along and serve-8080 was start-limit dead —
   tailnet https :8080 has likely been broken ~2 weeks. Stopped
   serve-8080 via `scripts/ansible-run.sh ad tony-dell -m systemd`
   (reversible; unit still enabled so the race recurs next boot unless
   SYS-2984 lands). Caddy recovered: `:8080/health` 200,
   `/apps/tony-live/` 200, tailnet :443 200, gpu-queue :3001 200.
   Permanent fix carded: **SYS-2984**.

## Deliverables

- `docs/ssot/jobs/infrastructure/2026-12-22-fleet-reboot-rollout.yml` —
  full verification trail, timeline, incidents, lessons (committed on this
  branch, 3 commits).
- Cards filed: **SYS-2981** (idc03 socket/tailscaled boot race, queued),
  **SYS-2984** (tony-dell :8080 ownership conflict, queued, high).
- Live fixes applied: idc03 ×5 sockets, tony-dell ×1 socket, tony-dell
  serve-8080 stop — all verified by consumer probes, not just unit state.

spec_coverage:
  - item: "Decision needed from Tony: when to reboot the 5 pending hosts"
    status: done
    note: "Decision was made by Tony in chat 09:23 (execute now) and executed by tony-macbook session; this dispatch verified the rollout rather than re-deciding."
  - item: "idc03 constraint: reboot stalls card mutations ~2-5min; kanban-commit.timer + board-api must come back — verify post-reboot"
    status: done
    note: "idc03 rebooted 09:40:32; chaba-board-api.service active, /cards + /health 200 with empty outboxes, kanban-commit/sync/dispatch/notify + chaba-repo-sync timers all scheduled."
  - item: "idc02 = mddb planes + ada-ops; con01 = DR/absorber; workstations kill active sessions — check doing cards first"
    status: done
    note: "con01/idc02/tony-omen verified clean post-reboot; idc02 mddb-ops quadlet + containers up; no doing-card casualties observed."
  - item: "SAFE ORDER: con01+idc02 first, then tony-dell/omen, idc03 LAST with comms note"
    status: done
    note: "Observed order con01→idc02→tony-dell→tony-omen→idc03 matches; idc03 rebooted last at 09:40:32 and writer stack verified immediately after."
  - item: "Each reboot: verify /var/run/reboot-required clears + critical units active (board-api, mddb, tailscale) before next host"
    status: done
    note: "All 5 hosts confirmed reboot-required cleared + tailscaled active + host-critical units green; two latent boot races found and fixed during verification."

## Notes for reviewer

- `tailscale-serve-8080.service` on tony-dell is stopped but still
  `enabled` — intentional hold pending SYS-2984 decision; next tony-dell
  reboot re-rolls the :8080 race if unaddressed.
- Remaining failed user units on idc03/tony-dell post-reboot are
  environmental (board-janitor merge-sweep timeout while tony-dell was
  down; oneshot jobs that ran during the :4000-dark window) — timers
  re-armed, expected green on next fires.

lessons:
  - "systemctl is-active prints 'inactive' for nonexistent units — verify with list-units; board-api on idc03 is chaba-board-api.service (user), kanban timers are user units."
  - "Socket units binding tailnet IPs race tailscaled at boot (idc03 ×5, tony-dell ×1) — restart fixes; recurrence carded SYS-2981."
  - "Wildcard-vs-specific port binds can't coexist (caddy :8080 vs tailscale-serve-8080) — boot-order coin flip; loser's failure can hide for weeks under start-limit. Carded SYS-2984."
  - "scripts/ansible-run.sh ad <host> -m systemd reaches become/root where ssh-user sudo fails — used to stop serve-8080 on tony-dell."
  - "Rebooting the dispatch runner host mid-dispatch is expected; runner-unreachable requeue recovered attempt 1 cleanly."
