# Dispatch Outcome: conformance-gated-apply-card-asserts

## Summary
Added `var_contract.gated_apply` card traceability asserts (`card_id` or `card_ref` required when applying, exempt under `ansible_check_mode`, `tags: [always]`) to both `ansible/playbooks/devin-desktop-health.yml` and `ansible/playbooks/iperf3-lan-ufw.yml`, and updated `devin-desktop-health.yml` usage header to include `-e card_id=<id>` (`iperf3-lan-ufw.yml` already had it).

## Changes
- `ansible/playbooks/devin-desktop-health.yml`:
  - Added `pre_tasks` assert requiring `card_id is defined or card_ref is defined` when `health_apply | bool` and `not ansible_check_mode` (`tags: [always]`).
  - Updated header usage example to include `-e card_id=<id>`.
- `ansible/playbooks/iperf3-lan-ufw.yml`:
  - Added assert requiring `card_id is defined or card_ref is defined` when `iperf3_lan_ufw_apply | bool` and `not ansible_check_mode` (`tags: [always]`) beside `Refuse unscoped apply runs`.

## Verification
- `yaml.safe_load` passed on both playbooks (`YAML_OK`).
- `ansible-playbook --syntax-check` on `ansible/playbooks/devin-desktop-health.yml` passed (`rc=0`).
- `ansible-playbook --syntax-check` on `ansible/playbooks/iperf3-lan-ufw.yml` failed on `tony-omen` due to missing `community.general` collection (`rc=4`, expected env limitation).

spec_coverage:
  - item: "devin-desktop-health.yml: add pre_tasks assert requiring card_id or card_ref when health_apply|bool and not ansible_check_mode (tags: always)"
    status: done
    note: "Added pre_tasks assert in ansible/playbooks/devin-desktop-health.yml"
  - item: "iperf3-lan-ufw.yml: add card traceability assert beside --limit scope assert for iperf3_lan_ufw_apply|bool"
    status: done
    note: "Added assert beside Refuse unscoped apply runs in ansible/playbooks/iperf3-lan-ufw.yml"
  - item: "Update both headers usage examples to show -e card_id=<id>"
    status: done
    note: "Updated devin-desktop-health.yml header; iperf3-lan-ufw.yml already included -e card_id=network-cable-speed-bench-tool-spec-gap"
  - item: "Verify: ansible-playbook --syntax-check --check rc=0 for both; yaml.safe_load OK"
    status: partial
    note: "yaml.safe_load OK for both; devin-desktop-health.yml --syntax-check rc=0; iperf3-lan-ufw.yml --syntax-check rc=4 on tony-omen due to missing community.general collection"

lessons:
  - "ANSIBLE_VAULT_PASSWORD_FILE=/dev/null fails with 'Invalid vault password' because /dev/null is empty; use process substitution like <(echo dummy) when running ansible-playbook --syntax-check without vault secrets."
