# Dispatch outcome — conformance-bench-edu-manage-scope-and-registry

Card: `conformance-bench-edu-manage-scope-and-registry` (BEN-2120)
Verdict debt: `docs/reports/conformance/verdicts/ansible-playbooks-bench-edu-manage-yml.json`

## What changed

- `ansible/playbooks/bench-edu-manage.yml`
  - Added a "Refuse unscoped runs" `ansible.builtin.assert` as the first task,
    matching the sibling gated-playbook pattern (`verify-llm-keys.yml` et al.):
    fails unless `ansible_limit` is set and not `all`. Enforces the
    `target_policy` "never a blanket all: run" at the playbook level instead of
    relying on the header comment.
  - `repo` var now resolves `{{ chaba_repo_path | default('~/CascadeProjects/chaba') }}`
    instead of hardcoding `/home/tony/CascadeProjects/chaba`. `chaba_repo_path`
    is already declared in `ansible/inventory/group_vars/all.yml` with per-host
    overrides (e.g. idc03 -> `~/CascadeProjects/chaba-tony-dell`), so the
    playbook now follows the inventory contract on every host.
- `docs/ssot/infrastructure/ssot.ansible-change-procedure.yml`
  - Added `bench-edu-manage.yml` to `playbook_registry` so the locate step can
    discover it; entry notes the assert-enforced --limit scope, prepare/run
    modes, artifact destination, repo-path var, and vault_* secrets discipline.

## Verification

- `ansible-playbook --syntax-check playbooks/bench-edu-manage.yml -i inventory/hosts.yml` — PASS (from `ansible/`).
- `yaml.safe_load` on both edited files — PASS; registry key resolves.
- Not executed against a host (read-only scope guard + path var only; a real
  run still requires `--limit <host>` and is a benchmark job, not this card).

## How to verify

```
cd ansible && ansible-playbook --syntax-check playbooks/bench-edu-manage.yml -i inventory/hosts.yml
# negative check: ansible-playbook playbooks/bench-edu-manage.yml (no --limit)
#   -> assert fails with "Refuse unscoped runs"
# positive: ... --limit <host> --check --diff
```

lessons:
- `ansible/inventory/group_vars/all.yml` already declares `chaba_repo_path` with
  per-host overrides — reuse it before hardcoding `~/CascadeProjects/chaba` in
  playbook vars.
- `gather_facts: false` playbooks can still consume group_vars/host_vars; only
  `ansible_facts.*` needs gathering.
