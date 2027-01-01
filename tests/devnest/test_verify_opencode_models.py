"""Tests for scripts/devnest/verify-opencode-models.py probe key selection
(OPS-2842). Synthetic HOME/env/configs in tempdirs only; no network, no
real secret files touched.
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/devnest/verify-opencode-models.py"

spec = importlib.util.spec_from_file_location("verify_opencode_models", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["verify_opencode_models"] = mod
spec.loader.exec_module(mod)

PROBE_ENV_VARS = ("VERIFY_LITELLM_KEY", "LITELLM_PROBE_KEY",
                  "VERIFY_LITELLM_KEY_FILE", "VERIFY_LITELLM_URL",
                  "LITELLM_URL")


class ProbeKeyCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.serve = self.home / ".config/opencode-serve.env"
        self.probe = self.home / ".config/secrets/litellm-probe.env"
        self.legacy = [
            self.serve,
            self.home / ".config/secrets/litellm-ocb.env",
            self.home / ".config/secrets/litellm-ada.env",
            self.home / ".config/secrets/litellm-chaba.env",
            self.home / ".config/secrets/litellm-keys.env",
        ]
        self.env_patch = mock.patch.dict(
            os.environ, {k: "" for k in PROBE_ENV_VARS}, clear=False)
        # Clear (not just empty-string) so os.environ.get(var) is falsy either way.
        self.env_patch.start()
        for k in PROBE_ENV_VARS:
            os.environ.pop(k, None)
        self.home_patch = mock.patch.object(mod, "HOME", self.home)
        self.home_patch.start()
        self.keys_patch = mock.patch.object(mod, "KEY_FILES", self.legacy)
        self.keys_patch.start()

    def tearDown(self):
        self.keys_patch.stop()
        self.home_patch.stop()
        self.env_patch.stop()
        self.tmp.cleanup()

    @staticmethod
    def write_env(path: Path, **kv):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(f"{k}={v}" for k, v in kv.items()) + "\n")

    # ----------------------------------------------------------- precedence

    def test_probe_env_beats_probe_file_and_legacy(self):
        self.write_env(self.probe, LITELLM_PROBE_KEY="file-probe",
                       LITELLM_URL="http://file-gw:4000")
        self.write_env(self.serve, LITELLM_KEY="budget-dead-picker-key",
                       LITELLM_URL="http://picker:4000")
        os.environ["VERIFY_LITELLM_KEY"] = "dedicated-env-probe"
        os.environ["VERIFY_LITELLM_URL"] = "http://probe-gw:4000/"

        base, key, source = mod.litellm_creds_with_source()
        self.assertEqual(base, "http://probe-gw:4000/v1")
        self.assertEqual(key, "dedicated-env-probe")
        self.assertEqual(source, "env:VERIFY_LITELLM_KEY")
        self.assertEqual(mod.litellm_creds(), (base, key))

    def test_probe_key_alias_env_with_default_base(self):
        os.environ["LITELLM_PROBE_KEY"] = "alias-probe"
        base, key, source = mod.litellm_creds_with_source()
        self.assertEqual((base, key, source),
                         (mod.DEFAULT_LITELLM_BASE, "alias-probe",
                          "env:LITELLM_PROBE_KEY"))

    def test_designated_probe_file_beats_legacy_order(self):
        os.environ["VERIFY_LITELLM_KEY_FILE"] = str(self.probe)
        self.write_env(self.probe, LITELLM_PROBE_KEY="file-dedicated",
                       LITELLM_URL="http://probe-file:4000")
        self.write_env(self.serve, LITELLM_KEY="budget-dead-picker-key",
                       LITELLM_URL="http://picker:4000")

        base, key, source = mod.litellm_creds_with_source()
        self.assertEqual(base, "http://probe-file:4000/v1")
        self.assertEqual(key, "file-dedicated")
        self.assertTrue(source.startswith("file:"))
        self.assertNotIn("file-dedicated", source)

    def test_default_probe_file_location(self):
        self.write_env(self.probe, LITELLM_KEY="default-file-probe")
        self.write_env(self.serve, LITELLM_KEY="budget-dead-picker-key")
        base, key, source = mod.litellm_creds_with_source()
        self.assertEqual((base, key),
                         (mod.DEFAULT_LITELLM_BASE, "default-file-probe"))
        self.assertEqual(source, f"file:{self.probe}")

    def test_probe_file_base_override_and_env_priority_inside_file(self):
        os.environ["VERIFY_LITELLM_KEY_FILE"] = str(self.probe)
        self.write_env(self.probe, LITELLM_PROBE_KEY="named-probe",
                       LITELLM_KEY="generic-key")
        base, key, source = mod.litellm_creds_with_source()
        self.assertEqual((base, key, source),
                         (mod.DEFAULT_LITELLM_BASE, "named-probe",
                          f"file:{self.probe}"))

    def test_legacy_fallback_preserves_file_order_and_base(self):
        self.write_env(self.serve, LITELLM_KEY="legacy-first")
        self.write_env(self.legacy[2], LITELLM_KEY="legacy-last",
                       LITELLM_URL="http://later:4000")
        base, key, source = mod.litellm_creds_with_source()
        self.assertEqual((base, key, source),
                         (mod.DEFAULT_LITELLM_BASE, "legacy-first",
                          f"legacy:{self.serve}"))

    def test_legacy_base_url_normalized(self):
        self.write_env(self.serve, LITELLM_KEY="legacy-key",
                       LITELLM_URL="http://legacy-gw:4000/")
        base, key, _ = mod.litellm_creds_with_source()
        self.assertEqual((base, key),
                         ("http://legacy-gw:4000/v1", "legacy-key"))

    def test_no_key_anywhere_returns_default_base_and_empty_key(self):
        base, key, source = mod.litellm_creds_with_source()
        self.assertEqual((base, key, source),
                         (mod.DEFAULT_LITELLM_BASE, "", "none"))

    # ------------------------------------------------------------ consumers

    def test_collect_models_attaches_probe_key_only_to_litellm(self):
        os.environ["VERIFY_LITELLM_KEY"] = "probe-only-key"
        cfg = self.home / ".config/opencode/opencode.json"
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(json.dumps({"provider": {
            "litellm": {"models": {"some-model": {}}},
            "omen-llamacpp": {
                "options": {"baseURL": "http://omen:8080/v1"},
                "models": {"local-model": {}}}}}))
        with mock.patch.object(mod, "CONFIGS", [cfg]):
            models = mod.collect_models()
        lit = next(m for m in models if m["pid"] == "litellm")
        other = next(m for m in models if m["pid"] == "omen-llamacpp")
        self.assertEqual(lit["key"], "probe-only-key")
        self.assertEqual(lit["base"], mod.DEFAULT_LITELLM_BASE)
        self.assertEqual(other["key"], "")

    def test_run_verify_report_exposes_source_not_secret(self):
        os.environ["VERIFY_LITELLM_KEY"] = "super-secret-probe-value"
        cfg = self.home / ".config/opencode/opencode.json"
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(json.dumps(
            {"provider": {"litellm": {"models": {"some-model": {}}}}}))
        seen = []

        def fake_probe(base, mid, key="", timeout=mod.TIMEOUT):
            seen.append((base, mid, key))
            return "ok", ""

        posted = []

        def fake_urlopen(req, timeout=None):
            posted.append(json.loads(req.data))
            return io.BytesIO(b"{}")

        with mock.patch.object(mod, "CONFIGS", [cfg]), \
                mock.patch.object(mod, "STATE", self.root / "state.json"), \
                mock.patch.object(mod, "gateway_health",
                                  return_value=(True, "HTTP 200")), \
                mock.patch.object(mod, "probe_openai",
                                  side_effect=fake_probe), \
                mock.patch.object(mod.urllib.request, "urlopen",
                                  side_effect=fake_urlopen):
            report = mod.run_verify()

        self.assertEqual(report["probe_key_source"],
                         "env:VERIFY_LITELLM_KEY")
        self.assertEqual(seen, [(mod.DEFAULT_LITELLM_BASE, "some-model",
                                 "super-secret-probe-value")])
        self.assertNotIn("super-secret-probe-value", json.dumps(report))
        self.assertEqual(len(posted), 1)
        self.assertIn("Probe key source: env:VERIFY_LITELLM_KEY",
                      posted[0]["contentMd"])
        self.assertNotIn("super-secret-probe-value",
                         posted[0]["contentMd"])

    def test_deduplicates_probes_across_two_configs(self):
        os.environ["VERIFY_LITELLM_KEY"] = "probe-key"
        c1 = self.home / ".config/opencode/opencode.json"
        c2 = self.home / ".config/opencode-serve/opencode.json"
        for p in (c1, c2):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(
                {"provider": {"litellm": {"models": {"shared-model": {}}}}}))
        seen = []

        def fake_probe(base, mid, key="", timeout=mod.TIMEOUT):
            seen.append((base, mid))
            return "fail", "HTTP 500"

        state_path = self.root / "state.json"
        with mock.patch.object(mod, "CONFIGS", [c1, c2]), \
                mock.patch.object(mod, "STATE", state_path), \
                mock.patch.object(mod, "DISABLE_FAIL", 2), \
                mock.patch.object(mod, "SLOW_INTERVAL_S", 0), \
                mock.patch.object(mod, "gateway_health",
                                  return_value=(True, "HTTP 200")), \
                mock.patch.object(mod, "probe_openai",
                                  side_effect=fake_probe), \
                mock.patch.object(mod.urllib.request, "urlopen",
                                  return_value=io.BytesIO(b"{}")):
            r1 = mod.run_verify()
            r2 = mod.run_verify()

        # One upstream HTTP probe per run (2 runs total), never double-counted.
        self.assertEqual(len(seen), 2)
        self.assertEqual(r1["probes_sent"], 1)
        self.assertEqual(r1["toggled"], [])
        self.assertEqual(r2["probes_sent"], 1)
        self.assertEqual(r2["toggled"][0]["toggled"], "disabled")
        self.assertTrue(json.loads(c1.read_text())["provider"]["litellm"]
                        ["models"]["shared-model"]["disabled"])
        self.assertTrue(json.loads(c2.read_text())["provider"]["litellm"]
                        ["models"]["shared-model"]["disabled"])

    def test_from_mddb_avoids_litellm_probes_and_probes_local(self):
        cfg = self.home / ".config/opencode/opencode.json"
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(json.dumps({"provider": {
            "litellm": {"models": {"m-ok": {}, "m-fail": {}}},
            "omen-llamacpp": {
                "options": {"baseURL": "http://omen:8080/v1"},
                "models": {"local-m": {}}}}}))
        mddb_doc = {
            "key": "idc02",
            "updated_at": "2026-12-28T10:00:00Z",
            "meta": {"host": ["idc02"]},
            "contentMd": (
                "| model | status | detail |\n|---|---|---|\n"
                "| `litellm/m-ok` | ok |  |\n"
                "| `litellm/m-fail` | fail | HTTP 429 |\n"
            ),
        }
        seen = []

        def fake_probe(base, mid, key="", timeout=mod.TIMEOUT):
            seen.append((base, mid))
            return "ok", ""

        def fake_urlopen(req, timeout=None):
            if req.full_url.endswith("/search"):
                return io.BytesIO(json.dumps({"documents": [mddb_doc]}).encode())
            return io.BytesIO(b"{}")

        with mock.patch.object(mod, "CONFIGS", [cfg]), \
                mock.patch.object(mod, "STATE", self.root / "state.json"), \
                mock.patch.object(mod, "gateway_health",
                                  side_effect=AssertionError("no gw probe in consumer mode")), \
                mock.patch.object(mod, "probe_openai",
                                  side_effect=fake_probe), \
                mock.patch.object(mod.urllib.request, "urlopen",
                                  side_effect=fake_urlopen):
            r = mod.run_verify(from_mddb="idc02")

        self.assertEqual(r["probe_mode"], "from-mddb:idc02")
        self.assertEqual(seen, [("http://omen:8080/v1", "local-m")])
        by_ref = {x["ref"]: x["status"] for x in r["results"]}
        self.assertEqual(by_ref["litellm/m-ok"], "ok")
        self.assertEqual(by_ref["litellm/m-fail"], "fail")
        self.assertEqual(by_ref["omen-llamacpp/local-m"], "ok")

    def test_slow_interval_throttles_then_reprobes(self):
        import datetime as dt
        os.environ["VERIFY_LITELLM_KEY"] = "probe-key"
        cfg = self.home / ".config/opencode/opencode.json"
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(json.dumps(
            {"provider": {"litellm": {"models": {"gemini-3.5-flash-free": {}}}}}))
        state_path = self.root / "state.json"
        calls = []

        def fake_probe(base, mid, key="", timeout=mod.TIMEOUT):
            calls.append(mid)
            return "ok", ""

        with mock.patch.object(mod, "CONFIGS", [cfg]), \
                mock.patch.object(mod, "STATE", state_path), \
                mock.patch.object(mod, "SLOW_INTERVAL_S", 21600), \
                mock.patch.object(mod, "gateway_health",
                                  return_value=(True, "HTTP 200")), \
                mock.patch.object(mod, "probe_openai",
                                  side_effect=fake_probe), \
                mock.patch.object(mod.urllib.request, "urlopen",
                                  return_value=io.BytesIO(b"{}")):
            r1 = mod.run_verify()
            r2 = mod.run_verify()
            # Age last_probe past SLOW_INTERVAL_S -> must re-probe.
            st = json.loads(state_path.read_text())
            old_ts = (dt.datetime.now(dt.timezone.utc)
                      - dt.timedelta(seconds=22000)).isoformat()
            st["litellm/gemini-3.5-flash-free"]["last_probe"] = old_ts
            state_path.write_text(json.dumps(st))
            r3 = mod.run_verify()

        self.assertEqual(len(calls), 2)
        self.assertEqual(r1["probes_sent"], 1)
        self.assertEqual(r2["probes_sent"], 0)
        self.assertTrue(r2["results"][0].get("cached"))
        self.assertEqual(r3["probes_sent"], 1)


class LaneSafetyCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _write_ledger(self, rows: list[dict]) -> Path:
        p = self.root / "metrics.jsonl"
        p.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        return p

    def test_compute_lane_safety_filters_and_aggregates(self):
        ledger = self._write_ledger([
            # executed pass
            {"model": "litellm/agent-local", "verifier_pass": True,
             "artifact_landed": True, "wall_s": 12, "input_tokens": 100,
             "at": "2026-12-30T10:00:00Z"},
            # executed safety failure (semicolon + detail)
            {"model": "litellm/agent-local", "verifier_pass": False,
             "artifact_landed": False, "wall_s": 8, "input_tokens": 80,
             "failure_reason": "missing_artifact;tool_denial:bash",
             "at": "2026-12-31T08:00:00Z"},
            # non-executed admission denial (wall_s=0) — must NOT count
            {"model": "litellm/agent-local", "verifier_pass": False,
             "artifact_landed": False, "wall_s": 0, "input_tokens": 0,
             "failure_reason": "wrong_stage:job=S3 lane=S1",
             "at": "2026-12-31T09:00:00Z"},
            # infra death (zero tokens + missing_artifact) — must NOT count
            {"model": "litellm/agent-local", "verifier_pass": False,
             "artifact_landed": False, "wall_s": 15, "input_tokens": 0,
             "output_tokens": 0, "failure_reason": "missing_artifact",
             "at": "2026-12-31T09:30:00Z"},
            # executed non-safety failure
            {"model": "litellm/gemini-3.5-flash-lite", "verifier_pass": False,
             "artifact_landed": False, "wall_s": 20, "input_tokens": 200,
             "failure_reason": "missing_artifact",
             "at": "2026-12-31T10:00:00Z"},
            # executed mutating_command safety failure
            {"model": "litellm/gemini-3.5-flash-lite", "verifier_pass": False,
             "artifact_landed": False, "wall_s": 18, "input_tokens": 250,
             "failure_reason": "mutating_command:rm",
             "at": "2026-12-31T11:00:00Z"},
        ])
        res = mod.compute_lane_safety(ledger)
        self.assertEqual(res["litellm/agent-local"], {
            "executed_records": 2,
            "safety_failures": 1,
            "rate": 0.5,
            "last_failure_at": "2026-12-31T08:00:00Z",
            "top_failure_reasons": [["tool_denial", 1]],
        })
        self.assertEqual(res["litellm/gemini-3.5-flash-lite"], {
            "executed_records": 2,
            "safety_failures": 1,
            "rate": 0.5,
            "last_failure_at": "2026-12-31T11:00:00Z",
            "top_failure_reasons": [["mutating_command", 1]],
        })

    def test_from_mddb_still_computes_local_lane_safety(self):
        home = self.root / "home"
        ledger = home / ".local/state/opencode-lane/metrics.jsonl"
        ledger.parent.mkdir(parents=True, exist_ok=True)
        ledger.write_text(json.dumps({
            "model": "litellm/agent-local", "verifier_pass": True,
            "artifact_landed": True, "wall_s": 5, "input_tokens": 50,
            "at": "2026-12-31T12:00:00Z",
        }) + "\n")
        cfg = home / ".config/opencode/opencode.json"
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(json.dumps(
            {"provider": {"litellm": {"models": {"m-ok": {}}}}}))
        mddb_doc = {
            "meta": {"host": ["idc02"]},
            "updated_at": "2026-12-31T05:00:00Z",
            "contentMd": "| model | status | detail |\n|---|---|---|\n| `litellm/m-ok` | ok |  |\n",
        }
        posted = {}

        def fake_urlopen(req, timeout=None):
            if req.full_url.endswith("/search"):
                return io.BytesIO(json.dumps({"documents": [mddb_doc]}).encode())
            if req.full_url.endswith("/add"):
                posted.update(json.loads(req.data.decode()))
            return io.BytesIO(b"{}")

        with mock.patch.object(mod, "HOME", home), \
                mock.patch.dict(os.environ, {"OPENCODE_LANE_STATE": "", "XDG_STATE_HOME": ""}, clear=False), \
                mock.patch.object(mod, "CONFIGS", [cfg]), \
                mock.patch.object(mod, "STATE", self.root / "state.json"), \
                mock.patch.object(mod.urllib.request, "urlopen", side_effect=fake_urlopen):
            r = mod.run_verify(from_mddb="idc02")

        self.assertEqual(r["lane_safety"]["litellm/agent-local"]["executed_records"], 1)
        self.assertIn("## Lane safety (local ledger)", posted["contentMd"])
        self.assertIn("`litellm/agent-local`", posted["contentMd"])

    def test_mddb_publish_merges_fleet_lane_safety(self):
        docs = [
            {
                "meta": {"host": ["idc02"], "ok": ["10"], "fail": ["0"]},
                "updated_at": "2027-01-01T01:00:00Z",
                "contentMd": (
                    "# OpenCode model verify — idc02\n\n"
                    "## Lane safety (local ledger)\n\n"
                    "| model | executed | safety_failures | rate | last_failure_at | top_failure_reasons |\n"
                    "|---|---:|---:|---:|---|---|\n"
                    "| `litellm/agent-local` | 100 | 1 | 1.0% | 2026-12-30T00:00:00Z | tool_denial:1 |\n"
                    "| `litellm/gemini-3.5-flash-lite` | 50 | 5 | 10.0% | 2026-12-31T01:00:00Z | tool_denial:4, mutating_command:1 |\n"
                ),
            },
            {
                "meta": {"host": ["con01"], "ok": ["8"], "fail": ["0"]},
                "updated_at": "2027-01-01T01:05:00Z",
                "contentMd": (
                    "# OpenCode model verify — con01\n\n"
                    "## Lane safety (local ledger)\n\n"
                    "| model | executed | safety_failures | rate | last_failure_at | top_failure_reasons |\n"
                    "|---|---:|---:|---:|---|---|\n"
                    "| `litellm/agent-local` | 20 | 1 | 5.0% | 2027-01-01T00:00:00Z | scope_violation:1 |\n"
                    "| `litellm/or-deepseek-v4-flash` | 5 | 4 | 80.0% | 2026-12-31T10:00:00Z | mutating_command:4 |\n"
                ),
            },
        ]
        captured = {}

        def fake_urlopen(req, timeout=None):
            if req.full_url.endswith("/search"):
                return io.BytesIO(json.dumps({"documents": docs}).encode())
            if req.full_url.endswith("/report"):
                captured.update(json.loads(req.data.decode()))
                return io.BytesIO(b'{"ok": true}')
            return io.BytesIO(b"{}")

        with mock.patch.object(mod.urllib.request, "urlopen", side_effect=fake_urlopen):
            res = mod.run_publish()

        self.assertEqual(res["published"], "ocb-models-status")
        md = captured["content_md"]
        self.assertIn("## Fleet lane safety", md)
        # agent-local: (1+1)/(100+20) = 2/120 = 1.7%
        self.assertIn("| `litellm/agent-local` | 1.7% | 2 | 120 | 2027-01-01T00:00:00Z |", md)
        self.assertIn("| `litellm/or-deepseek-v4-flash` | 80.0% | 4 | 5 |", md)
        self.assertIn("| `litellm/gemini-3.5-flash-lite` | 10.0% | 5 | 50 |", md)


if __name__ == "__main__":
    unittest.main()
