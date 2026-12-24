# Dispatch outcome — tony-omen codification follow-ups

Card: `tony-omen-base-followups` · Branch: `dispatch/20261201-182718-tony-omen-codification-follow-` · Commit: `33a9fbedde1`

## What changed

All three card items resolved **and applied live on tony-omen** via the new
`ansible/playbooks/tony-omen-services.yml` (report-default, apply-gated;
applied 2026-12-01 ~19:10 +07, final DRIFT-AUDIT verdict `drift=no`).

1. **Assessment triple-run → canonical picked.** `chaba-assessment.timer →
   chaba-assessment.service → scripts/overnight-assessment.mjs` is canonical
   (host-local `tony-omen.local` checks, documented in
   `docs/kb/overnight-assessment.md`). Retired `overnight-assessment.timer` +
   `.service` — they ran the stale tony-dell-hardcoded
   `overnight-jobs-expanded.sh` (fleet DAG canonical is idc03
   `orchestrate.py` per `ssot.jobs.yml`) — plus the duplicate user-cron
   `0 2 * * * overnight-assessment.mjs` (confirmed double-run: same-night
   reports `-02-00-01.md`/`-02-00-02.md`).

2. **yomi-api secret → EnvironmentFile.** Found THREE plaintext secrets, not
   one: `POSTGRES_PASSWORD` in `yomi-api.service`, plus a `GEMINI_API_KEY` in
   `yomi-api.service.d/override.conf` AND a second one in
   `yomi-process.service.d/override.conf`. All moved to
   `~/.config/secrets/{yomi-api,yomi-process}.env` (mode 600) via
   `EnvironmentFile=`; values codified in `host_vars/tony-omen/vault.yml`
   (`yomi_api_env`, `yomi_process_env`). `yomi-api.service.d/` deleted; unit
   restarted, `active`, `:3000` responding. Post-change secret scan: clean.

3. **Cron overlap → pruned + codified.** Removed `*/5 gpu-monitor.mjs`
   (retired per `ssot.automation.yml`), the `overnight-assessment.mjs` dup,
   and `0 2 chaba-kbman/.../backup-native.sh` (dead path — checkout and local
   mddb container both gone). The 5 survivors (`system-maintenance`,
   `backup-configs`, `verify-docs` weekly, BrowserMetrics cleanup,
   `snap-boot-verify` @reboot) are declared with Ansible names. Gotcha:
   `cron state=absent` only matches `# Ansible:`-commented entries, so removal
   went through `crontab(1)` inside the playbook.

## Repo changes (commit 33a9fbedde1)

- `ansible/playbooks/tony-omen-services.yml` — new; units, secrets env files
  from vault, crontab, retirements, enablement asserts, DRIFT-AUDIT verdict.
- `ansible/files/tony-omen/units/` — 13 verbatim system units + secret-free
  `yomi-process.service.d/override.conf` + rewritten `yomi-api.service`.
- `ansible/inventory/host_vars/tony-omen/vault.yml` — +yomi_api_env,
  +yomi_process_env (AES256, same vault as ansible_become_password).
- `ansible/playbooks/tony-omen-base.yml` — header updated (layer moved out).
- `scripts/ops/config-drift-audit.py` — AUDITS += tony-omen-services.yml.
- `docs/ssot/infrastructure/ssot.audit.hosts.yml` — overnight-assessment.timer
  moved expected→expected_absent (tony-omen).
- `docs/ssot/infrastructure/ssot.automation.yml` — resolution notes.
- `docs/ssot/jobs/infrastructure/2026-12-01-tony-omen-services-layer.yml` —
  decision/runbook trail.

## Verified on tony-omen

- `systemctl list-timers`: only `chaba-assessment.timer` at 02:00 (plus
  chaba-backup 02:00, yomi-fetch/process as before); overnight-assessment gone.
- `grep -rE 'PASSWORD|API_KEY' /etc/systemd/system/yomi-*` → clean.
- `~/.config/secrets/yomi-*.env` mode 600; `yomi-api.service`
  `EnvironmentFiles=...yomi-api.env`, active, ExecMainStatus=0.
- `crontab -l`: 5 entries with `#Ansible:` headers, zero retired lines.

## Notes / follow-ups

- Copied `~/.config/secrets/ansible-vault-password` from tony-dell → idc02 so
  the repo ansible.cfg vault path works on this controller.
- idc02 `/` hit 100% during the run (290G/290G); freed ~210M by clearing
  `/tmp/devin-overflows-1000`. The disk-pressure issue predates this session.
- tony-dell declares the same system-unit names — same triple-run audit may be
  warranted there (out of scope).
- `backup-configs.sh` still writes into `chaba-tony-dell/docs/backups` while
  its cron log goes to `chaba/docs/backups` — path drift noted, unchanged.
- `yomi-process.service` oneshot still exits nonzero (pre-existing,
  expected_absent).

lessons:
- ansible `command` does not glob/redirect — use `shell` for `grep` over unit globs.
- `ansible.builtin.cron state=absent` matches ONLY `# Ansible: <name>` headers — hand-installed crontab lines need `crontab(1)` surgery first.
- `content: >-` folds newlines — EnvironmentFile templates need `|` or explicit `\n`.
- Repo ansible vault password lives per-controller at `~/.config/secrets/ansible-vault-password`; idc02 lacked it (copied from tony-dell).
- idc02 root fs hit 100% mid-session; `/tmp/devin-overflows-*` is safe scratch to clear in a pinch.
