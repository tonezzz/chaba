# Dispatch outcome — idc03-earlyoom-parity (OPS-1782)

## What changed

- **New playbook** `ansible/playbooks/earlyoom-deploy.yml` — gated
  (`earlyoom_deploy_approved` + `card_id`/`card_ref`), `hosts:` defaults to
  idc03 via `earlyoom_deploy_hosts`, modeled on `zram-swap-deploy.yml`.
  Installs the `earlyoom` apt package, writes a managed
  `/etc/default/earlyoom` (`EARLYOOM_ARGS="-r 3600"`, fleet parity),
  enables+starts `earlyoom.service`, verifies sh-syntax/is-active/argv/
  journal. Guard task refuses to strip existing `--avoid`/`--prefer`
  flags (protects idc02's jev and tony-dell's devin-desktop exemptions on
  any accidental fleet run).
- **`docs/ssot/infrastructure/ssot.audit.hosts.yml`** — idc03
  `expected_services` gained `earlyoom.service` (system scope, active,
  non-critical) so the fleet audit watches it stay armed.
- **Job doc** `docs/ssot/jobs/infrastructure/2026-12-05-idc03-earlyoom-parity.yml`
  — full evidence, victim-selection analysis, rollback, follow-ups.

## Result

- earlyoom 1.7-2 installed + active + enabled on idc03; argv
  `/usr/bin/earlyoom -r 3600`; journal armed and reporting
  (mem avail 21.43%, swap free 10.25%).
- Ran from tony-dell (canonical ansible controller — mn01 has no
  ansible): `--check --diff` clean (changed=2), real run
  `ok=15 changed=3 failed=0`, re-check idempotent `changed=0`.
- Victim selection verified against the cgroup design: earlyoom sorts by
  `/proc/*/oom_score` (includes oom_score_adj). Live top-badness on
  idc03: litellm 1111 / jev 1039 (adj=500 sacrificial tier, incl.
  container tree), then adj=200 user-service baseline, mddbd 829 at
  adj=100 interim (designed -400/-500 pending natural restarts —
  exec-time setting, deliberately not forced). No `--prefer`/`--avoid`
  needed; upstream `-m 10 -s 10` AND-gate + SIGTERM→SIGKILL defaults kept.
- Committed `707521dfaa3` on `dispatch/20261205-100129-context-sys-1749-memory-dig-fo`
  (3 files). Not pushed — standard dispatch closeout merges the branch.
- Card comms posted (progress + final summary).

## How to verify

- `ssh idc03 'systemctl is-active earlyoom; pgrep -a earlyoom;
  journalctl -u earlyoom -n 10'`
- `cd ~/CascadeProjects/chaba/ansible && ansible-playbook
  playbooks/earlyoom-deploy.yml --limit idc03 --check --diff` → changed=0.

## Follow-ups (in job doc)

- mddb/mddb-cms/mddb-ops run at interim oom_score_adj=+100 until next
  natural restart applies the -400/-500 drop-ins.
- earlyoom.service is undeclared in ssot.audit.hosts.yml on
  idc02/tony-dell/mn01/tony-omen (audit never flags it — FLEET_SYS_RE
  misses the name); optional fleet-wide declaration or common_packages
  promotion is a separate card.
- con01 earlyoom status unverified (ssh publickey denied from mn01).

lessons:
- lineinfile cannot create a missing file and --check never runs the apt install that would create /etc/default/earlyoom — for install+config playbooks own the whole small conffile with copy: content (backup: true).
- systemd_service tasks and notified handlers both fail in --check on a host where the package isn't installed yet — gate them on a `systemctl list-unit-files` probe (check_mode: false) OR-ed with `not ansible_check_mode`.
- Dispatch host mn01 has no ansible-playbook; tony-dell is the working controller — scp a self-contained playbook to /tmp and run with `-i inventory/hosts.yml` from ~/CascadeProjects/chaba/ansible so ansible.cfg + vault_password_file resolve.
- earlyoom victim order = /proc/*/oom_score (adj + RSS badness), not cgroup caps — verify parity by reading live oom_score_adj/oom_score; OOMScoreAdjust drop-ins only reach running processes at next natural restart.
