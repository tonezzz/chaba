# Dispatch Outcome: conformance-board-pipeline-converge-card-assert

## Summary
Added gated-apply card traceability to `ansible/playbooks/board-pipeline-converge.yml` (mirroring `chrome-memory-saver.yml` commit `ebcb81fbad3`): added `board_pipeline_card_id: ""` var, added a `pre_tasks` `ansible.builtin.assert` requiring `card_id`, `card_ref`, or non-empty `board_pipeline_card_id` when `board_pipeline_apply|bool and not ansible_check_mode` (`tags: [always]`), and updated the usage header to drop "Optional" from `-e card_id=<id>`. Also registered both `audit-board-pipeline.yml` and `board-pipeline-converge.yml` in `docs/ssot/infrastructure/ssot.ansible-change-procedure.yml` (`playbook_registry`).

## Changes
- `ansible/playbooks/board-pipeline-converge.yml`:
  - Added `board_pipeline_card_id: ""` alongside `board_pipeline_apply: false`.
  - Added `pre_tasks` assert `Require card traceability for a gated apply run` (`when: board_pipeline_apply | bool` and `not ansible_check_mode`, `tags: [always]`).
  - Updated header comment to require `-e card_id=<id>` (or `card_ref` / `board_pipeline_card_id`) for gated apply.
- `docs/ssot/infrastructure/ssot.ansible-change-procedure.yml`:
  - Registered `audit-board-pipeline.yml` and `board-pipeline-converge.yml` in `playbook_registry`.

## Verification
- `yaml.safe_load` passed on both modified YAML files (`YAML OK`).
- `ansible-playbook` is not installed on `mn01`; run `ansible-playbook --syntax-check --check playbooks/board-pipeline-converge.yml` from `ansible/` on the controller to verify check-mode preview and assert behavior.

```yaml
spec_coverage:
  - item: "Add vars board_pipeline_card_id: \"\" alongside board_pipeline_apply"
    status: done
    note: "Added in ansible/playbooks/board-pipeline-converge.yml vars block"
  - item: "Add pre_tasks assert 'Require card traceability for a gated apply run' with when: board_pipeline_apply|bool and not ansible_check_mode, tags [always]"
    status: done
    note: "Added in ansible/playbooks/board-pipeline-converge.yml pre_tasks"
  - item: "Update usage header: -e board_pipeline_apply=true -e card_id=<card> (drop 'Optional')"
    status: done
    note: "Updated header comment in ansible/playbooks/board-pipeline-converge.yml"
  - item: "Optionally register both board-pipeline playbooks in playbook_registry"
    status: done
    note: "Registered audit-board-pipeline.yml and board-pipeline-converge.yml in docs/ssot/infrastructure/ssot.ansible-change-procedure.yml"
  - item: "Verify: ansible-playbook --syntax-check --check playbooks/board-pipeline-converge.yml rc=0 from ansible/ on the controller"
    status: partial
    note: "YAML syntax validated on mn01; ansible-playbook not installed on mn01, needs controller run"

lessons:
  - "mn01 dispatch host lacks ansible-playbook and ansible-lint; YAML syntax + pre-commit SSOT validation run locally, while ansible-playbook --syntax-check --check requires the controller."
```
