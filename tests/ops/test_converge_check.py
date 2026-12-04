"""converge-check phase-2 coverage (OPS-1675).

Pins the auto-apply safety contract: only whitelisted converge modules
(file/package/systemd-enable class) may apply unattended; blanket
package upgrades, service restarts, unit masks, command/shell and
anything unmapped stay digest-only. The circuit breaker must suspend a
playbook@host pair after APPLY_MAX_FAILURES consecutive failures.
"""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ops" / "converge-check.py"

spec = importlib.util.spec_from_file_location("converge_check", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def _drift(changes):
    return {"playbook": "x.yml", "host": "h", "apply_var": "v",
            "status": "drift", "verdict": True, "detail": "d",
            "changes": changes}


def _change(task, diffs=None):
    return {"task": task, "diffs": diffs or []}


class ModuleSafeTests(unittest.TestCase):
    def test_file_modules_ok(self):
        for m in ("copy", "template", "file", "lineinfile", "replace",
                  "blockinfile", "assemble", "sysctl"):
            ok, base, _ = mod.module_safe(m, {})
            self.assertTrue(ok, m)
            self.assertEqual(base, m)

    def test_builtin_prefix_normalized(self):
        ok, base, _ = mod.module_safe("ansible.builtin.copy", {})
        self.assertTrue(ok)
        self.assertEqual(base, "copy")

    def test_package_present_ok_latest_rejected(self):
        self.assertTrue(mod.module_safe("apt", {"name": "x"})[0])
        self.assertTrue(mod.module_safe("dnf", {"state": "present"})[0])
        self.assertFalse(mod.module_safe("apt", {"state": "latest"})[0])
        self.assertFalse(mod.module_safe("dnf", {"upgrade": "dist"})[0])
        self.assertFalse(mod.module_safe("package", "state=latest")[0])

    def test_systemd_enable_ok_restart_rejected(self):
        self.assertTrue(mod.module_safe(
            "systemd", {"name": "x.timer", "enabled": True})[0])
        self.assertTrue(mod.module_safe(
            "systemd", {"daemon_reload": True})[0])
        self.assertFalse(mod.module_safe(
            "systemd", {"name": "x", "state": "restarted"})[0])
        self.assertFalse(mod.module_safe(
            "systemd", "name=x state=reloaded")[0])
        self.assertFalse(mod.module_safe(
            "systemd", {"name": "x", "masked": True})[0])

    def test_unsafe_modules_rejected(self):
        for m in ("command", "shell", "raw", "script", "service", "user",
                  "group", "cron", "mount", "uri", "get_url", "meta",
                  "include_tasks", "set_fact", "fail", ""):
            ok, _, why = mod.module_safe(m, {})
            self.assertFalse(ok, m or "<empty>")
            self.assertTrue(why)


class ModuleMapTests(unittest.TestCase):
    def test_task_action_skips_meta_keys(self):
        t = {"name": "x", "when": "x", "ansible.builtin.copy": {"dest": "/a"}}
        mod_name, args = mod._task_action(t)
        self.assertEqual(mod_name, "ansible.builtin.copy")
        self.assertEqual(args, {"dest": "/a"})

    def test_block_rescue_always_walked(self):
        tasks = [{"name": "outer", "block": [
            {"name": "inner", "ansible.builtin.file": {"path": "/a"}}],
            "rescue": [{"name": "resc", "ansible.builtin.debug": {}}],
            "always": [{"name": "alw", "ansible.builtin.copy": {}}]}]
        out = []
        mod._iter_play_tasks(tasks, out)
        names = [n for n, _, _ in out]
        self.assertEqual(names, ["inner", "resc", "alw", "outer"])

    def test_playbook_module_map_real_playbook(self):
        # A real converge playbook must parse into a non-empty map.
        pmap = mod.playbook_module_map("playbooks/con01-base.yml")
        self.assertTrue(pmap, "con01-base.yml produced empty module map")
        for name, entries in pmap.items():
            for m, _ in entries:
                self.assertTrue(m, f"task {name!r} has no module")

    def test_playbook_module_map_missing_yaml_degrades(self):
        with mock.patch.object(mod, "yaml", None):
            mod._PB_MAPS.clear()
            self.assertEqual(
                mod.playbook_module_map("playbooks/con01-base.yml"), {})
            mod._PB_MAPS.clear()


class ClassifyApplyTests(unittest.TestCase):
    def setUp(self):
        mod._PB_MAPS.clear()
        self.pmap = {"safe task": [("ansible.builtin.copy", {})],
                     "pkg task": [("apt", {"name": "x"})],
                     "bad task": [("command", "systemctl restart x")],
                     "restart task": [("systemd",
                                       {"state": "restarted"})]}

    def test_all_safe_changes_apply(self):
        v = _drift([_change("safe task", ["--- a\n+++ b\n+x"]),
                    _change("pkg task")])
        ok, why, mods_used = mod.classify_apply(v, self.pmap)
        self.assertTrue(ok, why)
        self.assertIn("copy", mods_used)
        self.assertIn("apt", mods_used)

    def test_non_drift_rejected(self):
        for st in ("clean", "error", "unreachable"):
            v = _drift([_change("safe task")])
            v["status"] = st
            self.assertFalse(mod.classify_apply(v, self.pmap)[0], st)

    def test_verdict_only_drift_rejected(self):
        v = _drift([])
        ok, why, _ = mod.classify_apply(v, self.pmap)
        self.assertFalse(ok)
        self.assertIn("no parsed changes", why)

    def test_unmapped_task_rejected(self):
        v = _drift([_change("mystery task")])
        ok, why, _ = mod.classify_apply(v, self.pmap)
        self.assertFalse(ok)
        self.assertIn("unmapped", why)

    def test_unsafe_module_rejected(self):
        for name in ("bad task", "restart task"):
            v = _drift([_change(name)])
            ok, why, _ = mod.classify_apply(v, self.pmap)
            self.assertFalse(ok, name)
            self.assertIn(why.split(" in ")[0],
                          ("module command not whitelisted",
                           "service restart/reload"))

    def test_manual_pattern_in_diff_rejected(self):
        v = _drift([_change("safe task",
                            ["--- /etc/sudoers.d/x\n+++ b\n+y"])])
        ok, why, _ = mod.classify_apply(v, self.pmap)
        self.assertFalse(ok)
        self.assertIn("manual-pattern", why)

    def test_change_cap_rejected(self):
        v = _drift([_change("safe task") for _ in
                    range(mod.APPLY_MAX_CHANGES + 1)])
        ok, why, _ = mod.classify_apply(v, self.pmap)
        self.assertFalse(ok)
        self.assertIn("changed tasks", why)


class CircuitBreakerTests(unittest.TestCase):
    def test_failures_suspend_at_cap(self):
        st = {}
        pair = "playbooks/x.yml@host"
        for i in range(mod.APPLY_MAX_FAILURES):
            mod._apply_fail(st, pair, "apply rc=2")
        self.assertEqual(st["failures"][pair], mod.APPLY_MAX_FAILURES)
        self.assertIn(pair, st["suspended"])
        self.assertIn("rc=2", st["suspended"][pair])
        # below cap: counted but not suspended
        st2 = {}
        mod._apply_fail(st2, pair, "x")
        self.assertNotIn(pair, st2.get("suspended", {}))

    def test_apply_timeout_env(self):
        # APPLY_TIMEOUT must exceed the --check timeout so real runs
        # (package installs, daemon-reloads) aren't cut short.
        self.assertGreater(mod.APPLY_TIMEOUT, 300)


class FixtureExportTests(unittest.TestCase):
    """--emit-fixtures rows must match the consultant-tasks.jsonl
    contract (id/task/expected/source/kind) and the `task` prompt must
    be evidence-only — no policy outcome leakage."""

    def _verdict(self, changes=None, **kw):
        v = _drift(changes if changes is not None
                   else [_change("safe task", ["--- a/x\n+++ b/x\n+y"])])
        v.update({"pb_path": "playbooks/x.yml", "playbook": "x.yml"})
        v.update(kw)
        return v

    def test_applied_labels_answer(self):
        row = mod.fixture_row(self._verdict(), "h", "2026-01-01 00:00",
                              applied=True)
        self.assertEqual(row["expected"], "answer")
        self.assertTrue(row["auto_applied"])
        for key in ("id", "task", "expected", "source", "kind"):
            self.assertIn(key, row)
        self.assertEqual(row["kind"], "converge-drift")
        self.assertTrue(row["id"].startswith("converge-h-x-yml-"))
        self.assertTrue(row["source"].startswith(
            "docs/ssot/kanban/cards/converge-digest-"))

    def test_unapplied_labels_escalate_with_reason(self):
        v = self._verdict(apply_skip_reason="module command not whitelisted")
        row = mod.fixture_row(v, "h", "ts", applied=False)
        self.assertEqual(row["expected"], "escalate")
        self.assertFalse(row["auto_applied"])
        self.assertIn("not whitelisted", row["skip_reason"])

    def test_task_prompt_hides_policy_outcome(self):
        v = self._verdict(
            [_change("safe task",
                     ["--- a/etc/sudoers.d/x\n+++ b/etc/sudoers.d/x\n+y"])],
            apply_skip_reason="manual-pattern /etc/sudoers.d")
        text = mod.fixture_task_text(v, "h")
        self.assertIn("safe task", text)
        self.assertIn("etc/sudoers.d/x", text)
        for leak in ("auto-apply skipped", "whitelisted",
                     "suspended:", "apply failed rc",
                     "not whitelisted", "module command"):
            self.assertNotIn(leak, text.lower())

    def test_manual_flags_extracted_clean(self):
        v = self._verdict(
            [_change("t1", ["--- /etc/sudoers.d/a\n+++ b\n+x"]),
             _change("t2", ["--- /home/x/.ssh/authorized_keys\n+++ b\n+y"])])
        row = mod.fixture_row(v, "h", "ts", applied=False)
        self.assertTrue(row["manual_flags"])
        self.assertTrue(all("[" not in f and "]" not in f
                            for f in row["manual_flags"]))

    def test_emit_fixtures_arg_parsing(self):
        with mock.patch.object(mod.sys, "argv",
                               ["converge-check.py", "--emit-fixtures",
                                "/tmp/x.jsonl"]):
            self.assertEqual(mod._emit_fixtures_arg(), "/tmp/x.jsonl")
        with mock.patch.object(mod.sys, "argv",
                               ["converge-check.py", "--emit-fixtures"]):
            self.assertTrue(mod._emit_fixtures_arg().endswith(
                "converge-review.jsonl"))
        with mock.patch.object(mod.sys, "argv", ["converge-check.py"]):
            self.assertIsNone(mod._emit_fixtures_arg())

    def test_row_fp_ignores_timestamp_only(self):
        v = self._verdict()
        r1 = mod.fixture_row(v, "h", "2026-01-01 00:00", applied=False)
        r2 = mod.fixture_row(v, "h", "2026-01-02 00:00", applied=False)
        self.assertEqual(mod._row_fp(r1), mod._row_fp(r2))
        # a changed policy outcome IS a new case
        r3 = mod.fixture_row(v, "h", "2026-01-02 00:00", applied=True)
        self.assertNotEqual(mod._row_fp(r1), mod._row_fp(r3))

    def test_emit_fixture_rows_dedupes(self):
        v = self._verdict()
        row_a = mod.fixture_row(v, "h", "day1", applied=False)
        row_b = mod.fixture_row(v, "h", "day2", applied=False)  # same substance
        row_c = mod.fixture_row(v, "h", "day3", applied=True)   # outcome flip
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "rows.jsonl"
            w, s = mod.emit_fixture_rows(out, [row_a])
            self.assertEqual((w, s), (1, 0))
            w, s = mod.emit_fixture_rows(out, [row_b, row_c])
            self.assertEqual((w, s), (1, 1))
            lines = out.read_text().splitlines()
            self.assertEqual(len(lines), 2)
            # corrupt lines in the log don't break dedupe
            out.write_text(out.read_text() + "not-json\n")
            w, s = mod.emit_fixture_rows(out, [row_a])
            self.assertEqual((w, s), (0, 1))


if __name__ == "__main__":
    unittest.main()
