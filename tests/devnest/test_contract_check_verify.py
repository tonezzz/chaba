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

    def test_ops3914_hollow_host_snapshot_fails_spec_grounding(self):
        env = _env(
            card="oc-canary-litellm-spend-20270101",
            task=("Report: litellm spend by alias, last 24h — "
                  "per-alias counts, USD spend, top-5 models"),
        )
        hollow = _artifact(
            card="oc-canary-litellm-spend-20270101",
            host="mn01",
            summary="Host healthy, uptime 4 days, load 0.2, 0 failed units",
            findings=["uptime 4 days", "load average 0.20", "0 failed units"],
            evidence=[{"source": "systemctl", "detail": "0 failed units"}],
            recommendation="No action required",
        )
        res = self._run(env, hollow)
        self.assertEqual(res["verdict"], "fail", res["checks"])
        self.assertFalse(res["checks"]["spec topic grounded"])
        self.assertIn("spec_terms_missed", res["checks"])

    def test_ops3914_prose_without_numbers_fails_quant_check(self):
        env = _env(
            card="oc-canary-litellm-spend-20270101",
            task=("Report: litellm spend by alias, last 24h — "
                  "per-alias counts, USD spend, top-5 models"),
        )
        numberless = _artifact(
            card="oc-canary-litellm-spend-20270101",
            summary="LiteLLM spend by alias across active models looks moderate",
            findings=["alias spend tracked in gateway usd ledger"],
            evidence=[{"source": "litellm", "detail": "alias spend checked"}],
            recommendation="Review models weekly",
        )
        res = self._run(env, numberless)
        self.assertEqual(res["verdict"], "fail", res["checks"])
        self.assertTrue(res["checks"]["spec topic grounded"])
        self.assertFalse(res["checks"]["quantitative evidence present"])

    def test_ops3914_grounded_spend_report_passes(self):
        env = _env(
            card="oc-canary-litellm-spend-20270101",
            task=("Report: litellm spend by alias, last 24h — "
                  "per-alias counts, USD spend, top-5 models"),
        )
        good = _artifact(
            card="oc-canary-litellm-spend-20270101",
            summary="LiteLLM 24h spend totaled $0.88 USD across 142 calls by alias",
            findings=["top alias devnest: 142 calls, $0.88 USD"],
            evidence=[{"source": "SpendLogs", "detail": "142 calls, $0.88 USD"}],
            recommendation="Keep routing to free flash-lite alias",
        )
        res = self._run(env, good)
        self.assertEqual(res["verdict"], "pass", res["checks"])
        self.assertTrue(res["checks"]["spec topic grounded"])
        self.assertTrue(res["checks"]["quantitative evidence present"])

    def test_weaviate_hollow_snapshot_fails_and_grounded_passes(self):
        env = _env(
            card="weaviate-ada-cms-pages-coverage-dual-sto-5c5a49",
            task="Audit weaviate ada-cms-pages coverage against mddb dual-store",
        )
        hollow = _artifact(
            card="weaviate-ada-cms-pages-coverage-dual-sto-5c5a49",
            summary="Host healthy, load 0.1, disk 30%",
            findings=["all services active"],
            evidence=[{"source": "uptime", "detail": "load 0.1"}],
        )
        res_fail = self._run(env, hollow)
        self.assertEqual(res_fail["verdict"], "fail", res_fail["checks"])
        self.assertFalse(res_fail["checks"]["spec topic grounded"])

        good = _artifact(
            card="weaviate-ada-cms-pages-coverage-dual-sto-5c5a49",
            summary="Checked weaviate ada-cms-pages vs mddb dual-store coverage",
            findings=["weaviate has 128 ada-cms-pages; mddb has 130"],
            evidence=[{"source": "weaviate", "detail": "count=128 vs mddb=130"}],
        )
        res_pass = self._run(env, good)
        self.assertEqual(res_pass["verdict"], "pass", res_pass["checks"])

    def test_placeholder_markers_and_vacuous_evidence_rejected(self):
        res_todo = self._run(_env(), _artifact(summary="TODO fill this in"))
        self.assertEqual(res_todo["verdict"], "fail", res_todo["checks"])
        self.assertFalse(res_todo["checks"]["no placeholder markers"])

        res_tbd = self._run(_env(), _artifact(findings=["TBD later"]))
        self.assertEqual(res_tbd["verdict"], "fail", res_tbd["checks"])
        self.assertFalse(res_tbd["checks"]["no placeholder markers"])

        res_vac = self._run(
            _env(),
            _artifact(evidence=[{"source": "none", "detail": "n/a"}]),
        )
        self.assertEqual(res_vac["verdict"], "fail", res_vac["checks"])
        self.assertFalse(res_vac["checks"]["substantive evidence"])

    def test_inline_contract_checks(self):
        env = _env(artifact={
            "path": "evals/opencode-lane/out/x.json",
            "schema": SCHEMA,
            "contract": {
                "format": "json",
                "verify_contains": ["SpendLogs"],
                "verify_regex": [r"\$\d+\.\d{2}"],
                "verify_min_terms": {"terms": ["alias", "usd", "missing_tok"], "at_least": 2},
            },
        })
        bad = _artifact(summary="checked logs without dollar figure")
        res_bad = self._run(env, bad)
        self.assertEqual(res_bad["verdict"], "fail", res_bad["checks"])
        self.assertFalse(res_bad["checks"]["verify_contains present"])
        self.assertFalse(res_bad["checks"]["verify_regex matched"])
        self.assertFalse(res_bad["checks"]["verify_min_terms coverage"])

        good = _artifact(
            summary="SpendLogs showed alias total $1.23 USD",
            evidence=[{"source": "SpendLogs", "detail": "$1.23 USD"}],
        )
        res_good = self._run(env, good)
        self.assertEqual(res_good["verdict"], "pass", res_good["checks"])

    def test_inline_contract_uncompilable_regex_fails_closed(self):
        env = _env(artifact={
            "path": "evals/opencode-lane/out/x.json",
            "schema": SCHEMA,
            "contract": {"format": "json", "verify_regex": ["[unclosed"]},
        })
        res = self._run(env, _artifact())
        self.assertEqual(res["verdict"], "fail", res["checks"])
        self.assertFalse(res["checks"]["verify_regex matched"])


if __name__ == "__main__":
    unittest.main()
