# Dispatch outcome — legacy-cron-jobs-audit (AUD-1874 findings)

Card: `legacy-cron-jobs-audit` — audit + resolve unmanaged cron entries on
tony-dell, tony-omen, con01. Commit `10a4473fa94` on
`dispatch/20261206-140144-from-aud-1874-findings-comment` (not pushed).

## What changed

**tony-dell**
- `* * * * * ~/chaba/tony-dell.sh` — RETIRED. Verified dead: it POSTed to
  `chaba.h3.gizmo-thailand.com/api/report` which now returns 404 (site is
  static-only on Plesk; the Node proxy-server with `/api/report`+`/api/hosts`
  is no longer deployed). The fleet `device-telemetry.timer` beacon (5min,
  feeds HA hosts view) already covers host status on dell. Removed the cron
  line live and deleted the script (hardcoded REPORT_TOKEN for a dead
  endpoint). Dell user crontab is now empty.
- adobe-stock `lane-watcher.py` (*/15) + `inbox-processor.py` (*/5) —
  CODEDIFIED into `docs/ssot/infrastructure/ssot.jobs.yml` as
  `adobe-stock-lane-watcher` / `adobe-stock-inbox-processor` (systemd,
  tony_dell). Their `#Ansible:` crontab markers were orphaned — no playbook
  declared them. Rendered units installed to `~/.config/systemd/user` on
  dell, both timers enabled; manual service start Result=success and timers
  now self-schedule (5m/15m NEXT elapses observed). Orphaned cron lines
  removed after verification — no coverage gap. `picker-server.service`
  (the inbox producer) was already systemd-managed.

**tony-omen**
- All 5 flagged cron entries already carried `#Ansible:` markers declared in
  `ansible/playbooks/tony-omen-services.yml`; none had ssot.jobs.yml or
  systemd-timer equivalents — no double-scheduling.
- `snap-boot-verify` @reboot — RETIRED: self-removing OPS-1323 post-boot
  verifier that fired its one PASS on 2026-12-01 and deleted its own script;
  the leftover entry could only fail. Removed from the playbook's
  state=present loop, added a `cron state=absent` task (marker-keyed, removes
  marker+job together), extended the drift-verdict regex so resurrection
  flags drift, and removed the live crontab entry. 4 declared entries remain.
- Known live issues noted (not changed): `backup-configs.sh` ends with
  "Failed to sync: directory not found" (dead rclone target); internal paths
  still point at `chaba-tony-dell` (documented drift since 2026-12-01).

**con01**
- `/etc/cron.d/staticroute` @reboot eth0 route workaround — CODEDIFIED to
  `ansible/files/con01/cron.d-staticroute` + stat/report/deploy tasks and
  checksum drift verdict in `ansible/playbooks/con01-base.yml`. Verified the
  subnet route is genuinely absent on eth0 now. The live file was defective
  (CRLF endings, `&>/dev/null` bashism under `SHELL=/bin/sh`=dash, no
  boot-race guard) — the codified copy fixes those while keeping identical
  route semantics. Apply remains gated on `con01_base_apply` + the standing
  locked-account-password gate.

## Files changed

- `docs/ssot/infrastructure/ssot.jobs.yml` (+2 jobs)
- `systemd/generated/tony_dell/adobe-stock-{lane-watcher,inbox-processor}.{service,timer}` (rendered, also installed live on dell)
- `docs/ssot/infrastructure/ssot.audit.hosts.yml` (2 timer census entries, tony-dell block)
- `ansible/playbooks/tony-omen-services.yml` (snap-boot-verify retirement)
- `ansible/playbooks/con01-base.yml` + `ansible/files/con01/cron.d-staticroute` (new)
- `ansible/playbooks/tony-dell-base.yml` (stale comment updated)
- `docs/ssot/jobs/infrastructure/2026-12-06-legacy-cron-jobs-audit.yml` (trail doc with per-entry verdicts)

## How to verify

- `python3 scripts/render-jobs.py --check` → OK 354 jobs, 8 hosts
- dell: `systemctl --user list-timers | grep adobe` → both timers scheduled;
  `crontab -l` → empty
- omen: `crontab -l` → exactly the 4 declared `#Ansible:` entries
- con01: `sh -n` on the codified cron command passes; substitution dry-run
  shows the empty-prefix guard correctly skips a malformed replace
- `ansible-playbook --syntax-check` clean for con01-base.yml and
  tony-omen-services.yml (tony-dell-base fails only on missing
  ansible.posix collection on con01 — pre-existing env gap; change was
  comment-only)

## Follow-ups (recorded in trail doc)

- con01 eth0 missing scope-link route is live NOW — the codified @reboot fix
  applies at next boot/apply; root-causing why networkd doesn't install it
  (netplan config unreadable without sudo) is separate work.
- omen `backup-configs.sh` rclone sync target is gone — restore target or
  drop the sync step (candidate for a small follow-up card).

lessons:
- Orphaned `#Ansible:` crontab markers lie: omen/dell crontabs carried markers no playbook declared — always grep ansible/ for the marker name before trusting "managed".
- Self-removing @reboot verifiers leave dead cron lines: check whether the script still exists before declaring an entry live (snap-boot-verify fired once 2026-12-01 then deleted itself).
- chaba.h3 is static-only now: /api/report and /api/hosts 404 — any surviving POST-beacon to it is dead weight; device-telemetry→HA hosts view is the successor.
- render-jobs.py regenerates ALL of a host's generated units — revert unrelated churn (gold-thb-usd-lab.service drift) before committing.
- /etc/cron.d files can carry CRLF + shell-isms that make them silently dead; codify with `stat` checksum drift checks so the fix actually lands on apply.
