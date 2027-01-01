"""Unit tests for scripts/trading/god-wave.py (OPS-3819).

Covers manifest --check validation, --eligible data_ready_after gating,
and a run-mode smoke test with a trivial eval command. Zero network.
"""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "trading" / "god-wave.py"

spec = importlib.util.spec_from_file_location("god_wave", SCRIPT)
gw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gw)


class GodWave(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _registry(self, strategies):
        p = self.root / "strategy-registry.json"
        p.write_text(json.dumps({"strategies": strategies}))
        return p

    def test_check_validates_manifest(self):
        script = self.root / "eval.py"
        script.write_text("print('ok')\n")
        manifest = self.root / "m.json"
        manifest.write_text(json.dumps({
            "schema_version": "god-wave-manifest/v1",
            "evals": [{"id": "e1", "cmd": ["python3", "eval.py"],
                       "artifacts": []}],
        }))
        # cmd_errors resolves scripts against repo — point repo at tmp
        e = {"id": "e1", "cmd": ["python3", "eval.py"]}
        self.assertEqual(gw.cmd_errors(e, self.root), [])
        e2 = {"id": "e2", "cmd": ["python3", "missing.py"]}
        self.assertTrue(any("not found" in x
                            for x in gw.cmd_errors(e2, self.root)))

    def test_check_rejects_unknown_strategy(self):
        reg = self._registry([{"id": "known-god"}])
        old = gw.REGISTRY
        gw.REGISTRY = reg
        try:
            e = {"id": "e", "strategy_id": "ghost-god",
                 "cmd": ["python3", "-c", "pass"]}
            self.assertTrue(any("not in registry" in x
                                for x in gw.cmd_errors(e, self.root)))
        finally:
            gw.REGISTRY = old

    def test_eligible_gating(self):
        reg = self._registry([
            {"id": "ready-god", "status": "candidate",
             "data_ready_after": "2020-01-01"},
            {"id": "gated-god", "status": "candidate",
             "data_ready_after": "2999-01-01"},
            {"id": "no-date-god", "status": "candidate"},
            {"id": "paper-god", "status": "incubate-paper"},
            {"id": "dead-god", "status": "dead"},
        ])
        old = gw.REGISTRY
        gw.REGISTRY = reg
        import io, contextlib
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                gw.mode_eligible(date(2026, 1, 1))
        finally:
            gw.REGISTRY = old
        doc = json.loads(buf.getvalue())
        self.assertEqual([r["id"] for r in doc["ready"]], ["ready-god"])
        self.assertEqual([r["id"] for r in doc["gated"]], ["gated-god"])
        self.assertEqual([r["id"] for r in doc["no_date"]],
                         ["no-date-god"])

    def test_run_mode_smoke(self):
        manifest = self.root / "m.json"
        manifest.write_text(json.dumps({
            "schema_version": "god-wave-manifest/v1",
            "evals": [{
                "id": "smoke", "strategy_id": None,
                "cmd": ["python3", "-c",
                        "import json,sys;open(sys.argv[1],'w').write("
                        "'{\"verdict\":\"incubate\"}')",
                        "{out}/score.json"],
                "artifacts": ["{out}/score.json"],
            }],
        }))
        report = self.root / "wave.json"
        old_reg = gw.REGISTRY
        gw.REGISTRY = self._registry([])
        try:
            rc = gw.mode_run(manifest, self.root, self.root, report)
        finally:
            gw.REGISTRY = old_reg
        self.assertEqual(rc, 0)
        doc = json.loads(report.read_text())
        self.assertEqual(doc["schema_version"], "god-wave/v1")
        self.assertEqual(doc["compat_format"], "wave2-tournament/v1")
        self.assertEqual(doc["candidates"][0]["status"], "scored")
        self.assertEqual(doc["verdicts"]["smoke"], "incubate")
        self.assertFalse(doc["registry_written"])


if __name__ == "__main__":
    unittest.main()
