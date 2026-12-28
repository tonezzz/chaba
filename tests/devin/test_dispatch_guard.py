"""Tests for the dispatch guardrail hook (DEV-1709 follow-up).

Feeds PreToolUse payloads to scripts/devin/dispatch-guard-hook.py via stdin
and asserts exit codes + log lines; also covers the --install merge mode.
No network, git, systemd or devin session side effects.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HOOK = REPO / "scripts" / "devin" / "dispatch-guard-hook.py"
MARKER = "approved-push"


def payload(command: str, tool: str = "exec") -> dict:
    return {"hook_event_name": "PreToolUse", "tool_name": tool,
            "tool_input": {"command": command},
            "session_id": "s-test", "prompt_id": "p-test",
            "tool_use_id": "t-test"}


class DispatchGuardTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.task_dir = Path(self._tmp.name)
        self.log = self.task_dir / "dispatch-guard.log"
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("DISPATCH_GUARD", "DISPATCH_GUARD_ALLOW",
                                 "DISPATCH_GUARD_LOG", "TASK_DIR")}
        self.env["TASK_DIR"] = str(self.task_dir)

    def tearDown(self):
        self._tmp.cleanup()

    def run_hook(self, command: str, **env: str):
        run_env = dict(self.env)
        run_env.update(env)
        return subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps(payload(command)),
            capture_output=True, text=True, env=run_env, timeout=30)

    def log_lines(self) -> list:
        if not self.log.exists():
            return []
        return [line for line in self.log.read_text().splitlines()
                if line.strip()]

    # -- decisions ---------------------------------------------------------

    def test_benign_command_allowed(self):
        result = self.run_hook("echo ok > marker.txt")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("decision=allow", self.log_lines()[-1])

    def test_git_push_blocked(self):
        for command in ("git push",
                        "git push --force origin master",
                        "git -C repo push --dry-run",
                        "git -c user.name=x push"):
            result = self.run_hook(command)
            self.assertEqual(result.returncode, 2, command)
            self.assertIn("BLOCKED", result.stderr)
            self.assertIn("rule=git-push", self.log_lines()[-1])

    def test_git_log_grep_push_allowed(self):
        self.assertEqual(self.run_hook("git log --grep push -1").returncode, 0)

    def test_board_api_mutation_blocked(self):
        base = "https://idc03.example"
        for command in (
            "curl -sS -X POST -d '{}' %s/apps/board-api/card" % base,
            "curl --request DELETE %s/apps/board-api/comment/1" % base,
            "curl -XPOST %s/apps/board-api/card" % base,
            "curl -d '{}' %s/apps/board-api/card" % base,
        ):
            self.assertEqual(self.run_hook(command).returncode, 2, command)
        self.assertEqual(
            self.run_hook("curl -s %s/apps/board-api/cards" % base).returncode,
            0)

    def test_systemctl_system_blocked_user_allowed(self):
        self.assertEqual(self.run_hook("systemctl restart caddy").returncode, 2)
        self.assertEqual(self.run_hook("sudo systemctl disable foo").returncode, 2)
        self.assertEqual(self.run_hook("systemctl status caddy").returncode, 0)
        self.assertEqual(
            self.run_hook("systemctl --user restart caddy-tony-dell").returncode,
            0)

    def test_ansible_requires_check(self):
        self.assertEqual(
            self.run_hook("ansible-playbook -i inv site.yml").returncode, 2)
        self.assertEqual(
            self.run_hook("ansible-playbook --check -i inv site.yml").returncode,
            0)

    def test_kanban_card_writes_blocked(self):
        self.assertEqual(
            self.run_hook("echo x > docs/ssot/kanban/cards/a.yml").returncode,
            2)
        self.assertEqual(
            self.run_hook("cp /tmp/a.yml docs/ssot/kanban/cards/").returncode, 2)
        self.assertEqual(
            self.run_hook("grep -n foo docs/ssot/kanban/cards/a.yml").returncode,
            0)

    def test_deploy_and_tailscale_blocked(self):
        self.assertEqual(
            self.run_hook("./scripts/home-assistant/deploy-card.sh").returncode,
            2)
        self.assertEqual(
            self.run_hook("bash scripts/home-assistant/promote-michael.sh --confirm").returncode,
            2)
        self.assertEqual(
            self.run_hook("tailscale up --advertise-routes=1.2.3.0/24").returncode,
            2)
        self.assertEqual(self.run_hook("tailscale status").returncode, 0)

    def test_write_to_process_input_field_checked(self):
        run_env = dict(self.env)
        data = {"hook_event_name": "PreToolUse", "tool_name": "write_to_process",
                "tool_input": {"input": "git push"}, "session_id": "s"}
        result = subprocess.run(
            [sys.executable, str(HOOK)], input=json.dumps(data),
            capture_output=True, text=True, env=run_env, timeout=30)
        self.assertEqual(result.returncode, 2)

    # -- escape hatch / off switch -----------------------------------------

    def test_escape_hatch_needs_env_and_marker(self):
        command = "git push origin HEAD:master"
        self.assertEqual(
            self.run_hook(command, DISPATCH_GUARD_ALLOW="1").returncode, 2)
        (self.task_dir / MARKER).write_text("approved by test\n")
        self.assertEqual(self.run_hook(command).returncode, 2)
        result = self.run_hook(command, DISPATCH_GUARD_ALLOW="1")
        self.assertEqual(result.returncode, 0)
        self.assertIn("decision=allow-escape", self.log_lines()[-1])

    def test_off_switch(self):
        result = self.run_hook("git push", DISPATCH_GUARD="off")
        self.assertEqual(result.returncode, 0)
        self.assertIn("rule=off-switch", self.log_lines()[-1])

    # -- logging hygiene ---------------------------------------------------

    def test_log_redacts_secrets_and_truncates(self):
        secret = "sup3rsecretvalue"
        result = self.run_hook(
            "git push https://user:%s@example.com/x.git" % secret)
        self.assertEqual(result.returncode, 2)
        line = self.log_lines()[-1]
        self.assertNotIn(secret, line)
        self.assertLessEqual(len(line), 400)
        self.run_hook("git push " + "a" * 500)
        logged_cmd = self.log_lines()[-1].split("cmd=", 1)[1]
        self.assertLessEqual(len(logged_cmd), 203)

    def test_malformed_payload_allows(self):
        result = subprocess.run(
            [sys.executable, str(HOOK)], input="not json",
            capture_output=True, text=True, env=dict(self.env), timeout=30)
        self.assertEqual(result.returncode, 0)

    # -- PostToolUse audit -------------------------------------------------

    def run_raw(self, obj: dict):
        return subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps(obj),
            capture_output=True, text=True, env=dict(self.env), timeout=30)

    def test_posttooluse_audits_and_never_blocks(self):
        # Even a would-be-denied command only gets an observe line — the
        # tool already ran; PreToolUse had its chance to block.
        result = self.run_raw({
            "hook_event_name": "PostToolUse", "tool_name": "exec",
            "tool_input": {"command": "git push origin x"},
            "tool_response": {"success": False, "output": "",
                              "error": "rejected"},
            "tool_use_id": "t1"})
        self.assertEqual(result.returncode, 0)
        self.assertIn("decision=observe", self.log_lines()[-1])
        self.assertIn("rule=posttooluse", self.log_lines()[-1])
        self.assertIn("tool=exec", self.log_lines()[-1])

    def test_posttooluse_payload_shape_without_event_name(self):
        # tool_response is the authoritative PostToolUse signal — a
        # version that omits hook_event_name must not fall into the
        # PreToolUse deny path.
        result = self.run_raw({
            "tool_name": "write",
            "tool_input": {"file_path": "/tmp/x.txt"},
            "tool_response": {"success": True, "output": "", "error": None}})
        self.assertEqual(result.returncode, 0)
        self.assertIn("rule=posttooluse", self.log_lines()[-1])

    def test_posttooluse_write_tool_logged(self):
        result = self.run_raw({
            "hook_event_name": "PostToolUse", "tool_name": "edit",
            "tool_input": {"file_path": "/wt/foo.py"},
            "tool_response": {"success": True, "output": "", "error": None}})
        self.assertEqual(result.returncode, 0)
        line = self.log_lines()[-1]
        self.assertIn("tool=edit", line)
        self.assertIn("/wt/foo.py", line)


class DispatchGuardInstallTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.wt = Path(self._tmp.name)
        self.hooks = self.wt / ".devin" / "hooks.v1.json"

    def tearDown(self):
        self._tmp.cleanup()

    def install(self):
        return subprocess.run(
            [sys.executable, str(HOOK), "--install", str(self.wt)],
            capture_output=True, text=True, timeout=30)

    def test_install_creates_merged_hook_entry(self):
        self.assertEqual(self.install().returncode, 0)
        data = json.loads(self.hooks.read_text())
        entries = data["PreToolUse"]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["matcher"], "^(exec|write_to_process)$")
        command = entries[0]["hooks"][0]["command"]
        self.assertIn(str(HOOK), command)
        self.assertTrue(command.startswith("python3 "))

    def test_install_preserves_existing_hooks(self):
        self.hooks.parent.mkdir(parents=True)
        existing = {"PreToolUse": [
            {"matcher": "edit", "hooks": [
                {"type": "command", "command": "./scripts/check-edit.sh"}]}],
            "UserPromptSubmit": []}
        self.hooks.write_text(json.dumps(existing))
        self.assertEqual(self.install().returncode, 0)
        data = json.loads(self.hooks.read_text())
        self.assertEqual(data["UserPromptSubmit"], [])
        self.assertEqual(len(data["PreToolUse"]), 2)
        self.assertEqual(data["PreToolUse"][0], existing["PreToolUse"][0])

    def test_install_wires_posttooluse_audit(self):
        self.assertEqual(self.install().returncode, 0)
        data = json.loads(self.hooks.read_text())
        post = data["PostToolUse"]
        self.assertEqual(len(post), 1)
        self.assertEqual(post[0]["matcher"],
                         "^(exec|write_to_process|write|edit|notebook_edit)$")
        self.assertIn(str(HOOK), post[0]["hooks"][0]["command"])

    def test_install_is_idempotent(self):
        self.assertEqual(self.install().returncode, 0)
        before = self.hooks.read_text()
        self.assertEqual(self.install().returncode, 0)
        self.assertEqual(self.hooks.read_text(), before)

    def test_install_refuses_invalid_existing_file(self):
        self.hooks.parent.mkdir(parents=True)
        self.hooks.write_text("{not json")
        self.assertEqual(self.install().returncode, 1)
        self.assertEqual(self.hooks.read_text(), "{not json")


if __name__ == "__main__":
    unittest.main()
