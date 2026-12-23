"""Static contract for ansible/playbooks/timer-health-converge.yml (AUD-1782).

The 2026-12-05 blind spot had two parts: the probe filtered to
`--type=timer` (missing failed .service units) and every shell task was
skipped under --check, so the documented dry run returned zero data. These
tests pin the repaired contract without needing ansible-core installed.
"""

from __future__ import annotations

import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
PLAYBOOK = REPO / "ansible/playbooks/timer-health-converge.yml"


def load_play():
    plays = yaml.safe_load(PLAYBOOK.read_text())
    assert isinstance(plays, list) and len(plays) == 1
    return plays[0]


def tasks(play):
    return play["tasks"]


def shell_probes(play):
    return [
        t for t in tasks(play)
        if "list-units --state=failed" in str(t.get("ansible.builtin.shell", ""))
    ]


class ProbeContract(unittest.TestCase):
    def test_failed_unit_probes_run_in_check_mode(self):
        probes = shell_probes(load_play())
        self.assertGreaterEqual(len(probes), 2)  # before + after remediation
        for task in probes:
            self.assertIs(task.get("check_mode"), False, task.get("name"))
            self.assertIs(task.get("failed_when"), False, task.get("name"))

    def test_probe_covers_user_and_system_service_and_timer_failures(self):
        for task in shell_probes(load_play()):
            cmd = str(task["ansible.builtin.shell"])
            self.assertIn("systemctl --user", cmd)
            self.assertIn("XDG_RUNTIME_DIR", cmd)
            self.assertIn("list-units --state=failed", cmd)
            self.assertNotIn("--type=timer", cmd)
            self.assertIn(r"\.(?:service|timer)$", cmd)

    def test_probe_records_unit_file_state_for_masked_transient_filtering(self):
        for task in shell_probes(load_play()):
            cmd = str(task["ansible.builtin.shell"])
            self.assertIn("UnitFileState", cmd)
            self.assertIn("failed_units", cmd)


class RemediationContract(unittest.TestCase):
    def test_restarts_are_scope_split_and_check_gated(self):
        play = load_play()
        cmds = [
            str(t.get("ansible.builtin.command", {}).get("cmd", ""))
            for t in tasks(play)
            if "ansible.builtin.command" in t
        ]
        self.assertTrue(any("systemctl --user restart" in c for c in cmds))
        self.assertTrue(any("systemctl restart" in c and "--user" not in c for c in cmds))
        for task in tasks(play):
            if "ansible.builtin.command" not in task:
                continue
            when = " ".join(str(w) for w in task.get("when", []))
            self.assertIn("ansible_check_mode", when, task.get("name"))

    def test_system_restart_escalates(self):
        play = load_play()
        system_restart = next(
            t for t in tasks(play)
            if "systemctl restart" in str(t.get("ansible.builtin.command", {}).get("cmd", ""))
            and "--user" not in str(t.get("ansible.builtin.command", {}).get("cmd", ""))
        )
        self.assertIs(system_restart.get("become"), True)

    def test_acknowledged_units_are_excluded_via_audit_ssot(self):
        play = load_play()
        includes = " ".join(
            str(t.get("ansible.builtin.include_tasks", "")) for t in tasks(play)
        )
        self.assertIn("ssot-host-context", includes)
        text = PLAYBOOK.read_text()
        self.assertIn("known_failed", text)
        self.assertIn("expected_absent", text)
        self.assertIn("converge_ignore_re", text)


if __name__ == "__main__":
    unittest.main()
