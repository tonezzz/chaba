# Dispatch outcome — conformance-devin-desktop-capability

Card: `conformance-devin-desktop-capability` (ref DEV-2239)
Branch: `dispatch/20261213-105145-found-by-conformance-sweep-202`
Commits: `f1ca9982614` (change), `11343b37a67` (job trail)

## What changed

Option (a) from the card spec — the capability is now declared, not
documented-away:

- `docs/ssot/infrastructure/ssot.host-software.yml`
  - New `devin_desktop` capability: probe
    `dpkg-query -W -f='${Package} ${Version}' devin-desktop`,
    `bootstrap: manual`, version reported-not-gated (same posture as
    `devin_cli`). Note documents that only `devin_desktop_hosts` carry
    the .deb and that upgrades stay owned by the approval-gated
    `devin-desktop-update.yml`.
  - Declared on exactly the four `devin_desktop_hosts`: tony-dell,
    tony-omen, tony-macbook, mn01.
  - Hosts key `kk-macbook` renamed to `tony-macbook` (see below).
- `ansible/inventory/group_vars/all/main.yml` — `sw_key_map`
  `tony-macbook` now self-maps (was `-> kk-macbook`); var contract kept
  defined for the shared loader and report template.
- `scripts/ansible/ssot-inventory-parity.py` — `devin_desktop_hosts`
  added to the ssot_capability purpose-group check (previously it only
  mirrored `ubuntu_desktops`), so group<->capability drift is gated.
- `docs/ssot/jobs/infrastructure/2026-12-13-devin-desktop-capability.yml`
  — job trail with verification evidence and lessons.

## Adjacent bug found and fixed

`kk-macbook` is a dead tailnet identity that resolves nowhere
(`ssh: Could not resolve hostname`). `verify-host-software.yml` masked
this via `sw_key_map`, but `host-ready-check.py` ssh-probes the
`hosts:` keys directly — so the scheduled weekly lane could never probe
the macbook (and `down` isn't even counted in its fail-set, so it was
silent). Renamed the key to the live inventory/ssh name
`tony-macbook`; both runners now cover the host.

## Verification

- Probe executed live over ssh (identical call shape to
  host-ready-check) on all four hosts: each returns
  `devin-desktop 3.17.16-1796795303`, rc=0. `tony-macbook` resolves and
  answers.
- Two probe-syntax traps caught and fixed during the work:
  `dpkg-query -W -f` uses `${Field}` not `%{Field}` (the card's
  suggested `%{Version}` prints literally), and the format must be
  single-quoted because probes traverse two shell layers
  (`ssh host cmd`, then `bash -c cmd` in the verify playbook) —
  double quotes let the remote shell expand `${Package}` to empty.
- `ssot-inventory-parity.py`: 41 ok / 2 warn / 2 fail. The 2 FAILs
  (audit-hosts `macbook` vs `tony-macbook` key mismatch) and 2
  `restic_backup` warns are pre-existing on HEAD (confirmed via
  `git stash`); this change resolved the opencode/devin_cli
  purpose-group warns for tony-macbook and added 4 OK findings.
- Both edited YAML files parse clean (`yaml.safe_load`).

## Notes / follow-ups

- Pre-existing parity FAIL worth its own card:
  `ssot.audit.hosts.yml` declares key `macbook` while inventory +
  `ssot_key_map` use `tony-macbook`.
- `kk-mac` (member iMac, ssh disabled) stays in `hosts:` — probes
  return `down`, which host-ready-check intentionally doesn't count.
- No ansible run was needed: the change is SSOT/data-only; the next
  weekly host-ready-check (Sun 06:00) and any
  `verify-host-software.yml` run pick it up automatically.

lessons:
- `dpkg-query -W -f` uses `${Field}` not `%{Field}` — the card's
  suggested probe syntax would have printed literally and failed
  silently.
- Capability probes run through two shell layers (ssh remote shell,
  then `bash -c` in verify-host-software.yml) — any `${VAR}` in a
  probe must be single-quoted or it expands to empty remotely.
- `ssot.host-software.yml` `hosts:` keys double as ssh targets for
  `host-ready-check.py` — a key that isn't a resolvable hostname makes
  the scheduled lane silently skip that host (`down` is not counted in
  the fail-set).
