# Dispatch outcome — ansible-backup-verify-playbook

Card: `ansible-backup-verify-playbook` — build `ansible/playbooks/backup-verify.yml`,
a read-only audit that proves backups are fresh and repos readable.

## What was built

`ansible/playbooks/backup-verify.yml` (new, ~640 lines) — single play on
`all:!macos:!disabled`, `gather_facts: false`, `become: false`, modeled on
`audit-log-shipper.yml` (batched read-only probe per host + controller-side
report writing delegated to localhost so `--limit` can't filter reports out).

- **Discovery (3 legs):** `~/.config/secrets/restic*.env` / `*restic*.env`
  `RESTIC_REPOSITORY` values; repo dirs matching `~/.config/restic*`,
  `~/backup*`, `~/restic*`, `/backup*`, `/dell-backup/restic*` validated by
  restic layout (config + snapshots|keys|data|index); and a declared repo
  registry `backup_verify_declared_repos` mirroring
  `ssot.disaster-recovery.yml` + `restic_backup` inventory group +
  `ssot.jobs.yml` producers (7 repos on tony-dell incl. the sftp offsite leg,
  sftp writer-view on each fleet client, idc03 `~/restic-offsite`).
- **Per host+repo:** `restic snapshots --latest 1 --json` (read-only; sftp
  loopback on tony-dell rewritten to local path per
  `dell-restic-check.sh` precedent), latest snapshot time → age vs cadence.
  Cadence = producer job's schedule parsed from `ssot.jobs.yml`
  (`on_calendar`/`every` → hours; handles daily/weekly/monthly/steps);
  undeclared repos fall back to the host's min `backup|restic|dump` job
  cadence. `stale > 2x cadence` = finding.
- **Deep mode:** `-e backup_verify_deep=true` adds bounded
  `restic check --read-data-subset=5%` per repo (900s/repo, 2400s fleet
  budget) — never default.
- **Reports:** `reports/ansible-benchmark/backup-verify/<ts>/<host>.json` +
  `summary.yml` with per-repo verdict `{ok|stale|missing|error}`; hosts
  without repos → `skipped`, unreachable → `unreachable`. Secrets are used
  for the restic call but never printed or written to artifacts.

## Verification (real run, not just syntax)

- `--syntax-check` clean; probe python extracted and smoke-tested locally.
- `--check --diff --limit con01`: probe runs, report write skipped (audit
  convention).
- **Full fleet run 2026-12-07 12:07 (+07)** from this worktree on con01 —
  all 7 hosts reachable: `repo_verdicts ok=12 error=1`,
  `host_verdicts ok=5 error=1 skipped=1`. Every repo fresh (snapshots
  <9h vs 24h daily cadence; restic-offsite 30.6h vs 168h weekly).
  Artifact: `reports/ansible-benchmark/backup-verify/20261207-120733/`
  (gitignored, on con01 worktree).
- Sole finding: idc03 `/home/tony/restic-offsite` → `error` "no
  RESTIC_PASSWORD/RESTIC_PASSWORD_FILE discovered" — **by design** (repo
  encrypted, password lives only on tony-dell; the sftp check from
  tony-dell verifies it ok). Documented in the declared-map comment.

## Notable findings / follow-ups

- **ssot drift:** tony-macbook's `fleet-restic-backup` timer is live
  (timer-alert card exists) but has NO `ssot.jobs.yml` entry — cadence
  declared directly (`cadence_hours: 24`) in the playbook pending
  codification. Worth a card.
- Non-restic backup jobs (mddb-backup → `~/mddb-backups`, gdrive-backup,
  obsidian-vault-backup, secrets-backup, yomi-backup, ha-config-backup,
  ada-memory-backup…) are discovered and listed per host in
  `backup_jobs` but produce directories, not restic snapshots — out of
  scope for snapshot verification per the card spec.

## Files

- `ansible/playbooks/backup-verify.yml` (new)
- `docs/ssot/jobs/infrastructure/2026-12-07-backup-verify-playbook.yml` (trail)
- Committed on `dispatch/20261207-115517-ansible-playbooks-backup-verif`
  (d6e812c8471), not pushed.

## How to verify

```
cd ansible
ansible-playbook playbooks/backup-verify.yml --limit idc03   # one host
ansible-playbook playbooks/backup-verify.yml                 # fleet
ansible-playbook playbooks/backup-verify.yml -e backup_verify_deep=true  # +restic check 5%
```

Reports land in `reports/ansible-benchmark/backup-verify/<ts>/`.

lessons:
- Jinja dict literals inside a ternary else-branch broke ansible's templar ("unexpected '}'") — split parse-or-fallback into two set_fact tasks guarded by `when:`.
- ssh-to-self has no key path on fleet hosts (OPS-0019) — audit playbooks probing `all` need the controller_self detection + ansible_connection=local pre_task (copied from audit-log-shipper).
- restic sftp loopback (sftp:tony@<self>:path) should rewrite to the local path when the dir exists — avoids ssh loopback, matches dell-restic-check.sh.
- `restic snapshots` over sftp echoes the remote ssh banner to stderr even on rc=0 — cosmetic noise, not failure.
- tony-macbook fleet-restic-backup is live but missing from ssot.jobs.yml — ssot drift found while building the declared repo map.
