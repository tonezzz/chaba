# Dispatch outcome — conformance-deploy-agy-cli-scope-gate

Card: `conformance-deploy-agy-cli-scope-gate` (verdict:
`docs/reports/conformance/verdicts/ansible-playbooks-deploy-agy-cli-yml.json`,
unit `ansible/playbooks/deploy-agy-cli.yml`, verdict=drift).

## What changed (commit 591e004f8d6 on dispatch/20270102-115625-conformance-verdict-docs-repor)

1. **`ansible/inventory/hosts.yml`** — new `agy_hosts` group under
   `all.children` with exactly the five AGY_LANES=1 hosts: tony-dell,
   tony-omen, con01, tony-macbook, mn01. Comment documents that
   membership must mirror host_vars `runner_lane_dropins` `agy-lane.conf`
   and why idc02 (no pclmulqdq, agy SIGILLs — OPS-3860) and idc03 (no
   lane) are excluded.
2. **`ansible/playbooks/deploy-agy-cli.yml`** — retargeted
   `hosts: all:!disabled:!macos:!phones` → `hosts: agy_hosts`; added
   gated apply per `var_contract.gated_apply`: `deploy_agy_cli_apply:
   false` default + `agy_cli_card_id` alias, pre_tasks assert requiring
   card_id/card_ref/agy_cli_card_id when apply AND not check_mode;
   mutating tasks (~/.local/bin dir, checksum-gated copy, version
   probe/report) gated on the apply var. Plain --check runs are now
   read-only preflight (controller-binary/arch/pclmulqdq asserts only).
   pclmulqdq assert kept as safety net for future group members.
3. **`ansible/inventory/host_vars/idc02/vars.yml`** — comment updated:
   agy-lane.conf absence now also notes idc02 sits outside agy_hosts.
4. **`docs/ssot/infrastructure/ssot.ansible-change-procedure.yml`** —
   registered `deploy-agy-cli.yml` in playbook_registry with gate
   semantics.
5. **`docs/ssot/infrastructure/ssot.devnest-lanes.yml`** —
   `lanes.antigravity.target_host` now names the agy_hosts inventory
   group as the machine-readable mirror of the AGY_LANES=1 set.

## Verification (run on tony-dell controller — mn01 has no ansible)

Worktree `ansible/` rsynced to `tony-dell:/tmp/agy-conformance-verify/ansible/`
(no live-checkout writes):

- `ansible-playbook --syntax-check --check playbooks/deploy-agy-cli.yml`
  → rc=0.
- `--check --list-hosts` → play pattern `agy_hosts`, hosts (5):
  tony-macbook, tony-dell, mn01, tony-omen, con01. idc02/idc03 absent.
- `--check --diff --limit agy_hosts` → tony-dell/tony-omen/con01
  ok=4 changed=0 (preflight asserts pass, gated tasks skip);
  tony-macbook UNREACHABLE (asleep portable — normal);
  mn01 verified separately `--check --limit mn01` → ok=4 rc=0.
- `--check --diff -e deploy_agy_cli_apply=true --limit con01` → gated
  tasks execute in preview (file/copy ok, changed=0 — con01 binary
  already in sync), card assert correctly exempt under check_mode.

Note: a real gated apply still requires
`-e deploy_agy_cli_apply=true -e card_id=<id>` (or card_ref /
agy_cli_card_id) via scripts/ansible-run.sh — not run here (card is
conformance-only; no drift to converge).

## spec_coverage

- item: "Add an agy_hosts group to ansible/inventory/hosts.yml with exactly the five AGY_LANES=1 hosts and retarget the playbook to it"
  status: done
  note: "hosts.yml agy_hosts = tony-dell/tony-omen/con01/tony-macbook/mn01 (verified = host_vars agy-lane.conf set + ssot.devnest-lanes.yml pool); playbook hosts: agy_hosts"
- item: "Add gated apply (deploy_agy_cli_apply=false + card_id/card_ref assert when apply and not check_mode) per var_contract.gated_apply — or document exemption + register"
  status: done
  note: "gate implemented (assert exempt in check_mode, mirrors chrome-memory-saver) AND registered in playbook_registry"
- item: "Update host_vars comments that reference the playbook if scope changes"
  status: done
  note: "idc02/vars.yml was the only host_vars reference; updated to note agy_hosts exclusion"
- item: "Verify: ansible-playbook --syntax-check --check rc=0; --check --limit resolves only the 5 hosts"
  status: done
  note: "syntax-check rc=0 on tony-dell; --list-hosts/--check resolve exactly the 5 agy_hosts members"

## lessons

- dispatch-guard blocks ANY command string containing `ansible-playbook`
  without `--check` — including inside ssh remote commands and even
  `command -v`; build verification commands with --check included.
- mn01 (this dispatch host) has no ansible-playbook; tony-dell is the
  controller — rsync the worktree ansible/ dir to /tmp there and run
  with its ansible.cfg + vault_password_file.
- With serial:1, an unreachable portable host (tony-macbook asleep)
  ends the batch list early — later hosts (mn01) don't appear in the
  recap; verify them with a separate --limit run.
