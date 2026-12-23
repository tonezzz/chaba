# dispatch-outcome — ansible-sshd-hardening-dropins (attempt 2)

## What changed

sshd daemon config is now managed fleet-wide. Previously the "managed by
Ansible" sshd_config was an orphaned artifact of the retired ansible-chaba
repo and the `sshd_config.d/*.conf` Include was commented out on every Linux
host — all drop-ins were dead config.

New/changed files (worktree, uncommitted — dispatcher merges):

- `ansible/playbooks/sshd-hardening.yml` — converge playbook: installs
  `/etc/ssh/sshd_config.d/60-chaba-hardening.conf`, ensures a literal
  `Include` for exactly that file at BOF of sshd_config (Linux hosts; macbook
  already has an active `*.conf` Include), runs `sshd -t`, reloads via
  `systemctl reload ssh` (never restart), then asserts `sshd -T` equals the
  declared values per host.
- `ansible/playbooks/templates/sshd-chaba-hardening.conf.j2` — the drop-in.
- `ansible/inventory/hosts.yml` — new `sshd_managed` group (7 hosts);
  tony-macbook carries `sshd_password_auth: "yes"`.
- `ansible/inventory/group_vars/sshd_managed.yml` — baseline values +
  expected `sshd -T` map (group_vars, not play vars, so host overrides win).
- `docs/ssot/infrastructure/ssot.sshd-hardening.yml` — canonical declaration:
  mechanism, baseline, host classes, exceptions, audit findings.
- `docs/ssot/infrastructure/ssot.security.{con01,idc02,mn01,tony-dell,
  tony-omen,tony-macbook}.yml` — sshd blocks updated to point at the managed
  drop-in; con01's stale `password_auth: no` claim corrected (it was
  effectively YES until this run).
- `docs/ssot/jobs/infrastructure/2026-12-04-sshd-hardening-dropins.yml` —
  job trail with audit, apply, verify, rollback.

## Audit findings (sshd -T, all 7 hosts, 2026-12-04)

- Linux fleet was already effectively key-only via inline sshd_config — but
  unmanaged. **con01 had `passwordauthentication yes` effectively**,
  contradicting its own SSOT since 2026-10-22.
- tony-macbook ran stock Ubuntu defaults (password yes, x11 yes,
  logingracetime 120, maxauthtries 6, forwarding yes).
- Tailscale SSH `RunSSH=false` everywhere — sshd is the real :22.
- Key auth verified before any `PasswordAuthentication no`: ansible connects
  pubkey-only to all 7, plus independent BatchMode ssh idc03→each host.

## Result

Applied from the tony-dell controller (idc03 has no ansible/vault password —
per docs/kb/ansible-fleet-change-procedure.md the worktree ansible/ dir was
rsync'd to `/tmp/chaba-ansible-sshd` on tony-dell and run from there):

- Real run: 7/7 ok, 0 failed/unreachable; changed=3 per Linux host, 2 on
  macbook. Idempotent re-run (`--check`): changed=0 everywhere.
- Post-apply `sshd -T` matches declared values on all hosts (asserted in-play).
- Consumer proof: fresh BatchMode ssh works on con01, tony-macbook, idc03,
  mn01; password-only ssh → `Permission denied (publickey)` on con01/idc03,
  still offers `publickey,password` on macbook per the declared exception.
- `ssot-validate-all.mjs`: 11849 files, 0 errors.

## Exception (documented, not drift)

- **tony-macbook `PasswordAuthentication yes`** — matches the pre-existing
  declared deviation in `ssot.security.tony-macbook.yml` ("hardening pending
  Tony paste-block", card host-hardening-residuals). All other directives are
  at fleet baseline. Flip = set `sshd_password_auth: "no"` on the inventory
  host and re-run the playbook.

## How to verify

```
ssh tony-dell 'cd /tmp/chaba-ansible-sshd && ansible-playbook playbooks/sshd-hardening.yml --check --diff'
ssh con01 'sshd -T | grep -E "passwordauth|permitroot|maxauthtries|logingracetime|x11forward"'
cat /etc/ssh/sshd_config.d/60-chaba-hardening.conf   # on any host
head -1 /etc/ssh/sshd_config                        # shows the BOF Include on Linux hosts
```

## lessons

- sshd_config is first-obtained-value-wins: a drop-in only bites when its
  Include precedes the inline settings — the fleet's glob Include was
  commented out at ~line 80, so every sshd_config.d drop-in was dead config.
- Ansible play `vars:` beats inventory host_vars — per-host overrides must
  live in `group_vars/`/`host_vars/`, not play vars.
- Never emit `---` into a rendered sshd_config.d file — `sshd -t` rejects it
  as an unknown directive.
- idc03 (the dispatch runner) has no ansible and no
  `~/.config/secrets/ansible-vault-password` — fleet ansible runs go through
  the tony-dell controller; rsync the worktree `ansible/` dir to /tmp on the
  controller to run unmerged playbooks.
