# Dispatch outcome — ansible-become-broken-on-sudo-rs-hosts-t-4df119 (OPS-1597)

## What was wrong

Every ansible `become` task against sudo-rs hosts died with
`Timeout (12s) waiting for privilege escalation prompt`. Reproduced on
tony-dell with `/usr/bin/ansible-playbook` (apt ansible-core **2.20.1** —
the binary systemd units hardcode): the sudo become plugin passes
`-p "[sudo via ansible, key=X] password:"` and requires an output line
*starting with* that prompt; sudo-rs 0.2.13 wraps it as
`[sudo: <prompt>] Password:`, so no match, password never sent.
ansible-core 2.21 added a sudo-rs regex (`plugins/become/sudo.py
check_password_prompt`), but Ubuntu resolute apt only ships 2.20.1.

## Fix (commit 127f1afc9c7 on dispatch branch)

- `ansible/inventory/hosts.yml` — new `sudo_rs` group under
  `all.children`: tony-dell, tony-omen, mn01, tony-macbook (verified via
  `/etc/alternatives/sudo -> /usr/lib/cargo/bin/sudo`; idc02/idc03/con01
  run GNU sudo + NOPASSWD and are NOT in the group).
- `ansible/inventory/group_vars/sudo_rs.yml` —
  `ansible_become_exe: sudo.ws`. Ubuntu's `sudo` package ships the real
  GNU sudo alongside sudo-rs as `/usr/bin/sudo.ws` (setuid, same
  /etc/sudoers); GNU sudo prints the `-p` prompt verbatim so ansible's
  prompt check matches on **any** ansible version from **any**
  controller. Harmless on ansible-core >= 2.21 (which detects sudo-rs
  natively).
- `ansible/playbooks/become-smoke.yml` — new minimal become regression
  test (`id -u == 0`); `ansible-lint` clean.
- `docs/ssot/jobs/ops/2026-12-01-ansible-sudo-rs-become-fix.yml` — full
  job trail (root cause, verification, rollback).

## Verified

- Before: `become-smoke.yml --limit tony-dell` on ansible-core 2.20.1 →
  `fatal: UNREACHABLE! Timeout (12s) waiting for privilege escalation
  prompt`.
- After (no extra vars): same command → `ok=2 failed=0`; also passes on
  ansible-core 2.21.6 (`~/.local/bin/ansible-playbook`).
- `--limit 'sudo_rs:!tony-macbook'` → tony-dell, tony-omen, mn01 all ok
  (mn01 exercises today's NOPASSWD→password-required sudoers flip).
- Regression: `--limit idc02` (GNU sudo) → ok; `ansible_become_exe`
  resolves only on the four sudo_rs hosts.

## Notes / follow-ups

- tony-macbook is in `sudo_rs` but has no `ansible_become_password` in
  vault and sudo NEEDS-PASSWORD — become there fails cleanly
  (missing-password, not timeout); pre-existing gap, unrelated.
- Long-term alternative: ansible-core >= 2.21 on every controller (uv
  tool already on tony-dell); the sudo.ws var stays correct there.
- Done-condition met: ansible-playbook run with a become task on
  tony-dell completes without privilege-escalation timeout, on the same
  ansible-core 2.20.1 that failed before.

lessons:
- ansible-core 2.21's sudo become plugin has a sudo-rs prompt regex; apt ansible-core 2.20.1 does not — check `ansible --version` before assuming become works on Ubuntu 26.04 hosts.
- Ubuntu's sudo+sudo-rs packages coexist: real GNU sudo survives as /usr/bin/<tool>.ws — `ansible_become_exe` is the clean per-host escape hatch, no package patching needed.
- `ansible_become_exe: sudo.ws` inside a plain YAML sequence scalar parses as a mapping — write `ansible_become_exe=sudo.ws` in job/SSOT YAML.
