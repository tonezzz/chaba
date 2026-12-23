"""Tests for lane_gate's model-route doctor
(scripts/devnest/lane_gate.py) — card ops-lane-model-registration-sync.

A litellm/* lane model must resolve through three hand-maintained
registries: the gateway model_list (litellm config.yaml on idc02), the
virtual key's models allowlist, and providers.litellm.models in the
exec host's opencode.json. `doctor` sweeps evals/opencode-lane/jobs/*
and names the first broken leg; s0-run runs the same check before
spending a fixture arm.

Synthetic configs/keys only — no network, no host state.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/devnest/lane_gate.py"

# never let a test touch the host's real lane state dir
os.environ["OPENCODE_LANE_STATE"] = tempfile.mkdtemp(
    prefix="lane-gate-doctor-test-state-")

spec = importlib.util.spec_from_file_location("lane_gate", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["lane_gate"] = mod
spec.loader.exec_module(mod)

LITELLM_CFG = """\
model_list:
  - model_name: gemini-3.5-flash-lite
    litellm_params:
      model: gemini/gemini-3.5-flash-lite
  - model_name: or-claude-haiku-5.5
    litellm_params:
      model: openrouter/anthropic/claude-haiku-5.5
router_settings:
  fallbacks:
    - gemini-3.5-flash-lite: [or-claude-haiku-5.5]
    - eval-judge:
      - model: gemini-3.5-flash-lite
        disable_fallbacks: true
general_settings:
  master_key: os.environ/LITELLM_MASTER_KEY
"""


def mk_opencode(models=None, provider="litellm", v2=True):
    blk = {"settings" if v2 else "options": {"baseURL": "http://x:4000/v1"}}
    if models is not None:
        blk["models"] = models
    return {"providers" if v2 else "provider": {provider: blk}}


class RouteCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.cfg = root / "config.yaml"
        self.cfg.write_text(LITELLM_CFG)
        self.oc = root / "opencode.json"
        self.oc.write_text(json.dumps(mk_opencode(
            {"gemini-3.5-flash-lite": {}, "or-claude-haiku-5.5": {}})))

    def tearDown(self):
        self.tmp.cleanup()

    def resolve(self, ref, **kw):
        kw.setdefault("litellm_config", str(self.cfg))
        kw.setdefault("opencode_path", str(self.oc))
        return mod.resolve_model_route(ref, **kw)

    def keys(self, *pairs):
        return mock.patch.object(
            mod.shadow_eval, "bench_key_candidates",
            return_value=list(pairs))

    def test_all_legs_ok(self):
        with self.keys(("env:LITELLM_KEY_BENCH", "sk-bench")):
            with mock.patch.object(mod, "_key_allowlist_info",
                                   return_value={"status": "allow",
                                                 "detail": "ok"}):
                r = self.resolve("litellm/gemini-3.5-flash-lite")
        self.assertEqual(r["status"], "ok")
        self.assertIsNone(r["first_broken_leg"])
        self.assertEqual(r["legs"]["opencode_map"]["status"], "ok")
        self.assertEqual(r["legs"]["gateway_route"]["status"], "ok")
        self.assertEqual(r["legs"]["key_allowlist"]["status"], "ok")
        self.assertEqual(r["legs"]["key_allowlist"]["via"],
                         "env:LITELLM_KEY_BENCH")

    def test_gateway_route_missing(self):
        # in the opencode map but NOT in model_list — isolates leg 2
        self.oc.write_text(json.dumps(mk_opencode(
            {"not-deployed": {}})))
        with self.keys(("k", "sk-x")):
            with mock.patch.object(mod, "_key_allowlist_info",
                                   return_value={"status": "allow"}):
                r = self.resolve("litellm/not-deployed")
        self.assertEqual(r["status"], "broken")
        self.assertEqual(r["first_broken_leg"], "gateway_route")
        self.assertEqual(r["legs"]["gateway_route"]["kind"],
                         "model_name_absent")

    def test_opencode_map_missing_is_first_broken(self):
        # call-path order: a model absent from BOTH the opencode map and
        # model_list reports opencode_map — the run dies there first
        with self.keys(("k", "sk-x")):
            with mock.patch.object(mod, "_key_allowlist_info",
                                   return_value={"status": "allow"}):
                r = self.resolve("litellm/not-deployed")
        self.assertEqual(r["first_broken_leg"], "opencode_map")
        self.assertEqual(r["legs"]["opencode_map"]["kind"],
                         "provider.no-route")
        self.assertEqual(r["legs"]["gateway_route"]["status"],
                         "broken")

    def test_key_allowlist_deny(self):
        with self.keys(("env:LITELLM_KEY_BENCH", "sk-bench"),
                       ("env:LITELLM_KEY_CHABA", "sk-chaba")):
            def info(key, mid, timeout=15):
                if key == "sk-chaba":
                    return {"status": "allow", "detail": "ok"}
                return {"status": "deny", "detail": "not in list"}
            with mock.patch.object(mod, "_key_allowlist_info",
                                   side_effect=info):
                r = self.resolve("litellm/or-claude-haiku-5.5")
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["legs"]["key_allowlist"]["via"],
                         "env:LITELLM_KEY_CHABA")

    def test_key_allowlist_all_deny_is_broken(self):
        with self.keys(("env:LITELLM_KEY_BENCH", "sk-bench")):
            with mock.patch.object(
                    mod, "_key_allowlist_info",
                    return_value={"status": "deny",
                                  "detail": "not in list"}):
                r = self.resolve("litellm/gemini-3.5-flash-lite")
        self.assertEqual(r["status"], "broken")
        self.assertEqual(r["first_broken_leg"], "key_allowlist")
        self.assertEqual(r["legs"]["key_allowlist"]["kind"],
                         "key_model_access_denied")

    def test_key_allowlist_inconclusive_is_unverified(self):
        with self.keys(("k", "sk-x")):
            with mock.patch.object(
                    mod, "_key_allowlist_info",
                    return_value={"status": "unknown",
                                  "detail": "no models field"}):
                r = self.resolve("litellm/gemini-3.5-flash-lite")
        self.assertEqual(r["status"], "unverified")
        self.assertIsNone(r["first_broken_leg"])

    def test_no_key_material_unverified(self):
        with self.keys():
            r = self.resolve("litellm/gemini-3.5-flash-lite")
        self.assertEqual(r["status"], "unverified")
        self.assertEqual(r["legs"]["key_allowlist"]["kind"],
                         "no_key_material")

    def test_probe_mode_uses_chat_probe(self):
        calls = []

        def probe(key, mid, timeout=15):
            calls.append(key)
            if key == "sk-chaba":
                return {"ok": True, "http": 200}
            return {"ok": False, "http": 403,
                    "kind": "key_model_access_denied", "detail": "denied"}

        with self.keys(("env:LITELLM_KEY_BENCH", "sk-bench"),
                       ("env:LITELLM_KEY_CHABA", "sk-chaba")):
            with mock.patch.object(mod, "_litellm_chat_probe",
                                   side_effect=probe):
                r = self.resolve("litellm/gemini-3.5-flash-lite",
                                 probe=True)
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["legs"]["key_allowlist"]["via"],
                         "env:LITELLM_KEY_CHABA")
        self.assertEqual(calls, ["sk-bench", "sk-chaba"])

    def test_probe_mode_all_403_broken(self):
        def probe(key, mid, timeout=15):
            return {"ok": False, "http": 403,
                    "kind": "key_model_access_denied", "detail": "denied"}

        with self.keys(("env:LITELLM_KEY_BENCH", "sk-bench")):
            with mock.patch.object(mod, "_litellm_chat_probe",
                                   side_effect=probe):
                r = self.resolve("litellm/gemini-3.5-flash-lite",
                                 probe=True)
        self.assertEqual(r["status"], "broken")
        self.assertEqual(r["legs"]["key_allowlist"]["kind"],
                         "key_model_access_denied")

    def test_probe_mode_unreachable_is_unverified(self):
        def probe(key, mid, timeout=15):
            return {"ok": False, "http": None, "kind": "unreachable",
                    "detail": "timeout"}

        with self.keys(("k", "sk-x")):
            with mock.patch.object(mod, "_litellm_chat_probe",
                                   side_effect=probe):
                r = self.resolve("litellm/gemini-3.5-flash-lite",
                                 probe=True)
        self.assertEqual(r["legs"]["key_allowlist"]["status"],
                         "unverified")
        self.assertEqual(r["status"], "unverified")

    def test_non_litellm_skips(self):
        r = self.resolve("ollama/qwen2.5:7b-instruct")
        self.assertEqual(r["status"], "skip")
        self.assertEqual(r["legs"], {})

    def test_opencode_config_absent_unverified(self):
        with self.keys(("k", "sk-x")):
            with mock.patch.object(mod, "_key_allowlist_info",
                                   return_value={"status": "allow"}):
                r = mod.resolve_model_route(
                    "litellm/gemini-3.5-flash-lite",
                    litellm_config=str(self.cfg),
                    opencode_path=str(Path(self.tmp.name) / "none.json"))
        self.assertEqual(r["legs"]["opencode_map"]["status"],
                         "unverified")
        self.assertEqual(r["status"], "unverified")

    def test_legacy_provider_schema(self):
        self.oc.write_text(json.dumps(mk_opencode(
            {"gemini-3.5-flash-lite": {}}, v2=False)))
        with self.keys(("k", "sk-x")):
            with mock.patch.object(mod, "_key_allowlist_info",
                                   return_value={"status": "allow"}):
                r = self.resolve("litellm/gemini-3.5-flash-lite")
        self.assertEqual(r["legs"]["opencode_map"]["status"], "ok")
        self.assertIn("provider.litellm.models",
                      r["legs"]["opencode_map"]["detail"])

    def test_missing_provider_block_broken(self):
        self.oc.write_text(json.dumps({"providers": {"other": {}}}))
        with self.keys(("k", "sk-x")):
            with mock.patch.object(mod, "_key_allowlist_info",
                                   return_value={"status": "allow"}):
                r = self.resolve("litellm/gemini-3.5-flash-lite")
        self.assertEqual(r["legs"]["opencode_map"]["kind"],
                         "provider_block_absent")


class ModelNamesParse(unittest.TestCase):
    def test_scans_only_model_list_section(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "config.yaml"
            p.write_text(LITELLM_CFG)
            names = mod._model_names_from_litellm_config(p)
        # router_settings `model:` fallback keys must NOT leak in
        self.assertEqual(names, {"gemini-3.5-flash-lite",
                                 "or-claude-haiku-5.5"})

    def test_missing_file_empty(self):
        self.assertEqual(
            mod._model_names_from_litellm_config(
                Path("/nonexistent/config.yaml")), set())


class DoctorReport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.cfg = root / "config.yaml"
        self.cfg.write_text(LITELLM_CFG)
        self.oc = root / "opencode.json"
        self.oc.write_text(json.dumps(mk_opencode(
            {"gemini-3.5-flash-lite": {}})))
        self.jobs = root / "jobs"
        self.jobs.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def mk_job(self, name, model):
        (self.jobs / name).write_text(
            f"id: {name[:-5]}\nmodel: {model}\nprovider: litellm\n")

    def report(self, **kw):
        kw.setdefault("litellm_config", str(self.cfg))
        kw.setdefault("opencode_path", str(self.oc))
        return mod.doctor_report(sorted(self.jobs.glob("*.yaml")), **kw)

    def test_dedupes_models_and_collects_jobs(self):
        self.mk_job("a.yaml", "litellm/gemini-3.5-flash-lite")
        self.mk_job("b.yaml", "litellm/gemini-3.5-flash-lite")
        self.mk_job("c.yaml", "litellm/or-claude-haiku-5.5")
        with mock.patch.object(mod, "_key_allowlist_info",
                               return_value={"status": "allow"}):
            rep = self.report()
        self.assertEqual(rep["jobs"], 3)
        self.assertEqual(rep["model_refs"], 2)
        lite = rep["routes"]["litellm/gemini-3.5-flash-lite"]
        self.assertEqual(sorted(lite["jobs"]), ["a", "b"])
        # or-claude-haiku-5.5 is deployed but missing from the opencode map
        haiku = rep["routes"]["litellm/or-claude-haiku-5.5"]
        self.assertEqual(haiku["status"], "broken")
        self.assertEqual(haiku["first_broken_leg"], "opencode_map")
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["counts"]["broken"], 1)

    def test_unparseable_envelope_is_an_error(self):
        (self.jobs / "bad.yaml").write_text("::: not yaml :::\n")
        rep = self.report()
        self.assertTrue(rep["errors"])
        self.assertFalse(rep["ok"])


class RepoConsistency(unittest.TestCase):
    """Every litellm/* model referenced by a committed lane envelope must
    be a deployed model_name in the repo litellm config — the committed
    mirror verify-litellm-gateway.yml keeps byte-identical to the live
    idc02 file. Catches envelope typos like litellm/claude-fable-5.1
    (deployed name is or-claude-fable-5.1) at commit time."""

    def test_job_models_subset_of_gateway_model_list(self):
        names = mod._model_names_from_litellm_config(
            mod.LITELLM_REPO_CONFIG)
        self.assertTrue(names, "repo litellm config parsed empty")
        missing = []
        for p in sorted(mod.JOBS.glob("*.yaml")) + \
                sorted(mod.JOBS.glob("*.yml")):
            try:
                env = mod.load_envelope(p)
            except Exception:
                continue
            ref = str(env.get("model") or "")
            if not ref.startswith("litellm/"):
                continue
            mid = ref.split("/", 1)[1]
            if mid not in names:
                missing.append(f"{p.name}:{ref}")
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
