"""Static contract for ansible/playbooks/ollama-models.yml (AUD-3734).

Pins the three conformance properties from card
conformance-ollama-models-gated-apply-idc02-fold without requiring
ansible-core installed:
1. LiteLLM catalog check + fold both target `idc02` (not `idc03`), and
   the read-only catalog probe runs under `--check` (`check_mode: false`).
2. Real gated applies (`ollama_models_apply=true`, `not ansible_check_mode`)
   require `--limit` and `card_id` / `card_ref` traceability, while
   `--check` previews (used by converge-check.py) and report mode stay
   unblocked.
3. The playbook is registered in ssot.ansible-change-procedure.yml
   `playbook_registry`.
"""

from __future__ import annotations

import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
PLAYBOOK = REPO / "ansible/playbooks/ollama-models.yml"
TASKS = REPO / "ansible/playbooks/tasks/ollama-models-converge.yml"
PROC_SSOT = REPO / "docs/ssot/infrastructure/ssot.ansible-change-procedure.yml"


def _load_plays():
    plays = yaml.safe_load(PLAYBOOK.read_text())
    assert isinstance(plays, list) and len(plays) == 2
    return plays


def _load_tasks():
    tasks = yaml.safe_load(TASKS.read_text())
    assert isinstance(tasks, list) and tasks
    return tasks


def _task_by_name(tasks: list[dict], prefix: str) -> dict:
    for task in tasks:
        if str(task.get("name", "")).startswith(prefix):
            return task
    raise AssertionError(f"missing task starting with {prefix!r}")


class OllamaModelsPlaybookContract(unittest.TestCase):
    def test_yaml_parses_cleanly(self):
        plays = _load_plays()
        tasks = _load_tasks()
        self.assertEqual(plays[0]["hosts"], "ollama_managed")
        self.assertEqual(plays[1]["hosts"], "ollama_remote")
        self.assertGreater(len(tasks), 5)

    def test_litellm_fold_targets_idc02_and_runs_in_check_mode(self):
        managed_tasks = _load_plays()[0]["tasks"]
        check_task = _task_by_name(managed_tasks, "Validate litellm ollama legs")
        fold_task = _task_by_name(managed_tasks, "Fold litellm leg check")
        self.assertEqual(check_task.get("when"), "inventory_hostname == 'idc02'")
        self.assertIs(check_task.get("check_mode"), False)
        self.assertEqual(fold_task.get("when"), "inventory_hostname == 'idc02'")

        converge_tasks = _load_tasks()
        resolve_task = _task_by_name(converge_tasks, "Resolve drift flags")
        bad_expr = str(resolve_task["ansible.builtin.set_fact"]["om_litellm_bad"])
        self.assertIn("idc02", bad_expr)
        self.assertNotIn("idc03", bad_expr)

    def test_gated_apply_requires_limit_and_card_traceability(self):
        converge_tasks = _load_tasks()
        limit_assert = _task_by_name(
            converge_tasks, "Refuse apply without --limit scoping")
        limit_that = " ".join(
            str(x) for x in limit_assert["ansible.builtin.assert"]["that"])
        self.assertIn("ollama_models_apply", limit_that)
        self.assertIn("ansible_limit", limit_that)

        card_assert = _task_by_name(
            converge_tasks, "Require card traceability for a gated apply run")
        card_that = " ".join(
            str(x) for x in card_assert["ansible.builtin.assert"]["that"])
        self.assertIn("card_id", card_that)
        self.assertIn("card_ref", card_that)
        when_clauses = [str(w) for w in card_assert.get("when", [])]
        self.assertIn("ollama_models_apply | bool", when_clauses)
        self.assertIn("not ansible_check_mode", when_clauses)

        for prefix in ("Pull missing declared models", "Re-fetch live list"):
            task = _task_by_name(converge_tasks, prefix)
            t_when = [str(w) for w in task.get("when", [])]
            self.assertIn("ollama_models_apply | bool", t_when, prefix)
            self.assertIn("not ansible_check_mode", t_when, prefix)

    def test_registered_in_ansible_change_procedure(self):
        proc = yaml.safe_load(PROC_SSOT.read_text())
        reg = proc.get("playbook_registry", {})
        self.assertIn("ollama-models.yml", reg)
        entry = str(reg["ollama-models.yml"])
        self.assertIn("ollama_models_apply", entry)
        self.assertIn("card_id", entry)


if __name__ == "__main__":
    unittest.main()
