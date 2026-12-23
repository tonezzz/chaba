# Dispatch outcome — net-wedge watchdog (card net-wedge-watchdog-auto-restart-networkm-35a510)

## What was built

A controller-side scheduled watchdog for the 2026-12-02 mn01 incident class
(physical LAN+WAN+DNS wedge while tailscale0 stayed alive).

- `scripts/ops/net-wedge-watchdog.py` — per monitored host: probes
  gateway-ping / DNS / TCP-to-internet over tailscale ssh (MagicDNS 100.x,
  same address ansible uses — ssh answering IS the tailscale-alive proof);
  wedge = ALL physical probes fail; remediates via
  `scripts/ansible-run.sh ad <host> -m service -a "name=NetworkManager
  state=restarted" --become` (reuses vaulted `ansible_become_password`,
  zero new secrets/host changes); re-probes up to 60s to verify; logs every
  event to board-api card `net-wedge-watchdog` (auto-created/reopened).
- Guards: 2 NM restarts/host/day cap (`NET_WEDGE_MAX_RESTARTS`) then
  card-comment only; controller-local LAN probe + all-monitors-wedged check
  suppress site/power/ISP outages; ssh-unreachable hosts skipped; partial
  probe failures logged as degraded, never restarted.
- `docs/ssot/infrastructure/ssot.jobs.yml` — new `net-wedge-watchdog` job,
  host `tony_dell`, `every: 15min`, timeout 6m. tony-dell chosen because it
  is the canonical scheduled-job ansible controller (verified: system
  ansible-core 2.20.1, `~/.config/secrets/ansible-vault-password` present,
  ssh to mn01 OK). idc02 is a verified fallback; idc03 lacks both ansible
  and the vault file.
- `systemd/generated/tony_dell/net-wedge-watchdog.{service,timer}` —
  rendered via `scripts/render-jobs.py --host tony_dell --ids
  net-wedge-watchdog` (generated units are git-tracked).
- `docs/ssot/jobs/infrastructure/2026-12-05-net-wedge-watchdog.yml` —
  runbook: how it works, failure modes, fleet-scope extension notes.

## Verification done

- `python3 -m py_compile` clean; `render-jobs.py --check` OK (224 jobs).
- Live dry-run from con01: `mn01: healthy (gw=ok dns=ok tcp=ok)`; a bogus
  host reported `unreachable — skipped`. Wedge/degraded classifiers
  unit-tested (all-fail, gw-none, partial, healthy cases).
- NOT exercised end-to-end: the ansible restart path (con01 has no ansible
  or vault file; restarting NM on the healthy mn01 was unnecessary risk).
  The exact command form is the proven incident fix, routed through
  ansible-run.sh which pins config + ledger.

## Not done / next step

Declared, not installed (dispatch rails: no deploy). After merge + exec
checkout sync on tony-dell:

```
scripts/render-jobs.py --host tony_dell --ids net-wedge-watchdog --install
systemctl --user start net-wedge-watchdog.service   # smoke: expect one
# journal line "mn01: healthy", no card created
```

Fleet expansion: `NET_WEDGE_HOSTS` env or `--hosts` — Linux+NM hosts only.

## Lessons

- lessons:
  - mn01 ssh/MagicDNS resolves to the tailscale 100.x address — a successful
    ssh probe doubles as the tailscale-alive proof for wedge detection; no
    separate tailscale check needed.
  - Plain-scalar YAML sequence items break on embedded ": " (e.g. "it: no
    card") — use "—" or quote; ssot.jobs runbook docs hit this.
  - con01 has no ansible and no vault password file — it cannot exercise
    ansible-run.sh paths; tony-dell/idc02 are the ansible-capable
    controllers.
