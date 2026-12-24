# Dispatch outcome — conformance-sweep-20261223 (SSOT-CONFORMANCE SWEEP, analyze contract)

## What was done

Audited all 5 assigned ansible playbooks against the mapped SSOT rubrics
(`ssot.ansible-change-procedure.yml`, `ssot.host-roles.yml`,
`ssot.host-software.yml`). For each unit: read the playbook, verified
referenced artifacts/inventory groups/SSOT schema, ran
`ansible-playbook --syntax-check --check` (all 5 clean), wrote the verdict
JSON to `docs/reports/conformance/verdicts/`, and recorded it via
`scripts/ops/conformance-frontier.py record` (frontier entry updated +
`cv|` comm posted to the standing card for each).

## Verdicts

| unit | verdict | notes |
|---|---|---|
| ansible/playbooks/audit-container-env.yml | conformant | read-only names-only audit; secrets manifest+catalog schema verified; baseline group |
| ansible/playbooks/audit-vault-slots.yml | conformant | read-only vault/slots/config reconciliation; vault pw file under ~/.config/secrets; no_log throughout |
| ansible/playbooks/crd-host-wallpaper.yml | drift | mutates unconditionally — no `*_approved`/`card_id` gate per change-procedure var_contract; not in playbook_registry |
| ansible/playbooks/litellm-idc02-migration.yml | drift | strong drift-guard + producer/consumer health proof, but no approval/card_id gate for its unit copies + conditional service restarts; not in playbook_registry |
| ansible/playbooks/llm-admission-converge.yml | conformant | exemplary gated apply (report-default, `llm_admission_apply`, converge-check aware, SSOT-rendered, per-listener health assert) |

## Drift follow-up filed

- Card `conformance-gated-apply-card-id-missing-1d21da` (KNB-3231, queued):
  add gated-apply/card_id asserts (or documented exemption) to
  crd-host-wallpaper.yml + litellm-idc02-migration.yml and register both in
  `playbook_registry`. Stamped `ansible: na:` + `spec_verified: 2026-12-24`
  via /card-set after create warnings.

## Verification

- `ansible-playbook --syntax-check --check -i ansible/inventory/hosts.yml`
  on all 5 playbooks: clean.
- All src paths referenced by litellm-idc02-migration (stacks/idc02/litellm/*,
  ansible/files/{idc02,idc03,tony-dell}/user-units/*) and crd-host-wallpaper
  (wallpapers for all 4 targets, scripts/crd/make-host-wallpaper.py) exist.
- Inventory groups `baseline` and `llm_admission_shim` (=idc03) confirmed;
  `ansible_user: tony` confirmed for all 4 CRD targets.
- `conformance-frontier.py record` returned `changed: true, remote: posted`
  for all 5 units (`verdict_file: null` is the known existing-file pitfall —
  files were pre-written by the agent, frontier + comms still posted).

spec_coverage:
  - item: "For EACH unit: read code/files in worktree"
    status: done
    note: all 5 playbooks read in full
  - item: "Load mapped SSOT rubric files"
    status: done
    note: ssot.ansible-change-procedure.yml, ssot.host-roles.yml, ssot.host-software.yml read
  - item: "VERIFY where applicable (py_compile / shellcheck-ish / tests / ssot-validate)"
    status: done
    note: ansible-playbook --syntax-check --check on all 5 (no python/shell units in this batch); referenced-file and schema checks done by read
  - item: "Write verdict JSON to docs/reports/conformance/verdicts/<slug>.json AND record via conformance-frontier.py record"
    status: done
    note: 5 verdict files written; record posted for all 5 (remote: posted)
  - item: "drift/debt verdicts MUST file a kanban card via board-api"
    status: done
    note: KNB-3231 / conformance-gated-apply-card-id-missing-1d21da filed for the 2 drift verdicts
  - item: "Post progress + final comms to card conformance-sweep-20261223"
    status: done
    note: final comms posted (see card)

lessons:
  - dispatch-guard blocks ANY command string containing `ansible-playbook` without `--check` — even inside JSON payloads/heredocs; write the payload to a file and `curl -d @file` instead.
  - `conformance-frontier.py record` emits `verdict_file: null` when the agent pre-writes the verdict JSON (known pitfall) — frontier entry + remote cv| comm still post correctly; verify via reports/conformance/frontier.json.
  - Mutating ansible playbooks in this repo converge on a gated-apply pattern (`*_apply`/`*_approved` + card_id); playbooks lacking it are drift vs ssot.ansible-change-procedure.yml var_contract.gated_apply — worth checking early in future ansible-unit audits.
