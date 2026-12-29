# Dispatch outcome — remainder-2: tony-dell-caddy-8080 spec-gap (post-reboot verify)

## Scope

Parent chain: `tony-dell-caddy-8080-vs-tailscale-serve-race` (option-a fix
merged 2026-12-22 ~10:28) → `tony-dell-caddy-8080-vs-tailscale-serve-race-spec-gap`
(remainder-1, dispatch 25691222-104546, merged ~10:59) → this card
(`...-spec-gap-spec-g`), covering exactly one uncovered done-when item:

> post-reboot verify shows no EADDRINUSE crash-loop

## What I found (re-verified live 2026-12-22 ~11:15-11:25 +07)

- tony-dell is STILL on the pre-fix boot `9c0efe34` (boot 2026-12-22
  09:48:56 +07, up ~1h30m at check time). The :8080 fix landed ~10:14-10:28.
  **No post-fix host reboot has occurred** — the literal evidence item
  remains time-gated.
- `/var/run/reboot-required` absent; no shutdown/reboot timer pending;
  `apt-daily-upgrade.timer` is package-only. No natural reboot scheduled.
- Live :8080 ownership is correct and disjoint (EADDRINUSE structurally
  impossible):
  - `caddy` (pid inside `web` podman container, up 56min) listens
    `127.0.0.1:8080` only.
  - `tailscaled` listens `100.68.142.13%tailscale0:8080` and
    `[fd7a:115c:a1e0::c701:8ec5]%tailscale0:8080`.
- `tailscale-serve-8080.service`: active + enabled (the intended tailnet
  :8080 owner). `systemctl --failed`: empty.
- Journal since ~10:10 (post-fix window): **zero** real bind/address
  errors — the only `eaddrinuse` string matches are agent-session log
  noise quoting the card title.
- Fixed config confirmed live: `http://127.0.0.1:8080 { bind 127.0.0.1` in
  `~/CascadeProjects/chaba-tony-dell/stacks/web/Caddyfile` (the podman
  bind-mount source).
- The permanent regression assertion from remainder-1 is live on the host:
  `caddy-8080-bind-owner` must-check present at line ~491 of
  `docs/ssot/infrastructure/ssot.operations.yml` in tony-dell's exec
  checkout (`~/CascadeProjects/chaba` @ 4b7069b0706, synced).
- Reboot capability if approved: `tony` on tony-dell has NOPASSWD sudo for
  `/usr/sbin/shutdown` (+ `sync-and-shutdown.sh`) and `journalctl` — a
  dispatch can drive `sudo -n /usr/sbin/shutdown -r now` without the ansible
  vault (which tony-omen lacks). `ansible/playbooks/host-reboot.yml` exists
  but needs the vault password file that lives on controller hosts only.

## Decision requested (board request spec-item-post-reboot-verify-shows-no-ea-7d0b2d)

The only missing evidence is a boot that STARTED under the fixed config.
Raised a card request with two options:

1. **Reboot tony-dell now** — dispatch drives `sudo -n shutdown -r now` via
   ssh, waits ~16-20min (last boot took ~16min + slow sshd return), then
   verifies journal/binds/endpoints. Cost: brief HA+apps outage on a host
   with a degrading-sdb alert.
2. **Close on structural evidence** — disjoint binds make EADDRINUSE
   impossible regardless of boot order; both orders were already exercised
   live today; the `caddy-8080-bind-owner` must-check asserts the invariant
   on every future post-restart verify.

## STATUS: escalated, awaiting Tony

Board request `spec-item-post-reboot-verify-shows-no-ea-7d0b2d` raised
~11:19 +07; polled answers.jsonl until ~11:42 — no answer. Also wrote
`$TASK_DIR/needs-input.txt` so the dispatch operator can resume this
session with an answer. Trail doc updated:
`docs/ssot/jobs/ops/2026-12-22-tony-dell-caddy-8080-bind-verify.yml`
(`pass_2_2026-12-22_1115` section — live re-verification, the NOPASSWD
reboot path, and the post-boot verify recipe).

Declared **not-done** honestly: no boot under the fixed config exists yet.
The next auto-carded remainder (or a resumed session on Tony's answer)
only needs to: (a) if reboot approved — `ssh tony-dell 'sudo -n
/usr/sbin/shutdown -r now'`, wait ~16-20min, then verify `journalctl -b`
bind errors + `ss -tln :8080` + `systemctl is-active
tailscale-serve-8080` + :8080 endpoint 200s + `post-restart-verify.py
--host tony-dell --force`; (b) if close-on-evidence — mark done citing
structural disjoint binds + permanent must-check.

spec_coverage:
  - item: "post-reboot verify shows no EADDRINUSE crash-loop"
    status: not-done
    note: "No post-fix boot exists yet (tony-dell boot 9c0efe34 @09:48 predates ~10:28 fix; no reboot scheduled). Re-verified live: disjoint binds, serve-8080 active+enabled, 0 bind errors since fix, permanent caddy-8080-bind-owner must-check live on host. Board request raised for reboot-vs-close decision."

lessons:
  - "tony-dell `tony` sudo has NOPASSWD for `/usr/sbin/shutdown` and `sync-and-shutdown.sh` — a dispatch can reboot the host without the ansible vault password (which only controller hosts carry in ~/.config/secrets/ansible-vault-password)."
  - "journalctl greps for 'eaddrinuse' on tony-dell hit agent-session log noise (dispatch transcripts quote the card title) — filter `bash[`/`python3[`/`devin` units or match `bind: address already in use`/`listen tcp` patterns for real bind failures."
  - "A spec item gated on 'next reboot' with no scheduled reboot is a standing remainder-loop generator: escalate the reboot-vs-accept-evidence decision to Tony via board request instead of re-declaring not-done each pass."
