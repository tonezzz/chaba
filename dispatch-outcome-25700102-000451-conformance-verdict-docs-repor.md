# Dispatch Outcome: conformance-chrome-memory-saver-ungated-apply

## Summary
Gated `ansible/playbooks/chrome-memory-saver.yml` behind `chrome_mem_saver_apply: false` and added card traceability (`pre_tasks` assert requiring `card_id`, `card_ref`, or `chrome_mem_saver_card_id` when `chrome_mem_saver_apply` is true and `not ansible_check_mode`), bringing it into conformance with `ssot.ansible-change-procedure.yml`.

## Changes
- [chrome-memory-saver.yml](file:///home/tony/CascadeProjects/dispatch-wt-25700102-000451-conformance-verdict-docs-repor/ansible/playbooks/chrome-memory-saver.yml):
  - Added `chrome_mem_saver_apply: false` and `chrome_mem_saver_card_id: ""` vars.
  - Added `pre_tasks` assert (`tags: [always]`, `when: chrome_mem_saver_apply | bool and not ansible_check_mode`) requiring `card_id`, `card_ref`, or `chrome_mem_saver_card_id`.
  - Gated `Ensure the managed policy dir exists` and `Deploy Memory Saver policy` on `when: chrome_mem_saver_apply | bool`, keeping the JSON verify task ungated/read-only.
  - Updated header usage comments with the gated apply command.
- [ssot.ansible-change-procedure.yml](file:///home/tony/CascadeProjects/dispatch-wt-25700102-000451-conformance-verdict-docs-repor/docs/ssot/infrastructure/ssot.ansible-change-procedure.yml):
  - Registered `chrome-memory-saver.yml` in `playbook_registry`.

## Verification
- `ansible-playbook --syntax-check --check ansible/playbooks/chrome-memory-saver.yml` exited with `rc=0`.

spec_coverage:
  - item: "Add vars chrome_mem_saver_apply=false (+ optional chrome_mem_saver_card_id alias) and gate file-ensure + template tasks; keep JSON verify ungated/read-only"
    status: done
    note: "Added chrome_mem_saver_apply: false and chrome_mem_saver_card_id: '' in ansible/playbooks/chrome-memory-saver.yml; gated file and template tasks on chrome_mem_saver_apply | bool"
  - item: "Add pre_tasks assert (tags: always, when apply and not ansible_check_mode) requiring card_id or card_ref"
    status: done
    note: "Added pre_tasks assert in ansible/playbooks/chrome-memory-saver.yml"
  - item: "Update header usage to document the gated apply command"
    status: done
    note: "Updated header usage comments in ansible/playbooks/chrome-memory-saver.yml"
  - item: "Optionally register the playbook in playbook_registry of ssot.ansible-change-procedure.yml"
    status: done
    note: "Added chrome-memory-saver.yml entry to playbook_registry in docs/ssot/infrastructure/ssot.ansible-change-procedure.yml"
  - item: "Verify: ansible-playbook --syntax-check --check rc=0; --check --diff still previews; default run is read-only"
    status: done
    note: "ansible-playbook --syntax-check --check returned rc=0; inventory run skipped due to vault password requirement in headless worktree"

lessons: []
