# Dispatch outcome — conformance-audit-aide-apply-hardening

Card: `conformance-audit-aide-apply-hardening` (ref AUD-2234)
Branch: `dispatch/25691213-105001-in-ansible-playbooks-audit-aid`
Commit: `861b16befc9` — `fix(ansible): harden audit-aide-converge apply gate (AUD-2234)`

## What changed

`ansible/playbooks/audit-aide-converge.yml` (+36 lines, no deletions):

1. **Apply-gate assert** — new first task `Apply gate — card traceability`,
   `when: audit_aide_apply | bool`, asserts `card_id` or `card_ref` is
   non-empty. Matches the sibling pattern in `wiki-webroot.yml`. Closes the
   `gated_apply` var_contract gap flagged in the conformance verdict.
2. **Pre-mutation backup** — `Compute pre-mutation backup dir` (set_fact,
   `/etc/audit-aide-backup-<UTCts>/`) + `Back up aide.conf and audit
   rules.d before mutation` (shell: `cp -a` of `/etc/aide/aide.conf` and
   `/etc/audit/rules.d/.` into the timestamped dir) + `Record backup path`
   debug emitting the rollback instructions. All gated on
   `audit_aide_apply | bool`, placed before the first mutating task —
   satisfies workflow step 6 of `ssot.ansible-change-procedure.yml`.
3. **Report path verified unchanged** — `scripts/ansible-run.sh
   playbooks/audit-aide-converge.yml --check --diff` on mn01,idc02:
   `ok=4 changed=0 unreachable=0 failed=0` on both hosts, identical report
   output to the pre-change run.

## Verification performed

- `python3 yaml.safe_load` — parse OK; `ansible-lint` pre-commit gate passed.
- Report-mode `--check --diff` (no apply): both hosts `ok=4 changed=0` —
  report path unchanged.
- Apply-mode `--check --diff -e audit_aide_apply=true` **without** card_id:
  assert fails as designed (`failed=1`, clear fail_msg).
- Apply-mode `--check --diff -e audit_aide_apply=true -e card_id=...`:
  passes; backup shell task skips cleanly under `--check` (shell modules
  don't run in check mode), backup path debug prints the timestamped dir.
- No live apply was run — gated mutation still requires a real
  `audit_aide_apply=true -e card_id=<CARD>` run per the change procedure.

## Design note

First attempt used `file`+`copy(remote_src)` for the backup; under
`--check -e audit_aide_apply=true` the copy failed because the directory
only existed as a check-mode preview. Switched to a single `shell` task —
command/shell modules skip cleanly in check mode and `cp -a` handles
missing sources via `[ -f ]`/`[ -d ]` guards.

## How to verify

```
scripts/ansible-run.sh playbooks/audit-aide-converge.yml --check --diff
scripts/ansible-run.sh playbooks/audit-aide-converge.yml --check \
  -e audit_aide_apply=true            # expect assert failure
scripts/ansible-run.sh playbooks/audit-aide-converge.yml --check --diff \
  -e audit_aide_apply=true -e card_id=<CARD>
```

## lessons:

- `copy remote_src` into a dir created by a `file` task fails under `--check` (dest dir is only a preview) — use `shell`/`command` for backup-then-mutate sequences so check mode skips cleanly.
- `lookup('pipe', 'date +%Y%m%dT%H%M%S')` in a play-level set_fact gives a per-run timestamped backup dir without needing gathered facts (`gather_facts: false` plays have no `ansible_date_time`).
- audit-aide-converge's report tasks are `ok=4 changed=0` on mn01,idc02 — a quick regression fingerprint for future edits to this playbook.
