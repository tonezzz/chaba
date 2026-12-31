# Dispatch Outcome — conformance-ollama-models-gated-apply-idc02-fold (AUD-3734)

## Summary

Fixed the conformance gaps identified in `docs/reports/conformance/verdicts/ansible-playbooks-ollama-models-yml.json` for `ansible/playbooks/ollama-models.yml` and `ansible/playbooks/tasks/ollama-models-converge.yml`. The LiteLLM dangling-leg fold now targets `idc02` on both sides (`check_mode: false` added to the read-only catalog probe so `--check` / `converge-check.py` runs execute it), real applies require `--limit` plus `card_id` or `card_ref` traceability (`not ansible_check_mode` keeps `--check` previews and report mode read-only), `ollama-models.yml` is registered in `ssot.ansible-change-procedure.yml` `playbook_registry` and `ansible/README.md`, and `tests/ops/test_ollama_models_playbook.py` pins the contract. Verified that Finding 3 (`ssot.ollama-models.yml` `litellm_endpoints` vs `scripts/ops/ollama-catalog-check.py`) was already resolved upstream in commit `4fcc251d035` (`litellm-legs=13 dangling=0 verdict=clean`).

## What Changed

1. **`ansible/playbooks/ollama-models.yml`**:
   - Added `check_mode: false` to `Validate litellm ollama legs vs catalog (gateway host only)` so read-only `--check` previews (including `converge-check.py`) actually run `scripts/ops/ollama-catalog-check.py`.
   - Made `om_litellm_drift` also treat nonzero `om_litellm.rc` as drift with stderr fallback detail.
   - Updated header usage comments to document `--check --diff` preview vs gated apply via `scripts/ansible-run.sh` with `-e ollama_models_apply=true -e card_id=<card>` (or `-e card_ref=<ref>`).

2. **`ansible/playbooks/tasks/ollama-models-converge.yml`**:
   - Fixed `om_litellm_bad` host condition from `inventory_hostname == 'idc03'` to `inventory_hostname == 'idc02'` (and updated the header comment), matching `playbooks/ollama-models.yml`.
   - Added `Require card traceability for a gated apply run` assert requiring non-empty `card_id` or `card_ref` when `ollama_models_apply | bool` and `not ansible_check_mode`, keeping `--check` previews and default report mode read-only/unblocked.
   - Updated `Refuse apply without --limit scoping` fail message to mention `-e card_id=<card> (or card_ref=<ref>)`.

3. **SSOT / Registry / Docs / Verdict**:
   - `docs/ssot/infrastructure/ssot.ansible-change-procedure.yml`: registered `ollama-models.yml` under `playbook_registry`.
   - `docs/ssot/infrastructure/ssot.ollama-models.yml`: updated header consumer description for `ansible/playbooks/ollama-models.yml` to reflect gated apply (`card_id`/`card_ref` + `--limit` via `scripts/ansible-run.sh`).
   - `ansible/README.md`: added `playbooks/ollama-models.yml` to the layout listing.
   - `docs/reports/conformance/verdicts/ansible-playbooks-ollama-models-yml.json`: updated verdict from `drift` to `conformant` and recorded via `scripts/ops/conformance-frontier.py record`.

4. **Tests (`tests/ops/test_ollama_models_playbook.py`)**:
   - Added static contract tests pinning `idc02` fold alignment, `check_mode: false` on the catalog probe, `--limit` + `card_id`/`card_ref` gated-apply asserts (with `not ansible_check_mode`), `not ansible_check_mode` on pull tasks, and `playbook_registry` registration.

5. **Finding 3 Sanity Check (`ssot.ollama-models.yml` `litellm_endpoints` vs `scripts/ops/ollama-catalog-check.py`)**:
   - Confirmed already resolved upstream in commit `4fcc251d035` ("Retire idc03 generative Ollama serving and shed saturated jobs"): `:11447`, `:11448`, `:11451`, `:11452`, and `:11436` (`embed-pool`) are declared in `litellm_endpoints`, and `python3 scripts/ops/ollama-catalog-check.py` reports `OLLAMA-CATALOG litellm-legs=13 dangling=0` / `verdict=clean`.

## How to Verify

- `python3 -m unittest tests/ops/test_ollama_models_playbook.py tests/ops/test_ollama_catalog_check.py tests/ops/test_converge_check.py -v` -> 59 tests passed (`OK`).
- `python3 scripts/ops/ollama-catalog-check.py` -> `rc=0`, `litellm-legs=13 dangling=0`, `verdict=clean`.
- `python3 -c "import yaml; [yaml.safe_load(open(p)) for p in ['ansible/playbooks/ollama-models.yml','ansible/playbooks/tasks/ollama-models-converge.yml','docs/ssot/infrastructure/ssot.ansible-change-procedure.yml','docs/ssot/infrastructure/ssot.ollama-models.yml']]"` -> `yaml.safe_load OK`.
- `(cd ansible && ANSIBLE_CONFIG="$PWD/ansible.cfg" ansible-playbook --check --syntax-check -i inventory/hosts.yml playbooks/ollama-models.yml)` -> `rc=0`.
- Behavioral checks (`cd ansible && ANSIBLE_CONFIG="$PWD/ansible.cfg"`):
  - `ansible-playbook -i inventory/hosts.yml playbooks/ollama-models.yml -c local -e ollama_models_apply=true` -> fails at `Refuse apply without --limit scoping` (`rc=2`).
  - `ansible-playbook -i inventory/hosts.yml playbooks/ollama-models.yml --limit tony-dell -c local -e ollama_models_apply=true` -> fails at `Require card traceability for a gated apply run` (`rc=2`).
  - `ansible-playbook -i inventory/hosts.yml playbooks/ollama-models.yml --check --limit tony-dell -c local -e ollama_models_apply=true` -> `rc=0`, `changed=0` (assert skipped under `--check`).
  - `ansible-playbook -i inventory/hosts.yml playbooks/ollama-models.yml --check --limit idc02 -c local -e ollama_models_apply=true` -> `rc=0`, `changed=0`, catalog check runs and folds on `idc02`.
- `python3 scripts/ops/check-ansible-jinja-literals.py` -> `rc=0`.
- `python3 scripts/ssot-prose-smell.py --file docs/ssot/infrastructure/ssot.ansible-change-procedure.yml` and `...ssot.ollama-models.yml` -> `0 flagged value(s)`.

spec_coverage:
  - item: "Fix idc02 fold condition (tasks/ollama-models-converge.yml om_litellm_bad -> idc02) and add/adjust focused test or static check"
    status: done
    note: "om_litellm_bad switched to inventory_hostname == 'idc02', check_mode: false added on catalog probe, and tests/ops/test_ollama_models_playbook.py added (59/59 tests pass; --check --limit idc02 rc=0)."
  - item: "Add gated-apply card_id/card_ref assert (not ansible_check_mode) and update header usage and registry/docs wording; keep report mode read-only"
    status: done
    note: "Require card traceability assert added in tasks/ollama-models-converge.yml (when ollama_models_apply|bool and not ansible_check_mode); header usage, playbook_registry, ssot.ollama-models.yml, and ansible/README.md updated."
  - item: "Sanity-check ssot.ollama-models.yml litellm_endpoints against ollama-catalog-check.py and fix or card endpoint drift"
    status: done
    note: "Verified resolved upstream by 4fcc251d035: :11447/:11448/:11451/:11452/:11436 all mapped in litellm_endpoints; python3 scripts/ops/ollama-catalog-check.py -> litellm-legs=13 dangling=0 verdict=clean."
  - item: "Verify ansible-playbook --check --syntax-check rc=0 and yaml.safe_load OK for touched YAML"
    status: done
    note: "ansible-playbook --syntax-check and --check --syntax-check rc=0; yaml.safe_load OK on all touched YAML files."

lessons:
  - "Read-only command tasks in Ansible playbooks skip under --check unless check_mode: false is set; adding check_mode: false to ollama-models.yml's catalog-check task ensures converge-check.py actually evaluates idc02 LiteLLM leg drift."
  - "Check recent git history on SSOT/catalog files before editing: commit 4fcc251d035 had already closed the :11447/:11448/:11451/:11452/:11436 litellm_endpoints gap after the 2026-12-30 conformance verdict was written."
