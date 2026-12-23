# Dispatch outcome — ansible-sshd-hardening-dropins (attempt 2)

## What happened

Attempt 1 (dispatch 20261204-205715, ran on idc03) completed the actual work —
sshd hardening applied and live-verified on all 7 hosts — but the merge was
held because the merge test gate reported "pytest unavailable — no test
evidence" on the close-out host. The commit `3de74a8` (13 files) was pushed to
`origin/dispatch/20261204-205715-...` but never reached master.

This run (con01) recovered it:

1. Fetched `origin/dispatch/20261204-205715-gap-ssh-client-config-is-rende`
   and cherry-picked `3de74a8` onto this branch — clean, no conflicts
   (`eeaa0e6`).
2. Verified the applied live state still holds:
   - con01: `/etc/ssh/sshd_config` line 1 is
     `Include /etc/ssh/sshd_config.d/60-chaba-hardening.conf` and the drop-in
     renders `PasswordAuthentication no` etc.
   - Key auth still works post-reload: `ssh -o BatchMode=yes` to idc03,
     tony-dell, mn01 all succeed.
3. Produced the missing test evidence: ran the chaba merge-gate command
   (`python3 -m pytest tests/board/... tests/test_ssot_validate_refs.py -x -q`)
   on con01 — **410 passed in 165s**. The prior failure was environmental
   (idc03 lacked a pytest-capable interpreter for the gate), not a code
   problem.

## Deliverables (from cherry-picked commit)

- `ansible/playbooks/sshd-hardening.yml` — converge play: pubkey preflight
  assert, template install, literal `Include` at BOF of sshd_config on Linux
  hosts (stock glob is commented out — drop-ins were dead config), `sshd -t`,
  `systemctl reload ssh`, `sshd -T` asserted against declared values.
- `ansible/playbooks/templates/sshd-chaba-hardening.conf.j2` —
  60-chaba-hardening.conf renderer.
- `ansible/inventory/group_vars/sshd_managed.yml` — baseline values +
  expected `sshd -T` map; per-host inventory vars override (tony-macbook
  `sshd_password_auth: "yes"` declared exception pending Tony's decision,
  card host-hardening-residuals).
- `ansible/inventory/hosts.yml` — `sshd_managed` group (7 hosts; kk-mac
  excluded ssh_enabled:false, idc01 retired).
- `docs/ssot/infrastructure/ssot.sshd-hardening.yml` — canonical declaration.
- `docs/ssot/jobs/infrastructure/2026-12-04-sshd-hardening-dropins.yml` —
  runbook trail.
- `docs/ssot/infrastructure/ssot.security.<host>.yml` — per-host posture
  synced (con01 passwordauthentication corrected yes→no).
- `dispatch-outcome-20261204-205715-...md` — attempt-1 outcome doc.

## Verify

- `cd ansible && ansible-playbook playbooks/sshd-hardening.yml --check --diff`
  from a controller with inventory access (tony-dell).
- `ssh <host> 'sudo sshd -T'` vs `sshd_expected_effective` in
  `ansible/inventory/group_vars/sshd_managed.yml`.
- Re-run the gate command above — 410 passed on con01 2026-12-04.

lessons:
- Merge test gate needs a pytest-capable interpreter on the CLOSE-OUT host;
  idc03 lacked one and held a good merge ("pytest unavailable"). Dispatching
  to con01/tony-dell (or pinning REPO_TESTS python) avoids the false hold.
- Cherry-picking the prior attempt's single commit recovered the work cleanly
  — don't redo fleet changes already live-verified on the card comms.
- `sshd -T` without root prints "no hostkeys available" — needs sudo; use the
  play's assert or sudo for effective-config checks.
- sshd first-obtained-value-wins + commented-out `Include *.conf` glob means
  drop-ins are silently dead on the Linux fleet — a literal BOF Include is
  required, and stale cloud-init drop-ins must stay inert by design.
