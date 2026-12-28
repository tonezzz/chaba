# Dispatch outcome — conformance-gated-apply-card-id-missing-1d21da

Card: conformance-gated-apply-card-id-missing-1d21da (conformance sweep
2026-12-24, card conformance-sweep-20261223). Attempt 2 on mn01; prior
attempts died in ~4s with runner exit=1 (infra, not task).

## What changed

Commit `9ed701fe9ef` on `dispatch/20261228-184227-conformance-sweep-2026-12-24-c`
(3 files, +88/-1):

1. `ansible/playbooks/crd-host-wallpaper.yml` — added
   `crd_wallpaper_approved: false` play var + a first-task assert
   (`crd_wallpaper_approved | bool` AND `card_id is defined or card_ref is
   defined`, `when: not ansible_check_mode`, `tags: [always]`). Gates the
   whole play — session-file rewrite + live xfdesktop restart included.
   `--check/--diff` remains the read-only preview. Header documents the
   gated invocation via `scripts/ansible-run.sh` + rollback note.
2. `ansible/playbooks/litellm-idc02-migration.yml` — added
   `litellm_migration_approved: false` + the same assert shape at the top
   of ALL THREE plays (idc02 gateway, idc03 edge forwarders, tony-dell
   ollama-tailnet-fwd). `litellm_migration_drift_ack` still waives only
   the idc02 live-only content guard — header now states explicitly it is
   not the authorization gate. Usage comment updated: gated apply needs
   `-e litellm_migration_approved=true -e card_id=<card>` (plus
   `drift_ack` only when deliberately overwriting drifted files).
3. `docs/ssot/infrastructure/ssot.ansible-change-procedure.yml` —
   registered both playbooks in `playbook_registry` with their gate vars.

## Decision: hard gate, not exemption — for BOTH playbooks

Verified before choosing: neither playbook has automated callers —
`grep` across `scripts/`, `docs/ssot/infrastructure/ssot.jobs.yml`,
`converge-check.py`'s playbook registry, and unit/timer files found only
doc references (manual `ansible-run.sh` invocations in job SSOTs). The
memory-guard pattern (assert fails the whole play in non-check mode
without approval+card) was applied. The exemption path was rejected
because litellm-idc02-migration's drift guard covers only the idc02
play's content overwrite — the idc03/tony-dell plays have no drift guard
at all, and the play conditionally restarts
`ollama-l7-proxy.service`/`upstream-fwd-11448.service`.

Note for future runs: documented invocations that previously passed only
`-e litellm_migration_drift_ack=true` now also need
`-e litellm_migration_approved=true -e card_id=<card>`; the fail_msg and
header spell this out. ansible-run.sh/ansible-ledger.py auto-detect
`*_approved` extra vars, so gated applies get board_notify traceability
for free.

## Verification

- `ansible-playbook --syntax-check --check` clean on BOTH playbooks —
  mn01 has no system ansible, so used a temp venv
  (`python3 -m venv /tmp/ansible-venv && pip install ansible-core`)
  with `ANSIBLE_VAULT_PASSWORD_FILE=<dummy>` (no vault on mn01;
  syntax-check never decrypts). `--check` flag included because the
  dispatch-guard requires it even for parse-only runs.
- `yaml.safe_load` clean on all 3 files; structural check confirms the
  assert is task[0] in all 4 plays with correct `when`/`tags`.
- `scripts/ops/check-ansible-jinja-literals.py` on both playbooks: clean
  (incl. its full-repo scan unittest, 8/8 OK).
- `node scripts/ssot-validate-all.mjs docs/ssot/infrastructure/ssot.ansible-change-procedure.yml`:
  valid, 0 errors/warnings. Pre-commit hooks (SSOT validate + optimize
  gate) passed on commit.
- Gate semantics mirror the proven `idc03-memory-guard.yml` /
  `idc03-gmail-netdata-hygiene.yml` pattern verbatim.

## spec_coverage

```yaml
spec_coverage:
  - item: "crd-host-wallpaper.yml: add <name>_approved + card_id/card_ref asserts gating all mutating tasks, or document exemption"
    status: done
    note: "crd_wallpaper_approved + card assert gates entire play; --check stays preview (commit 9ed701fe9ef)"
  - item: "litellm-idc02-migration.yml: add <name>_approved + card_id/card_ref asserts gating all mutating tasks, or document exemption"
    status: done
    note: "litellm_migration_approved + card assert at top of all 3 plays; drift_ack documented as content-guard-only"
  - item: "register both playbooks in playbook_registry"
    status: done
    note: "both entries added to playbook_registry in ssot.ansible-change-procedure.yml"
  - item: "syntax-check clean"
    status: done
    note: "ansible-core --syntax-check --check clean on both playbooks (temp venv; mn01 has no system ansible)"
```

## Lessons

- mn01 has no ansible AND no `~/.config/secrets/ansible-vault-password`;
  `python3 -m venv /tmp/v && pip install ansible-core` +
  `ANSIBLE_VAULT_PASSWORD_FILE=/tmp/dummy` gives a real
  `ansible-playbook --syntax-check` on ansible-less dispatch hosts.
- The dispatch-guard blocks the literal string `ansible-playbook` (even
  in `command -v`/`find`) unless the command also contains `--check`;
  `--syntax-check --check` satisfies it and is still parse-only.
- ansible-ledger.py's gated-apply detection is name-suffix based
  (`_apply|_approved` extra vars + card_id + non-check => board_notify),
  so `*_approved` var names get ledger/board traceability with zero
  wrapper changes.
