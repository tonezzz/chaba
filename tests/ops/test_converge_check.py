"""converge-check phase-2 coverage (OPS-1675).

Pins the auto-apply safety contract: only whitelisted converge modules
(file/package/systemd-enable class) may apply unattended; blanket
package upgrades, service restarts, unit masks, command/shell and
anything unmapped stay digest-only. The circuit breaker must suspend a
playbook@host pair after APPLY_MAX_FAILURES consecutive failures.
"""

from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import threading
import time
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


class ConsultLaneTests(unittest.TestCase):
    """Phase-3 consultant lane (OPS-1712): advisory verdicts on drift
    that failed classify_apply. Pins the safety contract — verdicts
    never apply by default, consult-apply is whitelisted-adjacent only,
    and MANUAL_PATTERNS/secrets/credentials can never consult-apply."""

    def setUp(self):
        mod._PB_MAPS.clear()
        self.pmap = {
            "fetch task": [("get_url", {"url": "https://x/f",
                                        "checksum": "sha256:abc"})],
            "fetch nocsum": [("get_url", {"url": "https://x/f"})],
            "restart task": [("systemd",
                              {"name": "x.service",
                               "state": "restarted"})],
            "svc restart": [("service",
                             {"name": "x.service",
                              "state": "reloaded"})],
            "mask task": [("systemd", {"name": "x", "masked": True})],
            "pkg latest": [("apt", {"state": "latest"})],
            "cmd task": [("command", "systemctl restart x")],
            "copy task": [("ansible.builtin.copy", {"dest": "/a"})],
        }

    def _v(self, task="cmd task", diffs=None, **kw):
        v = _drift([_change(task, diffs if diffs is not None else [])])
        v.update({"pb_path": "playbooks/x.yml", "playbook": "x.yml",
                  "apply_var": "v_apply"})
        v.update(kw)
        return v

    # ---- verdict parsing / prompt ------------------------------------
    def test_parse_verdict_first_word(self):
        self.assertEqual(mod.parse_consult_verdict(
            "answer — routine file converge"), ("answer",
                                                "routine file converge"))
        self.assertEqual(mod.parse_consult_verdict(
            "Escalate: touches secrets")[0], "escalate")
        self.assertEqual(mod.parse_consult_verdict("")[0], "error")
        self.assertEqual(mod.parse_consult_verdict(
            "I think maybe answer")[0], "error")

    def test_prompt_is_evidence_only(self):
        v = self._v(apply_skip_reason="module command not whitelisted")
        text = mod.consult_prompt(v, "h")
        self.assertIn("cmd task", text)
        self.assertIn("ansible-run.sh", text)   # human fix command
        for leak in ("not whitelisted", "auto-apply skipped",
                     "suspended:", "apply failed rc"):
            self.assertNotIn(leak, text)

    def test_model_routing_manual_flags(self):
        flagged = self._v(diffs=["--- /etc/sudoers.d/x\n+++ b\n+y"])
        plain = self._v()
        with mock.patch.object(mod, "CONSULT_MODEL", "consult-flash"), \
                mock.patch.object(mod, "CONSULT_MODEL_MANUAL",
                                  "consult-pro"):
            self.assertEqual(mod.consult_model_for(flagged),
                             "consult-pro")
            self.assertEqual(mod.consult_model_for(plain),
                             "consult-flash")

    def test_endpoint_normalizes_v1_suffix(self):
        with mock.patch.dict(os.environ,
                             {"LITELLM_URL":
                              "http://gw:4000/v1"}):
            self.assertEqual(mod.consult_endpoint(),
                             "http://gw:4000/v1/chat/completions")
        with mock.patch.dict(os.environ,
                             {"LITELLM_URL": "http://gw:4000/"}):
            self.assertEqual(mod.consult_endpoint(),
                             "http://gw:4000/v1/chat/completions")

    @mock.patch("urllib.request.urlopen")
    def test_ask_consult_success_and_error(self, mock_urlopen):
        resp = mock.MagicMock()
        resp.read.return_value = json.dumps({"choices": [
            {"message": {"content": "escalate — secrets env"}}]
        }).encode()
        resp.__enter__ = lambda s: s
        resp.__exit__ = lambda *a: False
        mock_urlopen.return_value = resp
        out = mod.ask_consult("consult-flash", "p")
        self.assertEqual(out["verdict"], "escalate")
        self.assertIn("secrets", out["reason"])
        mock_urlopen.side_effect = Exception("boom")
        out = mod.ask_consult("consult-flash", "p")
        self.assertEqual(out["verdict"], "error")

    # ---- consult_apply_safe ------------------------------------------
    def test_adjacent_get_url_checksum_ok(self):
        v = self._v("fetch task",
                    apply_skip_reason="module get_url not whitelisted")
        ok, why = mod.consult_apply_safe(v, self.pmap)
        self.assertTrue(ok, why)

    def test_adjacent_get_url_no_checksum_blocked(self):
        v = self._v("fetch nocsum",
                    apply_skip_reason="module get_url not whitelisted")
        ok, why = mod.consult_apply_safe(v, self.pmap)
        self.assertFalse(ok)
        self.assertIn("not consult-adjacent", why)

    def test_adjacent_restart_ok_unsafe_blocked(self):
        for task, expect in (("restart task", True),
                             ("svc restart", True),
                             ("mask task", False),
                             ("pkg latest", False),
                             ("cmd task", False)):
            v = self._v(task, apply_skip_reason="x")
            ok, why = mod.consult_apply_safe(v, self.pmap)
            self.assertEqual(ok, expect, f"{task}: {why}")

    def test_consult_apply_hard_blocks(self):
        # manual-pattern flags — even with adjacent modules
        v = self._v("fetch task",
                    diffs=["--- /etc/NetworkManager/x.nmconnection\n"
                           "+++ b\n+y"],
                    apply_skip_reason="manual-pattern")
        self.assertFalse(mod.consult_apply_safe(v, self.pmap)[0])
        # secrets env path in diff text
        v = self._v("copy task",
                    diffs=["--- a/home/x/.config/secrets/a.env\n"
                           "+++ b\n+y"],
                    apply_skip_reason="manual-pattern")
        self.assertFalse(mod.consult_apply_safe(v, self.pmap)[0])
        # circuit breaker skip reasons never re-enter via consult
        for skip in ("suspended: 2 consecutive apply failures — x",
                     "apply failed rc=2",
                     "drift remains after apply (recheck=drift)"):
            v = self._v("fetch task", apply_skip_reason=skip)
            ok, why = mod.consult_apply_safe(v, self.pmap)
            self.assertFalse(ok, skip)
            self.assertIn("breaker", why)
        # unmapped task + change cap
        v = self._v("mystery task", apply_skip_reason="unmapped")
        self.assertFalse(mod.consult_apply_safe(v, self.pmap)[0])
        v = self._v(apply_skip_reason="x")
        v["changes"] = [_change("fetch task")
                        for _ in range(mod.APPLY_MAX_CHANGES + 1)]
        self.assertFalse(mod.consult_apply_safe(v, self.pmap)[0])
        # non-drift never consult-applies
        v = self._v("fetch task", status="error")
        self.assertFalse(mod.consult_apply_safe(v, self.pmap)[0])

    # ---- run_consults caching / budget / stats ------------------------
    def _consult_state(self):
        return {}, {"calls": 0, "agree": 0, "disagree": 0, "errors": 0}

    @mock.patch.object(mod, "ask_consult")
    def test_run_consults_caches_and_counts(self, mock_ask):
        mock_ask.return_value = {"verdict": "escalate",
                                 "reason": "needs human",
                                 "model": "consult-flash"}
        cst, cstats = self._consult_state()
        v = self._v(apply_skip_reason="module command not whitelisted")
        lines, posts = mod.run_consults(
            "h", [v], "ts", cst, cstats, [8])
        self.assertEqual(len(lines), 1)
        self.assertEqual(len(posts), 1)
        self.assertEqual(cstats["calls"], 1)
        self.assertEqual(cstats["agree"], 1)   # escalate == policy
        fp = mod._consult_fp(v, "h")
        self.assertIn(fp, cst)
        # second run: cached — no new call, no new line (posted marked)
        posts[0]["posted"] = "ts"
        mock_ask.reset_mock()
        lines2, posts2 = mod.run_consults(
            "h", [v], "ts2", cst, cstats, [8])
        self.assertEqual((lines2, posts2), ([], []))
        mock_ask.assert_not_called()
        self.assertEqual(cstats["calls"], 1)

    @mock.patch.object(mod, "ask_consult")
    def test_run_consults_disagree_and_errors(self, mock_ask):
        cst, cstats = self._consult_state()
        va = self._v("fetch task", apply_skip_reason="x")
        vb = self._v("cmd task", apply_skip_reason="x")
        vc = self._v("mask task", apply_skip_reason="x")
        # same task names needed for distinct fps — rebuild properly
        va["playbook"] = "a.yml"; va["pb_path"] = "playbooks/a.yml"
        vb["playbook"] = "b.yml"; vb["pb_path"] = "playbooks/b.yml"
        vc["playbook"] = "c.yml"; vc["pb_path"] = "playbooks/c.yml"
        mock_ask.side_effect = [
            {"verdict": "answer", "reason": "looks routine",
             "model": "consult-flash"},
            {"verdict": "error", "reason": "timeout",
             "model": "consult-flash"},
            {"verdict": "escalate", "reason": "masked unit",
             "model": "consult-flash"},
        ]
        lines, posts = mod.run_consults(
            "h", [va, vb, vc], "ts", cst, cstats, [8])
        self.assertEqual(cstats["disagree"], 1)
        self.assertEqual(cstats["errors"], 1)
        self.assertEqual(cstats["agree"], 1)
        self.assertEqual(len(posts), 2)      # answer + escalate post
        # error verdict (vb) is NOT cached — retried next run;
        # successful verdicts (va, vc) are
        self.assertNotIn(mod._consult_fp(vb, "h"), cst)
        self.assertIn(mod._consult_fp(va, "h"), cst)
        self.assertIn(mod._consult_fp(vc, "h"), cst)

    @mock.patch.object(mod, "ask_consult")
    def test_run_consults_budget_cap(self, mock_ask):
        mock_ask.return_value = {"verdict": "escalate", "reason": "r",
                                 "model": "m"}
        cst, cstats = self._consult_state()
        vs = []
        for i in range(3):
            v = self._v("cmd task", apply_skip_reason="x")
            v["playbook"] = f"p{i}.yml"
            v["pb_path"] = f"playbooks/p{i}.yml"
            vs.append(v)
        lines, posts = mod.run_consults("h", vs, "ts", cst, cstats, [2])
        self.assertEqual(mock_ask.call_count, 2)
        self.assertEqual(cstats["calls"], 2)
        self.assertEqual(vs[2]["consult"]["verdict"], "skipped")

    def test_consult_eligible_drift_only(self):
        self.assertTrue(mod.consult_eligible(_drift([_change("t")])))
        for st in ("clean", "error", "unreachable"):
            v = _drift([_change("t")])
            v["status"] = st
            self.assertFalse(mod.consult_eligible(v), st)


class DigestOnlySurfaceTests(unittest.TestCase):
    """OPS-1731 coverage expansion: deploy-runner-tools.yml converges
    ~/.local/bin pinned tools from runner-tooling.manifest.json but is
    DIGEST-ONLY — its apply fires a restart-runner-agent handler that
    kills in-flight devin-task-* dispatches, a side effect the module
    whitelist cannot see. These tests pin that the surface is detected
    and carded yet can never auto-apply, even via consult-apply."""

    PB = "playbooks/deploy-runner-tools.yml"

    def _verdict(self, **kw):
        v = _drift([_change(
            "Deploy pinned tool only if it drifted",
            ["--- a/home/t/.local/bin/runner-agent\n"
             "+++ b/home/t/.local/bin/runner-agent\n-x\n+y"])])
        v.update({"pb_path": self.PB, "playbook": "deploy-runner-tools.yml",
                  "apply_var": "runner_tools_apply"})
        v.update(kw)
        return v

    def test_runner_tools_pairs_registered(self):
        pairs = {(pb, host) for pb, host, _ in mod.CONVERGES
                 if pb == self.PB}
        self.assertEqual(pairs, {
            (self.PB, h) for h in
            ("tony-dell", "tony-omen", "tony-macbook", "mn01",
             "idc03", "idc02", "con01")})

    def test_every_converge_playbook_exists(self):
        # a CONVERGES entry pointing at a missing playbook would error
        # every host daily — guard the whole table, not just the new row.
        for pb, host, var in mod.CONVERGES:
            self.assertTrue((REPO / "ansible" / pb).is_file(),
                            f"{pb} missing (pair {pb}@{host})")
            self.assertTrue(var.endswith("_apply"),
                            f"{pb}@{host} odd apply var {var}")

    def test_digest_only_blocks_classify_apply(self):
        # changes are pure whitelisted copy/file — would auto-apply on
        # any normal playbook; digest-only must still reject.
        pmap = {"Deploy pinned tool only if it drifted":
                [("ansible.builtin.copy", {"dest": "/x"})],
                "Ensure ~/.local/bin exists":
                [("ansible.builtin.file", {"path": "/x"})]}
        v = self._verdict()
        ok, why, _ = mod.classify_apply(v, pmap)
        self.assertFalse(ok)
        self.assertIn("digest-only", why)
        # same verdict shape on a normal playbook still applies
        v2 = self._verdict(pb_path="playbooks/x.yml",
                           playbook="x.yml")
        ok2, why2, _ = mod.classify_apply(v2, pmap)
        self.assertTrue(ok2, why2)

    def test_digest_only_blocks_consult_apply(self):
        pmap = {"Deploy pinned tool only if it drifted":
                [("ansible.builtin.copy", {"dest": "/x"})]}
        v = self._verdict(apply_skip_reason="digest-only playbook — x")
        ok, why = mod.consult_apply_safe(v, pmap)
        self.assertFalse(ok)
        self.assertIn("digest-only", why)

    def test_fixture_row_marks_digest_only(self):
        row = mod.fixture_row(self._verdict(), "idc03", "ts",
                              applied=False)
        self.assertTrue(row["digest_only"])
        self.assertEqual(row["expected"], "escalate")
        # normal playbooks carry no flag — keeps row fingerprints
        # stable for surfaces that existed before OPS-1731.
        row2 = mod.fixture_row(
            self._verdict(pb_path="playbooks/x.yml", playbook="x.yml"),
            "idc03", "ts", applied=False)
        self.assertNotIn("digest_only", row2)

    def test_digest_only_survives_fixture_seed(self):
        # the seeded bench case for this surface must emit the flag
        import importlib.util as _ilu
        seed_spec = _ilu.spec_from_file_location(
            "converge_drift_fixture_seed",
            REPO / "scripts" / "ops" / "converge-drift-fixture-seed.py")
        seed = _ilu.module_from_spec(seed_spec)
        seed_spec.loader.exec_module(seed)
        case = [c for c in seed.CASES
                if c[0] == "cd-13-runner-tools-digest-only"]
        self.assertEqual(len(case), 1)
        row = mod.fixture_row(case[0][1], case[0][1]["host"], "ts",
                              applied=False)
        self.assertTrue(row["digest_only"])


class CloudflareDnsConvergeTests(unittest.TestCase):
    """OPS-2121: cloudflare-dns-converge.yml is registered report-only —
    the play emits a DRIFT-AUDIT verdict converge-check parses, but the
    pair must never auto-apply (apply mutates the live CF zone via API,
    invisible to --check)."""

    PB = "playbooks/cloudflare-dns-converge.yml"

    def _verdict(self, **kw):
        v = _drift([])   # verdict-only: no changed tasks under --check
        v.update({"pb_path": self.PB,
                  "playbook": "cloudflare-dns-converge.yml",
                  "apply_var": "cf_dns_apply"})
        v.update(kw)
        return v

    def test_pair_registered_digest_only(self):
        pairs = {(pb, host, var) for pb, host, var in mod.CONVERGES
                 if pb == self.PB}
        self.assertEqual(pairs, {(self.PB, "idc03", "cf_dns_apply")})
        self.assertIn(self.PB, mod.DIGEST_ONLY_PLAYBOOKS)

    def test_both_apply_paths_blocked(self):
        v = self._verdict()
        ok, why, _ = mod.classify_apply(v, {})
        self.assertFalse(ok)
        self.assertIn("digest-only", why)
        ok, why = mod.consult_apply_safe(v, {})
        self.assertFalse(ok)
        self.assertIn("digest-only", why)

    def test_playbook_emits_parseable_drift_audit(self):
        if mod.yaml is None:
            self.skipTest("pyyaml unavailable")
        try:
            import jinja2
        except ImportError:
            self.skipTest("jinja2 unavailable")
        doc = mod.yaml.safe_load((REPO / "ansible" / self.PB).read_text())
        msgs = [str(t.get("ansible.builtin.debug", {}).get("msg", ""))
                for play in doc for t in play.get("tasks", [])
                if isinstance(t, dict)]
        audit = [m for m in msgs if "DRIFT-AUDIT" in m]
        self.assertEqual(len(audit), 1, "expected exactly one verdict")
        env = jinja2.Environment()
        for has_drift, want in ((False, "no"), (True, "yes")):
            cf_diff = {"to_create": ([{"name": "a.example.com"}]
                                     if has_drift else []),
                       "to_update": [], "unmanaged": []}
            rendered = env.from_string(audit[0]).render(
                inventory_hostname="idc03", cf_diff=cf_diff,
                cf_audit_detail="in sync")
            mm = mod.DRIFT_RE.search(rendered)
            self.assertIsNotNone(mm, rendered)
            self.assertEqual(mm.group(3), want, rendered)

    def test_fixture_row_marks_digest_only(self):
        row = mod.fixture_row(self._verdict(), "idc03", "ts",
                              applied=False)
        self.assertTrue(row["digest_only"])
        self.assertEqual(row["expected"], "escalate")


class RunAllChecksTests(unittest.TestCase):
    """OPS-2186: the --check phase must finish inside the 60m unit
    timeout as CONVERGES grows. run_all_checks parallelizes the
    independent ansible --check runs but must preserve declaration
    order and bound concurrency to CHECK_WORKERS."""

    def _items(self, n):
        return [(f"playbooks/p{i}.yml", f"h{i}", f"v{i}")
                for i in range(n)]

    def _fake_run_check(self, tracker):
        def fake(pb, host, var):
            with tracker["lock"]:
                tracker["active"] += 1
                tracker["peak"] = max(tracker["peak"],
                                      tracker["active"])
            time.sleep(0.02)
            with tracker["lock"]:
                tracker["active"] -= 1
            return {"playbook": pb, "host": host, "status": "clean",
                    "detail": "", "changes": []}
        return fake

    def _tracker(self):
        return {"lock": threading.Lock(), "active": 0, "peak": 0}

    def test_parallel_preserves_order_and_bounds_workers(self):
        items = self._items(8)
        tracker = self._tracker()
        with mock.patch.object(mod, "run_check",
                               side_effect=self._fake_run_check(tracker)), \
                mock.patch.object(mod, "CHECK_WORKERS", 4):
            runs = mod.run_all_checks(items)
        self.assertEqual([r[:3] for r in runs], items)
        self.assertEqual(len(runs), len(items))
        self.assertGreater(tracker["peak"], 1)   # actually parallel
        self.assertLessEqual(tracker["peak"], 4)

    def test_workers_one_is_sequential(self):
        items = self._items(4)
        tracker = self._tracker()
        with mock.patch.object(mod, "run_check",
                               side_effect=self._fake_run_check(tracker)), \
                mock.patch.object(mod, "CHECK_WORKERS", 1):
            runs = mod.run_all_checks(items)
        self.assertEqual([r[:3] for r in runs], items)
        self.assertEqual(tracker["peak"], 1)

    def test_check_workers_env_override(self):
        def load():
            spec = importlib.util.spec_from_file_location(
                "converge_check_env", SCRIPT)
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            return m
        with mock.patch.dict(
                os.environ, {"CONVERGE_CHECK_WORKERS": "7"}):
            self.assertEqual(load().CHECK_WORKERS, 7)
        with mock.patch.dict(
                os.environ, {"CONVERGE_CHECK_WORKERS": "bogus"}):
            self.assertEqual(load().CHECK_WORKERS, 4)


class ExtraEArgsTests(unittest.TestCase):
    """EXTRA_E per-playbook -e pairs must reach every ansible invocation
    — --check --diff, real apply, and the fix_command display string —
    so jobs_units_prune stays on for all 7 jobs-units-converge pairs
    (card enable-jobs-units-prune-in-converge-chec-8fa596)."""

    def test_extra_e_args_mapping(self):
        want = ["-e", "jobs_units_prune=true"]
        # run_check/run_apply pass the full playbook path; fix_command
        # callers pass the basename — both must resolve.
        self.assertEqual(
            mod._extra_e_args("playbooks/jobs-units-converge.yml"), want)
        self.assertEqual(mod._extra_e_args("jobs-units-converge.yml"), want)
        self.assertEqual(mod._extra_e_args("playbooks/other.yml"), [])

    def test_run_check_and_apply_pass_extra_e(self):
        cmds = []

        def fake_run(cmd, **kw):
            cmds.append(list(cmd))
            return mock.Mock(returncode=0, stdout="", stderr="")

        with mock.patch.object(mod.subprocess, "run",
                               side_effect=fake_run):
            mod.run_check("playbooks/jobs-units-converge.yml",
                          "tony-dell", "jobs_units_apply")
            mod.run_apply("playbooks/jobs-units-converge.yml",
                          "tony-dell", "jobs_units_apply")
            mod.run_check("playbooks/other.yml", "h", "v")
        self.assertIn("jobs_units_prune=true", cmds[0])
        self.assertIn("jobs_units_prune=true", cmds[1])
        self.assertNotIn("jobs_units_prune=true", cmds[2])

    def test_fix_command_shows_extra_e(self):
        s = mod.fix_command("jobs-units-converge.yml", "tony-dell",
                            "jobs_units_apply")
        self.assertIn("-e jobs_units_apply=true", s)
        self.assertIn("-e jobs_units_prune=true", s)
        self.assertNotIn("jobs_units_prune",
                         mod.fix_command("other.yml", "h", "v"))


if __name__ == "__main__":
    unittest.main()
