# Dispatch outcome — remainder: tony-dell-caddy-8080-vs-tailscale-serve-race spec-gap

## Scope

Parent card `tony-dell-caddy-8080-vs-tailscale-serve-race` (option-a fix
merged 2026-12-22 ~10:28 via dispatch 20261222-100831). This spec-gap
remainder covers exactly one uncovered done-when item:

> post-reboot verify shows no EADDRINUSE crash-loop

## What I found

- Current boot `9c0efe34` started **09:48:56 +07 — BEFORE the fix**
  (fix landed ~10:14–10:28). This boot is the one that crash-looped
  (serve-8080 won :8080 at 09:49:13, caddy crash-looped until serve was
  stopped 09:57:41). **No post-fix host reboot has happened yet** — the
  literal evidence item is time-gated on the next tony-dell reboot.
- Live state is correct and stable: `ss -tlnH 'sport = :8080'` shows
  caddy on `127.0.0.1:8080` and tailscaled on
  `100.68.142.13%tailscale0:8080` + `[fd7a:…%tailscale0]:8080` — disjoint
  addresses, EADDRINUSE structurally impossible in either boot order.
- Both bind orders were exercised live today: serve bound tailnet-IP:8080
  at 10:14:21 while loopback-only caddy was already serving; `web`
  container cold-started 10:19:45 alongside tailscaled's held bind.
- `journalctl -b --since 10:20 | grep -ciE 'eaddrinuse|address already
  in use'` = **0**.
- This boot's automated post-restart report
  (`~/var/chaba/health/post-restart-verify-tony_dell-9c0efe34.json`,
  finished 10:48 post-fix) shows `caddy-tailnet` https :8080 → HTTP 200.
- Fixed config confirmed in all three places that matter: committed
  `stacks/web/Caddyfile`, the podman bind-mount source
  `~/CascadeProjects/chaba-tony-dell/stacks/web/Caddyfile`, and
  `render-routes.py` preamble.

## What I changed (commit 31594c7d205 on dispatch branch)

- `docs/ssot/infrastructure/ssot.operations.yml` — new must-severity
  `command` check **`caddy-8080-bind-owner`** in
  `host_notes.tony_dell.post_restart_checks`: whitelists
  {127.0.0.1, ::1, 100.68.142.13, fd7a:*} for :8080 listeners (any
  wildcard/LAN/foreign bind fails) and requires both the caddy-loopback
  and tailscaled-tailnet binds to be present. Runs via
  `scripts/post-restart-verify.py` (host-postboot.yml procedure /
  manual). Validated live: `--force --dry-run` → PASS with evidence
  `listening :8080 -> 100.68.142.13:8080 127.0.0.1:8080
  [fd7a:115c:a1e0::c701:8ec5]:8080`.
- `docs/ssot/jobs/ops/2026-12-22-tony-dell-caddy-8080-bind-verify.yml` —
  trail doc with evidence, check spec, and the exact closure path for the
  next reboot.

## Honest status of the spec item

The item asks for a **post-reboot** verify. A reboot under the fixed
config has not occurred and cannot be produced in this session (host
reboot is a gated prod op — kills sessions, needs Tony's approval; fleet
just rebooted this morning). What exists now:

- Permanent automated assertion of the exact invariant on every
  post-reboot verify run (previously only the endpoint probe
  `caddy-tailnet` existed — it catches the symptom, not the bind split).
- Both-order live proof + zero EADDRINUSE in journal since the fix.
- Next tony-dell reboot produces the literal evidence automatically:
  `journalctl -b | grep -i eaddrinuse` empty + `caddy-8080-bind-owner`
  and `caddy-tailnet` pass in the post-restart-verify report; any
  regression fires a focus-inbox finding (must severity).

Declared **partial**, not done — the literal post-fix-boot journal/report
evidence does not exist yet. The remainder is now purely time-gated; the
next dispatch after the next tony-dell boot only needs to check the
journal + verify report (or run
`python3 ~/CascadeProjects/chaba/scripts/post-restart-verify.py --force`
on the exec checkout to generate it).

## Notes / observations (not in scope)

- Master's `host_notes.tony_dell.post_restart_checks` is stale
  post-migration (expects local mddb/weaviate/ha-live surfaces that moved
  or were parked) — already carded as
  `postboot-verify-stale-expectations-tony-dell` (backlog). My dry-run
  shows those pre-existing fails; unrelated to :8080.
- Runbook drift: `docs/kb/host-reboot-verification.md` claims
  post-restart-verify chains off `mcp-health-snapshot.service` per-boot —
  on tony-dell nothing invokes it automatically (that job lives on
  tony_omen; verified no unit/timer references it here). It is
  procedure-driven via host-postboot.yml. Worth folding into the
  stale-expectations card or a docs fix later.

spec_coverage:
  - item: "post-reboot verify shows no EADDRINUSE crash-loop"
    status: partial
    note: "No post-fix boot yet (current boot 9c0efe34 predates fix). Delivered instead: permanent must-check caddy-8080-bind-owner in ssot.operations.yml (dry-run PASS live), both bind orders proven, journal clean since fix, this boot's verify report caddy-tailnet=200. Literal evidence auto-produced at next tony-dell reboot."

lessons:
  - "post-restart-verify.py on tony-dell is NOT auto-chained per boot despite the runbook — only host-postboot.yml/manual runs it; check `grep -r post-restart-verify ~/.config/systemd` before assuming automation exists."
  - "A `command`-type post_restart_check with a whitelist grep turns a one-off reboot verify into a permanent per-verify assertion — cheaper and stronger than scheduling a reboot for evidence."
  - "podman bind-mount source for web's /etc/caddy/Caddyfile is ~/CascadeProjects/chaba-tony-dell (readonly mirror), NOT ~/CascadeProjects/chaba — verify the file the container actually mounts, not just origin/master."
