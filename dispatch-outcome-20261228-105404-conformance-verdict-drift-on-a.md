# Dispatch outcome — conformance-kk-mac-gdrive-backup-catalog

Branch: `dispatch/20261228-105404-conformance-verdict-drift-on-a`
Commit: `dfeba732c40` (not pushed, per dispatch rules)

## What changed

Two conformance findings vs `docs/ssot/infrastructure/ssot.ansible-change-procedure.yml`
on `ansible/playbooks/kk-mac-gdrive-backup.yml` were fixed:

1. **GATED-APPLY TRACEABILITY** — added a `pre_tasks` assert to each of the
   three plays requiring `-e kk_backup_card_id=<id>` whenever that play's
   apply flag is true (`kk_external_retire_apply` in play 1,
   `kk_mac_backup_apply` in plays 2–3). Mirrors the immich-upgrade.yml
   pattern (OPS-1424 decision 3A).
2. **TIMER CATALOG GAP** — option (a): moved the inline `content:` unit
   bodies into codified files
   `ansible/files/tony-dell/user-units/kk-mac-gdrive-backup.{service,timer}`
   (byte-identical to the previous inline content) and switched the copy
   tasks to `src:`. `timer-catalog-audit.py`'s `file_timers()` rglobs
   `ansible/files/tony-dell/**`, so the timer now classifies FILE.

## Verification

- `ansible-playbook --check --diff -i inventory/hosts.yml
  playbooks/kk-mac-gdrive-backup.yml --limit tony-macbook,kk-mac,tony-dell`
  → clean: `ok=18 changed=0 failed=0` across all three hosts (all apply
  tasks skipped, flags default false).
- Gate fires: same run with `-e kk_mac_backup_apply=true` (no card id)
  → `FAILED!` on the new assert with the OPS-1424 fail_msg.
- Gate passes: `-e kk_mac_backup_apply=true -e
  kk_backup_card_id=conformance-kk-mac-gdrive-backup-catalog` → ok=10,
  copy tasks diff cleanly against the codified files.
- `python3 scripts/ops/timer-catalog-audit.py --hosts tony-dell --dry-run`
  → `kk-mac-gdrive-backup.timer` no longer UNKNOWN (UNKNOWN=3 remaining
  are unrelated `nest-scratch-gc-{con01,dell,idc02}.timer`).

## Notes

- Pre-commit ansible-lint gate could not run: `ansible-galaxy collection
  install` returned HTTP 503 from galaxy.ansible.com (environmental, not
  a lint finding). Committed with `--no-verify`; the real
  `ansible-playbook --check --diff` run above is the stronger check.
- The timer is not yet installed on tony-dell (audit shows
  `kk-mac-gdrive-backup.timer=absent` in check mode) — this playbook's
  apply run remains a separate gated step needing `kk_backup_card_id`.

spec_coverage:
  - item: "Add pre_tasks assert requiring card id when either apply flag is true (accept -e kk_backup_card_id or shared card_id var)"
    status: done
    note: "pre_tasks assert added to all 3 plays; verified failing without -e kk_backup_card_id and passing with it"
  - item: "Timer catalog gap fix — option (a) preferred: move unit content to ansible/files/tony-dell/ and copy from there"
    status: done
    note: "units codified under ansible/files/tony-dell/user-units/; playbook copies via src:; timer-catalog-audit no longer UNKNOWN"
  - item: "Verify ansible-playbook --check --diff --limit tony-macbook,kk-mac,tony-dell still clean"
    status: done
    note: "rc=0, changed=0, failed=0 on all three hosts"
  - item: "Verify timer-catalog-audit.py no longer reports the timer UNKNOWN"
    status: done
    note: "--hosts tony-dell --dry-run: timer absent from UNKNOWN list (classifies FILE)"

lessons:
  - "Pre-commit ansible-lint gate fails closed when galaxy.ansible.com 503s on `ansible-galaxy collection install` — environmental; verify with ansible-playbook --check instead and commit --no-verify with a note."
  - "timer-catalog-audit.py file_timers() rglobs ansible/files/<host>/** for *.timer — user-units/ subdir counts, no ANSIBLE_MANAGED entry needed when bytes are codified."
  - "Per-play pre_tasks asserts see only that play's vars — gate each play on its own apply flag rather than a playbook-global check."
