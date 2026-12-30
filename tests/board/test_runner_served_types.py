"""OPS-3758 — runner-agent _claimable mirrors board-api do_claim's
runner_fleet served-types gate.

tony-macbook is declared '(script)' in ssot.kanban.yml runner_fleet
while dispatch is suspended (macbook-dispatch-push-guard). Before this
gate, _claimable reported the host eligible for dispatch cards, /ready
verdicts said ok=true, /queue showed ~61 phantom-eligible cards, and
every claim pass burned a rejected POST per card. The gate fails open
when dispatch_repos/fleet_capabilities can't be resolved — the API
door still enforces.
"""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "board" / "runner-agent.py"


def _load():
    spec = importlib.util.spec_from_file_location("runner_agent", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _canon(name):
    return str(name or "").strip().lower().replace("-", "_")


FLEET = {
    "tony-macbook": {"labels": {"macbook"}, "types": {"script"}},
    "tony-dell": {"labels": {"desktop"}, "types": {"dispatch", "script"}},
}


def _fake_dr():
    return SimpleNamespace(fleet_capabilities=lambda: dict(FLEET),
                           canon_host=_canon)


def _card(cid="c1", column="backlog", **action_kw):
    a = {"type": "dispatch", "status": "queued", "repo": "chaba"}
    a.update(action_kw)
    return {"id": cid, "title": "t", "spec": "s", "column": column,
            "comms": [], "action": a}


class ServedTypesGateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load()

    def setUp(self):
        m = self.mod
        self._saved = {k: getattr(m, k) for k in
                       ("HOST", "LABELS", "_SELF_STALE")}
        m.HOST = "tony-macbook"
        m.LABELS = {"macbook", "local-8c", "always-home"}
        m._SELF_STALE = ""           # bypass drift check
        self._saved_dr = m.dr_module
        m.dr_module = lambda: _fake_dr()

    def tearDown(self):
        m = self.mod
        for k, v in self._saved.items():
            setattr(m, k, v)
        m.dr_module = self._saved_dr
        m._SELF_STALE = None

    def test_dispatch_card_refused_on_script_only_host(self):
        typ, reason = self.mod._claimable(_card())
        self.assertEqual(typ, "")
        self.assertIn("serves ['script'], not dispatch", reason)

    def test_script_card_still_claimable_type(self):
        c = _card(type="script",
                  script={"cmd": "echo hi", "repo": "chaba"})
        typ, reason = self.mod._claimable(c)
        self.assertEqual((typ, reason), ("script", ""))

    def test_dispatch_host_unaffected(self):
        self.mod.HOST = "tony-dell"
        self.mod.LABELS = {"desktop", "cpu"}
        self.assertEqual(self.mod._served_types_reason("dispatch"), "")

    def test_undeclared_host_fails_open(self):
        self.mod.HOST = "new-host"
        self.assertEqual(self.mod._served_types_reason("dispatch"), "")

    def test_no_dr_module_fails_open(self):
        self.mod.dr_module = lambda: None
        self.assertEqual(self.mod._served_types_reason("dispatch"), "")


if __name__ == "__main__":
    unittest.main()
