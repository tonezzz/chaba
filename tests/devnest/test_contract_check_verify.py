"""Unit tests for the shared contract_check held-out verifier
(KNB-3778): resolves the profile fixture contract's required_keys,
unions env.artifact.contract.required_fields (card-declared extras),
and checks presence/non-empty/card-id-match — the per-card contract
the fixture verify.py shape couldn't express.
"""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
VERIFY = REPO / "evals" / "opencode-lane" / "verifiers" / "contract_check.py"


def _load():
    spec = importlib.util.spec_from_file_location("contract_check",
                                                  VERIFY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SCHEMA = ("evals/opencode-lane/profiles/ops-bounded-report/fixture/"
          "task.yaml #contract.required_fields")


def _env(**kw):
    env = {"id": "job-1", "card": "card-abc",
           "artifact": {"path": "evals/opencode-lane/out/x.json",
                        "schema": SCHEMA}}
    env.update(kw)
    return env


def _artifact(**kw):
    a = {"card": "card-abc", "host": "idc02", "summary": "ok",
         "findings": ["f1"], "evidence": [{"source": "s",
                                          "detail": "d"}],
         "recommendation": "none", "confidence": "high"}
    a.update(kw)
    return a


class ContractCheckTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.v = _load()

    def _run(self, env, artifact):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        rd = Path(td.name)
        (rd / "manifest.json").write_text(
            json.dumps({"envelope": env}))
        (rd / "artifact.out").write_text(
            artifact if isinstance(artifact, str)
            else json.dumps(artifact))
        return self.v.verify(str(rd))

    def test_fixture_contract_passes(self):
        res = self._run(_env(), _artifact())
        self.assertEqual(res["verdict"], "pass", res["checks"])

    def test_card_extra_fields_enforced(self):
        env = _env(artifact={
            "path": "evals/opencode-lane/out/x.json", "schema": SCHEMA,
            "contract": {"format": "json",
                         "required_fields": ["root_cause"]}})
        res = self._run(env, _artifact())
        self.assertEqual(res["verdict"], "fail")
        self.assertIn("root_cause", res["checks"]["missing"])
        res = self._run(env, _artifact(root_cause="the bind addr"))
        self.assertEqual(res["verdict"], "pass", res["checks"])

    def test_wrong_card_id_fails(self):
        res = self._run(_env(), _artifact(card="other-card"))
        self.assertEqual(res["verdict"], "fail")
        self.assertFalse(
            res["checks"]["card field matches envelope"])

    def test_empty_required_field_fails(self):
        res = self._run(_env(), _artifact(summary="   "))
        self.assertEqual(res["verdict"], "fail")
        self.assertIn("summary", res["checks"]["empty"])

    def test_non_json_artifact_fails(self):
        res = self._run(_env(), "just some prose, no json")
        self.assertEqual(res["verdict"], "fail")
        self.assertFalse(res["checks"]["artifact is JSON object"])

    def test_missing_manifest_fails_closed(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        res = self.v.verify(td.name)
        self.assertEqual(res["verdict"], "fail")

    def test_unknown_schema_ref_fails_closed(self):
        env = _env(artifact={"path": "x", "schema": "nope.yaml #frag"})
        res = self._run(env, _artifact())
        self.assertEqual(res["verdict"], "fail")
        self.assertFalse(res["checks"]["contract resolved"])


if __name__ == "__main__":
    unittest.main()
