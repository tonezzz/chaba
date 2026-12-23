"""card-schema-program-registry-validation (2026-12-19): the shared
write-door checks in scripts/board/card_schema.py — program registry
membership, column enum, and spec_verified freshness. The CI-side lint
lives in ssot-validate-all.mjs; both read docs/ssot/ssot.programs.yml.
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/board/card_schema.py"


def _load():
    spec = importlib.util.spec_from_file_location("card_schema", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["card_schema"] = mod
    spec.loader.exec_module(mod)
    return mod


class ProgramRegistryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load()

    def test_seed_programs_registered(self):
        progs = self.mod.registry_programs()
        for slug in ("chaba-ci", "edge-exhaust", "devnest", "nesttools",
                     "trading-strategy-evaluation", "vi-value-investor",
                     "set-trading-strategy", "logs-digest", "ai-workforce",
                     "OPS-2547", "vcast", "trading-skill-gym",
                     "trading-lifecycle", "trl", "chaba-phone"):
            self.assertIn(slug, progs, slug)

    def test_registered_program_no_warning(self):
        self.assertIsNone(self.mod.program_warning("chaba-ci"))
        self.assertIsNone(self.mod.program_warning(""))
        self.assertIsNone(self.mod.program_warning(None))

    def test_unknown_program_warns(self):
        w = self.mod.program_warning("not-a-real-program")
        self.assertIsNotNone(w)
        self.assertIn("ssot.programs.yml", w)

    def test_column_enum(self):
        cols = self.mod.column_enum()
        for c in ("backlog", "doing", "review", "done", "lab"):
            self.assertIn(c, cols)

    def test_bad_column_warns(self):
        ws = self.mod.card_warnings({"id": "x", "column": "queued",
                                     "title": "t"})
        self.assertTrue(any("column" in w for w in ws), ws)

    def test_good_card_clean(self):
        ws = self.mod.card_warnings(
            {"id": "x", "column": "backlog", "title": "t",
             "program": "chaba-ci"})
        self.assertEqual(ws, [])

    def test_spec_freshness_missing_stamp_warns(self):
        ws = self.mod.card_warnings(
            {"id": "x", "column": "backlog", "title": "t",
             "spec": "restart chaba-repo-sync.timer on tony-dell"})
        self.assertTrue(any("spec_verified" in w for w in ws), ws)

    def test_spec_freshness_fresh_stamp_quiet(self):
        ws = self.mod.card_warnings(
            {"id": "x", "column": "backlog", "title": "t",
             "spec": "check mn01 ada standby",
             "spec_verified": date.today().isoformat()})
        self.assertFalse(any("spec_verified" in w for w in ws), ws)

    def test_spec_freshness_stale_stamp_warns(self):
        stale = (date.today() - timedelta(
            days=self.mod.spec_freshness_days() + 1)).isoformat()
        ws = self.mod.card_warnings(
            {"id": "x", "column": "backlog", "title": "t",
             "brief": "idc03 mddb leader lagging",
             "spec_verified": stale})
        self.assertTrue(any("spec_verified" in w for w in ws), ws)

    def test_spec_freshness_done_column_exempt(self):
        # done cards are history, not live contracts — 389/510 warnings
        # on 2026-12-19 were done-column noise
        ws = self.mod.card_warnings(
            {"id": "x", "column": "done", "title": "t",
             "spec": "restart chaba-repo-sync.timer on tony-dell"})
        self.assertFalse(any("spec_verified" in w for w in ws), ws)

    def test_prose_spec_never_nags(self):
        ws = self.mod.card_warnings(
            {"id": "x", "column": "backlog", "title": "t",
             "spec": "write a poem about the backlog"})
        self.assertFalse(any("spec_verified" in w for w in ws), ws)


class AnsibleDispositionTest(unittest.TestCase):
    """OPS-3150 ansible-first gate: infra-citing specs must carry an
    `ansible:` disposition (playbook path or `na: <reason>`)."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load()

    def _card(self, **kw):
        c = {"id": "x", "column": "backlog", "title": "t",
             "spec": "restart chaba-repo-sync.timer on tony-dell"}
        c.update(kw)
        return c

    def test_infra_without_field_gaps(self):
        self.assertTrue(self.mod.ansible_disposition_gap(self._card()))

    def test_playbook_path_disposition(self):
        self.assertEqual(self.mod.ansible_disposition_gap(
            self._card(ansible="ansible/playbooks/restart.yml")), "")

    def test_na_with_reason_disposition(self):
        self.assertEqual(self.mod.ansible_disposition_gap(
            self._card(ansible="na: read-only diagnosis over SSH")), "")

    def test_bare_na_does_not_count(self):
        for v in ("na", "n/a", "none", "-", "na:", "NA"):
            self.assertTrue(self.mod.ansible_disposition_gap(
                self._card(ansible=v)), v)

    def test_free_text_is_not_a_disposition(self):
        # OPS-3150 weakpoint fix: 'yes'/'done' used to pass the gate —
        # only a path/file-ish value or prefix+reason counts
        for v in ("yes", "done", "idk", "handled"):
            self.assertTrue(self.mod.ansible_disposition_gap(
                self._card(ansible=v)), v)

    def test_exempt_prefixes_with_reason(self):
        for v in ("manual: tony does it by hand",
                  "waived: covered by deploy-runner-tools.yml",
                  "skip: read-only audit"):
            self.assertEqual(self.mod.ansible_disposition_gap(
                self._card(ansible=v)), "", v)

    def test_action_script_cmd_counts_as_infra_surface(self):
        # infra refs hiding in action.script.cmd can no longer bypass
        # the gate behind a prose-only spec
        c = self._card(spec="prose only", action={
            "status": "queued", "type": "script",
            "script": {"cmd": "ssh idc03 systemctl restart foo"}})
        self.assertTrue(self.mod.ansible_disposition_gap(c))
        c["action"]["script"]["cmd"] = "echo hi"
        self.assertEqual(self.mod.ansible_disposition_gap(c), "")

    def test_prose_spec_exempt(self):
        self.assertEqual(self.mod.ansible_disposition_gap(
            self._card(spec="write a poem about the backlog")), "")

    def test_done_column_exempt(self):
        self.assertEqual(self.mod.ansible_disposition_gap(
            self._card(column="done")), "")

    def test_warning_surfaces_in_card_warnings(self):
        ws = self.mod.card_warnings(self._card())
        self.assertTrue(any(w.startswith("ansible-first:") for w in ws),
                        ws)


if __name__ == "__main__":
    unittest.main()
