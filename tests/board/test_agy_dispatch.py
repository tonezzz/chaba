"""Pure local tests for scripts/devin/agy-dispatch.sh.

No network, no systemd, and no real secrets.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "devin" / "agy-dispatch.sh"


def _make_fake_agy(tmpdir: Path) -> Path:
    fake = tmpdir / "fake-agy"
    fake.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    return fake


def _write_key_file(path: Path, content: str) -> Path:
    path.write_text(content, encoding="utf-8")
    path.chmod(0o600)
    return path


class AgyDispatchTest(unittest.TestCase):
    def _run(self, *args: str, env_extra: dict[str, str] | None = None):
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": "/tmp/nonexistent-agy-home",
        }
        if env_extra:
            env.update(env_extra)
        return subprocess.run(
            ["bash", str(SCRIPT), *args],
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )

    def test_bash_syntax_ok(self):
        r = subprocess.run(["bash", "-n", str(SCRIPT)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_preflight_api_key_ok_and_no_secret_leak(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            fake = _make_fake_agy(tmp)
            secret = "test-dummy-never-print-12345"
            kf = _write_key_file(tmp / "agy-gemini.env",
                                 f"GEMINI_API_KEY={secret}\n")
            r = self._run("preflight", env_extra={
                "AGY_BIN": str(fake),
                "AGY_AUTH_MODE": "api_key",
                "AGY_API_KEY_FILE": str(kf),
            })
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("ok auth_mode=api_key", r.stdout)
            self.assertNotIn(secret, r.stdout)
            self.assertNotIn(secret, r.stderr)

    def test_preflight_fails_when_key_missing_or_empty(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            fake = _make_fake_agy(tmp)
            missing = tmp / "does-not-exist.env"
            r1 = self._run("preflight", env_extra={
                "AGY_BIN": str(fake),
                "AGY_AUTH_MODE": "api_key",
                "AGY_API_KEY_FILE": str(missing),
            })
            self.assertNotEqual(r1.returncode, 0)

            empty = _write_key_file(tmp / "empty.env", "GEMINI_API_KEY=\n")
            r2 = self._run("preflight", env_extra={
                "AGY_BIN": str(fake),
                "AGY_AUTH_MODE": "api_key",
                "AGY_API_KEY_FILE": str(empty),
            })
            self.assertNotEqual(r2.returncode, 0)

            proxy_key = _write_key_file(
                tmp / "proxy.env", "GEMINI_API_KEY=sk-proxy-key\n")
            r3 = self._run("preflight", env_extra={
                "AGY_BIN": str(fake),
                "AGY_AUTH_MODE": "api_key",
                "AGY_API_KEY_FILE": str(proxy_key),
            })
            self.assertNotEqual(r3.returncode, 0)

    def test_model_filter_by_auth_mode(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            fake = _make_fake_agy(tmp)
            kf = _write_key_file(tmp / "agy.env", "GEMINI_API_KEY=dummy\n")
            base = {
                "AGY_BIN": str(fake),
                "AGY_AUTH_MODE": "api_key",
                "AGY_API_KEY_FILE": str(kf),
            }

            for good in ("gemini-4-hydrogen-high", "gemini-3.8-flash-high"):
                r = self._run("preflight", env_extra={
                    **base, "DISPATCH_MODEL": good})
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn(f"model={good}", r.stdout)

            for bad in ("litellm/agent-local", "swe-2-high",
                        "claude-sonnet-5-5-high"):
                r = self._run("preflight", env_extra={
                    **base, "DISPATCH_MODEL": bad})
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn("not valid for agy auth_mode=api_key", r.stderr)
                self.assertIn("model=gemini-4-hydrogen-high", r.stdout)

            r_acct = self._run("preflight", env_extra={
                "AGY_BIN": str(fake),
                "AGY_AUTH_MODE": "account",
                "DISPATCH_MODEL": "claude-sonnet-5-5-high",
            })
            self.assertEqual(r_acct.returncode, 0, r_acct.stderr)
            self.assertIn("model=claude-sonnet-5-5-high", r_acct.stdout)

    def test_settings_json_api_key_and_account(self):
        r_api = self._run("_settings", env_extra={
            "AUTH_MODE": "api_key",
            "AGY_AUTH_MODE": "api_key",
            "HOME": "/home/tester",
        })
        self.assertEqual(r_api.returncode, 0, r_api.stderr)
        cfg_api = json.loads(r_api.stdout)
        self.assertEqual(cfg_api.get("modelProvider"), "gemini")
        self.assertTrue(cfg_api.get("disableSlashCommands"))
        deny = (cfg_api.get("permissions") or {}).get("deny") or []
        self.assertIn("write_file(/home/tester/CascadeProjects/chaba/**)", deny)
        self.assertIn("write_file(/home/tester/CascadeProjects/chaba-tony-dell/**)", deny)
        self.assertIn("write_file(**/docs/ssot/kanban/cards/**)", deny)

        r_acct = self._run("_settings", env_extra={
            "AGY_AUTH_MODE": "account",
            "HOME": "/home/tester",
        })
        self.assertEqual(r_acct.returncode, 0, r_acct.stderr)
        cfg_acct = json.loads(r_acct.stdout)
        self.assertNotIn("modelProvider", cfg_acct)
        self.assertTrue(cfg_acct.get("disableSlashCommands"))

    def test_session_id_parser_reads_init_and_result(self):
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            tr = tdir / "transcript.jsonl"
            tr.write_text("\n".join([
                "non-json diagnostic line",
                json.dumps({"event": "init", "conversation_id": "conv-init-1"}),
                json.dumps({"event": "step_update", "step_update": {"state": "DONE"}}),
                json.dumps({"event": "result", "result": {"conversation_id": "conv-final-2", "status": "SUCCESS"}}),
            ]) + "\n", encoding="utf-8")
            r = self._run("_session_id", str(tdir))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.strip(), "conv-final-2")

            tr.write_text(
                json.dumps({"event": "init", "conversation_id": "conv-only-init"}) + "\n",
                encoding="utf-8",
            )
            r2 = self._run("_session_id", str(tdir))
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertEqual(r2.stdout.strip(), "conv-only-init")


if __name__ == "__main__":
    unittest.main()
