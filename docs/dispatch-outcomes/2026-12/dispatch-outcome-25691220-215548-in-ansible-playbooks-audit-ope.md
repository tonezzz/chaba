# Dispatch outcome — conformance-openrouter-keys-hosts-all

## What changed

- `ansible/inventory/hosts.yml` — added scoped group `secrets_audit` under
  `all.children` listing the enabled Linux hosts that carry
  `~/.config/secrets` env files: tony-dell, tony-omen, idc02, idc03,
  con01, mn01, tony-macbook. Excludes `macos` (kk-mac, ssh disabled)
  and `disabled` (retired idc01), matching the named-scoped-group
  convention used by `session_capture`, `sshd_managed`, etc.
- `ansible/playbooks/audit-openrouter-keys.yml` — `hosts: all` →
  `hosts: secrets_audit` (option (a) from the card spec).
- `docs/reports/conformance/verdicts/ansible-playbooks-audit-openrouter-keys-yml.json`
  — verdict updated `drift` → `conformant` with remediation evidence.

## Verification

- `scripts/ansible-run.sh --bin ansible-playbook playbooks/audit-openrouter-keys.yml --syntax-check` → clean.
- `ansible-inventory --graph secrets_audit` → exactly the 7 enabled Linux hosts.
- `scripts/ansible-run.sh playbooks/audit-openrouter-keys.yml --check --limit tony-dell`
  (run from tony-dell) → ok=1 changed=0 failed=0 unreachable=0; shell
  task skipped in check mode as expected for a read-only audit.
- Pre-commit fast ansible-lint gate passed.

## Commit

`e3a68a0589e` on `dispatch/25691220-215548-in-ansible-playbooks-audit-ope`
(3 files, +23/-10). Not pushed, per dispatch rails.

## spec_coverage

- item: "change hosts: all to an explicit enabled-hosts group — option (a) new secrets_audit inventory group"
  status: done
  note: group added to ansible/inventory/hosts.yml, playbook targets it.
- item: "verify with ansible-playbook --syntax-check"
  status: done
  note: clean via scripts/ansible-run.sh.
- item: "verify with a --check --limit run from tony-dell"
  status: done
  note: --check --limit tony-dell rc=0, 0 failed/unreachable.
- item: "verdict file docs/reports/conformance/verdicts/ansible-playbooks-audit-openrouter-keys-yml.json"
  status: done
  note: updated to conformant with evidence.

lessons:
- Shell tasks are skipped under ansible --check unless check_mode is supported — a --check --limit run proves connectivity/inventory targeting, not task execution.
- scripts/ansible-run.sh is the canonical controller entrypoint on tony-dell; it pins ansible.cfg + vault password file, so run playbooks through it from the repo root rather than bare ansible-playbook.
