"""Tests for the DevNest shadow-eval harness + rainy-day ladder
(scripts/devnest/shadow_eval.py). Uses synthetic probe dicts — no network.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/devnest/shadow_eval.py"

spec = importlib.util.spec_from_file_location("shadow_eval", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["shadow_eval"] = mod
spec.loader.exec_module(mod)


def mkprobe(**net):
    """Synthetic probe with all tools present; net flags overridable."""
    base = {"litellm": True, "litellm_authed": True, "ollama_idc02": True,
            "ollama_idc03": True, "ollama_local": True, "tailnet": True,
            "wan": True, "devin_cloud": True}
    base.update(net)
    return {"host": "test", "at": "x", "simulated": None,
            "tools": {"opencode": True, "devin": True, "ollama": True,
                      "git": True, "python3": True},
            "net": base,
            "secrets": {"litellm_keys_env": True,
                        "litellm_chaba_env": False},
            "models": {}}


OFFLINE = mkprobe(litellm=False, litellm_authed=False, ollama_idc02=False,
                  ollama_idc03=False, tailnet=False, wan=False,
                  devin_cloud=False)
AIRGAP = mkprobe(**{k: False for k in mkprobe()["net"]})


class FallbackSelection(unittest.TestCase):
    """The rainy-day ladder must pick the cheapest sufficient rung and
    never select a rung whose requirements are unmet."""

    def test_full_connectivity_llm_task_uses_l1_local(self):
        r = mod.route("summarize this text", mkprobe(), needs_llm=True,
                      prompt_chars=100)
        self.assertEqual(r["rung"], "L1")

    def test_l1_skipped_for_large_prompt(self):
        r = mod.route("refactor everything", mkprobe(), needs_llm=True,
                      prompt_chars=mod.L1_MAX_PROMPT_CHARS + 1)
        self.assertEqual(r["rung"], "L2")

    def test_no_local_ollama_falls_to_l2(self):
        r = mod.route("summarize", mkprobe(ollama_local=False),
                      needs_llm=True, prompt_chars=50)
        self.assertEqual(r["rung"], "L2")

    def test_tailnet_down_falls_to_l3_wan(self):
        r = mod.route("summarize", mkprobe(
            ollama_local=False, litellm=False, litellm_authed=False),
            needs_llm=True, prompt_chars=50)
        self.assertEqual(r["rung"], "L3")

    def test_wan_only_no_opencode_tool_goes_devin_or_manual(self):
        p = mkprobe(ollama_local=False, litellm=False,
                    litellm_authed=False, ollama_idc02=False,
                    ollama_idc03=False)
        p["tools"]["opencode"] = False
        r = mod.route("summarize", p, needs_llm=True, prompt_chars=50)
        self.assertEqual(r["rung"], "L4")

    def test_offline_with_loopback_ollama_uses_l1(self):
        # offline = no tailnet/WAN, but loopback ollama is still legal
        r = mod.route("summarize this", OFFLINE, needs_llm=True,
                      prompt_chars=50)
        self.assertEqual(r["rung"], "L1")

    def test_offline_no_ollama_goes_manual(self):
        p = dict(OFFLINE)
        p["net"] = dict(OFFLINE["net"], ollama_local=False)
        r = mod.route("summarize this", p, needs_llm=True,
                      prompt_chars=50)
        self.assertEqual(r["rung"], "MANUAL")

    def test_airgap_llm_task_goes_manual(self):
        r = mod.route("summarize this", AIRGAP, needs_llm=True,
                      prompt_chars=50)
        self.assertEqual(r["rung"], "MANUAL")

    def test_failed_rung_escalates(self):
        r = mod.route("summarize", mkprobe(), needs_llm=True,
                      prompt_chars=50, failed=["L1"])
        self.assertEqual(r["rung"], "L2")

    def test_manual_keyword_routes_manual(self):
        r = mod.route("buy a replacement nvme for omen", mkprobe())
        self.assertEqual(r["rung"], "MANUAL")

    def test_offline_fixture_routes_l0(self):
        for fid in mod.list_fixtures():
            r = mod.route_fixture(fid, OFFLINE)
            self.assertEqual(r["rung"], "L0",
                             f"{fid} must still be deterministic-offline")
            self.assertFalse(any(r2.get("net") for r2 in mod.RUNGS
                                 if r2["id"] == "L0"))

    def test_fixture_with_failed_l0_climbs_ladder(self):
        r = mod.route_fixture("host-health", mkprobe(), failed=["L0"])
        self.assertIn(r["rung"], ("L1", "L2", "L3", "L4"))


class CapabilityMatrix(unittest.TestCase):
    def statuses(self, p, **kw):
        return {e["rung"]: e["status"]
                for e in mod.evaluate_rungs(p, **kw)}

    def test_all_up(self):
        s = self.statuses(mkprobe())
        self.assertEqual(s["L0"], "PASS")
        self.assertIn(s["L1"], ("PASS", "DEGRADED"))
        self.assertIn(s["L4"], ("PASS", "DEGRADED"))
        self.assertEqual(s["MANUAL"], "PASS")

    def test_airgap_blocks_all_llm_rungs(self):
        s = self.statuses(AIRGAP, needs_llm=True)
        for rung in ("L0", "L1", "L2", "L3", "L4"):
            self.assertEqual(s[rung], "BLOCKED", f"{rung} must be BLOCKED "
                             "in an air gap for llm-needing work")
        self.assertEqual(s["MANUAL"], "PASS")

    def test_needs_llm_blocks_l0(self):
        s = self.statuses(mkprobe(), needs_llm=True)
        self.assertEqual(s["L0"], "BLOCKED")

    def test_missing_opencode_blocks_l1_l2_l3(self):
        p = mkprobe()
        p["tools"]["opencode"] = False
        s = self.statuses(p, needs_llm=True)
        for rung in ("L1", "L2", "L3"):
            self.assertEqual(s[rung], "BLOCKED")
        self.assertEqual(s["L4"], "PASS")


class BenchKeySelection(unittest.TestCase):
    """bench_key() must return the first candidate that authenticates
    against /v1/models — a dead LITELLM_KEY_BENCH must not shadow a
    working CHABA (litellm-key-bench-dead-shadows-chaba)."""

    ENV_VARS = ("LITELLM_KEY_BENCH", "LITELLM_KEY_CHABA",
                "LITELLM_KEY", "SHADOW_OFFLINE")

    def setUp(self):
        self._saved = {k: os.environ.get(k) for k in self.ENV_VARS}
        for k in self.ENV_VARS:
            os.environ.pop(k, None)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = Path(self._tmp.name)
        (self.home / ".config" / "secrets").mkdir(parents=True)
        for p in (patch.object(Path, "home", return_value=self.home),
                  patch.object(mod, "_http_ok", return_value=False)):
            p.start()
            self.addCleanup(p.stop)
        self.mock_http = mod._http_ok

    def tearDown(self):
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _secrets(self, name, text):
        (self.home / ".config" / "secrets" / name).write_text(text)

    @staticmethod
    def _only_live(live_key):
        return lambda url, timeout=4, key="", want_2xx=False: (
            want_2xx and key == live_key)

    def test_dead_bench_does_not_shadow_chaba(self):
        os.environ["LITELLM_KEY_BENCH"] = "sk-bench-dead"
        os.environ["LITELLM_KEY_CHABA"] = "sk-chaba-live"
        self.mock_http.side_effect = self._only_live("sk-chaba-live")
        self.assertEqual(mod.bench_key(), "sk-chaba-live")
        # BENCH probed first, CHABA second — first 2xx wins
        self.assertEqual(
            [c.kwargs["key"] for c in self.mock_http.call_args_list],
            ["sk-bench-dead", "sk-chaba-live"])

    def test_file_dead_bench_yields_to_file_chaba(self):
        self._secrets("litellm-keys.env",
                      "LITELLM_KEY_BENCH=sk-file-bench\n"
                      "LITELLM_KEY_CHABA=sk-file-chaba\n")
        self.mock_http.side_effect = self._only_live("sk-file-chaba")
        self.assertEqual(mod.bench_key(), "sk-file-chaba")

    def test_chaba_env_file_is_a_candidate(self):
        # hosts without litellm-keys.env (e.g. tony-omen) still resolve
        # the chaba virtual key from litellm-chaba.env
        self._secrets("litellm-chaba.env",
                      "LITELLM_URL=http://x\nLITELLM_KEY=sk-file-chaba\n")
        self.mock_http.side_effect = self._only_live("sk-file-chaba")
        self.assertEqual(mod.bench_key(), "sk-file-chaba")
        self.assertEqual(mod.bench_key_candidates()[0][0],
                         "file:litellm-chaba.env:LITELLM_KEY")

    def test_first_present_fallback_when_none_verify(self):
        os.environ["LITELLM_KEY_BENCH"] = "sk-bench"
        os.environ["LITELLM_KEY_CHABA"] = "sk-chaba"
        self.assertEqual(mod.bench_key(), "sk-bench")

    def test_no_candidates_returns_empty(self):
        self.assertEqual(mod.bench_key(), "")
        self.assertEqual(mod.bench_key_candidates(), [])

    def test_dedup_and_var_ordering(self):
        os.environ["LITELLM_KEY_BENCH"] = "sk-same"
        os.environ["LITELLM_KEY_CHABA"] = "sk-same"
        os.environ["LITELLM_KEY"] = "sk-generic"
        cands = mod.bench_key_candidates()
        self.assertEqual([lbl for lbl, _k in cands],
                         ["env:LITELLM_KEY_BENCH", "env:LITELLM_KEY"])

    def test_offline_never_probes(self):
        os.environ["SHADOW_OFFLINE"] = "1"
        os.environ["LITELLM_KEY_BENCH"] = "sk-bench"
        os.environ["LITELLM_KEY_CHABA"] = "sk-chaba"
        self.assertEqual(mod.bench_key(), "sk-bench")
        self.mock_http.assert_not_called()

    def test_verify_false_returns_first_present(self):
        os.environ["LITELLM_KEY_BENCH"] = "sk-bench"
        os.environ["LITELLM_KEY_CHABA"] = "sk-chaba"
        self.assertEqual(mod.bench_key(verify=False), "sk-bench")
        self.mock_http.assert_not_called()

    def test_model_probe_skips_key_without_chat_access(self):
        # S0 epoch-5: LITELLM_KEY_BENCH passed /v1/models auth but the
        # gateway 403'd it at chat time — per-model allowlist. With a
        # litellm/* model the winner must also pass the chat probe.
        os.environ["LITELLM_KEY_BENCH"] = "sk-bench"
        os.environ["LITELLM_KEY_CHABA"] = "sk-chaba"
        self.mock_http.side_effect = lambda url, timeout=4, key="", \
                want_2xx=False: want_2xx
        chat_p = patch.object(
            mod, "_chat_ok",
            side_effect=lambda key, model: key == "sk-chaba")
        chat = chat_p.start()
        self.addCleanup(chat_p.stop)
        self.assertEqual(
            mod.bench_key(model="litellm/gemini-3.5-flash-lite"),
            "sk-chaba")
        # the probe saw the gateway model name, not the litellm/ prefix
        self.assertEqual(
            [c.args[1] for c in chat.mock_calls],
            ["gemini-3.5-flash-lite", "gemini-3.5-flash-lite"])

    def test_no_model_means_no_chat_probe(self):
        os.environ["LITELLM_KEY_BENCH"] = "sk-bench"
        self.mock_http.side_effect = lambda url, timeout=4, key="", \
                want_2xx=False: want_2xx
        chat_p = patch.object(mod, "_chat_ok", return_value=False)
        chat = chat_p.start()
        self.addCleanup(chat_p.stop)
        self.assertEqual(mod.bench_key(), "sk-bench")
        chat.assert_not_called()


class ProviderErrorClassification(unittest.TestCase):
    """opencode `{"type":"error"}` events classify into provider_*
    kinds; model-behaviour errors stay stage evidence
    (ops-lane-gate-provider-auth-evidence)."""

    @staticmethod
    def _api(sc):
        return {"name": "APIError", "status_code": sc,
                "message": "x", "is_retryable": False}

    def test_status_code_mapping(self):
        self.assertEqual(
            mod.provider_error_kind([self._api(403)]), "provider_auth")
        self.assertEqual(
            mod.provider_error_kind([self._api(401)]), "provider_auth")
        self.assertEqual(
            mod.provider_error_kind([self._api(429)]), "provider_quota")
        self.assertEqual(
            mod.provider_error_kind([self._api(402)]), "provider_quota")
        self.assertEqual(
            mod.provider_error_kind([self._api(404)]),
            "provider_no_route")
        self.assertEqual(
            mod.provider_error_kind([self._api(500)]), "provider_error")

    def test_provider_auth_error_name(self):
        self.assertEqual(
            mod.provider_error_kind([{"name": "ProviderAuthError"}]),
            "provider_auth")

    def test_model_behaviour_errors_are_not_provider(self):
        for name in ("ContextOverflowError", "ContentFilterError",
                     "MessageOutputLengthError", "MessageAbortedError",
                     "StructuredOutputError", "UnknownError", ""):
            self.assertEqual(
                mod.provider_error_kind([{"name": name}]), "",
                name)
        self.assertEqual(mod.provider_error_kind([]), "")
        self.assertEqual(mod.provider_error_kind(None), "")

    def test_most_specific_kind_wins(self):
        # a 404 retry followed by the fatal 403 still reads auth
        self.assertEqual(
            mod.provider_error_kind(
                [self._api(404), self._api(403)]), "provider_auth")

    def test_parse_opencode_events_collects_errors(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "events.jsonl"
            p.write_text("\n".join([
                json.dumps({"type": "error", "error": {
                    "name": "APIError",
                    "data": {"message": "provider.auth denied",
                             "statusCode": 403,
                             "isRetryable": False}}}),
                json.dumps({"part": {"type": "step-finish",
                                     "tokens": {"total": 5, "input": 4,
                                                "output": 1}}}),
            ]))
            parsed = mod.parse_opencode_events(p)
        self.assertEqual(len(parsed["errors"]), 1)
        self.assertEqual(parsed["errors"][0]["status_code"], 403)
        self.assertEqual(
            mod.provider_error_kind(parsed["errors"]), "provider_auth")
        self.assertEqual(parsed["tokens"]["input"], 4)


class SecretGuard(unittest.TestCase):
    def test_load_arm_env_refuses_offline(self):
        import os
        os.environ["SHADOW_OFFLINE"] = "1"
        try:
            with self.assertRaises(RuntimeError):
                mod.load_arm_env("L2", "litellm/x")
        finally:
            del os.environ["SHADOW_OFFLINE"]

    def test_l0_never_needs_secrets(self):
        l0 = next(r for r in mod.RUNGS if r["id"] == "L0")
        self.assertFalse(l0["secrets"])
        self.assertFalse(l0["net"])


class FixtureIntegrity(unittest.TestCase):
    def test_five_fixtures_present(self):
        self.assertEqual(sorted(mod.list_fixtures()),
                         ["backup-freshness", "host-health", "mcp-safety",
                          "storage-dryrun", "worktree-safety"])

    def test_each_fixture_has_contract_files(self):
        for fid in mod.list_fixtures():
            d = mod.fixture_dir(fid)
            for f in ("task.yaml", "prompt.md", "l0.py", "verify.py"):
                self.assertTrue((d / f).is_file(), f"{fid}/{f} missing")
            meta = mod.fixture_meta(fid)
            self.assertEqual(str(meta.get("class")), "read_only")
            self.assertEqual(str(meta.get("needs_llm")).lower(), "false")


class DiskFreeGateTests(unittest.TestCase):
    """OPS-1747 — cmd_run must refuse before spawning arms when free
    disk can't hold the worktrees; a full disk otherwise surfaces as
    missing_artifact deaths that look like model failures."""

    def _args(self, **kw):
        base = dict(fixture="backup-freshness", arm="opencode",
                    model="litellm/test-model", allow_devin=False,
                    parallel=1, timeout=1, retries=0, run_id="r-test",
                    offline=False)
        base.update(kw)
        return SimpleNamespace(**base)

    def test_low_disk_refuses_before_arms(self):
        with patch.object(mod, "probe", return_value=mkprobe()), \
                patch.object(mod, "route_fixture",
                             return_value={"rung": "L2", "model": "m"}), \
                patch.object(mod.shutil, "disk_usage",
                             return_value=SimpleNamespace(
                                 free=1 * 1024 ** 3)), \
                patch.object(mod, "run_arm") as ra, \
                patch.object(mod, "prune_runs", return_value=[]):
            rc = mod.cmd_run(self._args())
        self.assertEqual(rc, 2)
        ra.assert_not_called()

    def test_per_job_floor_scales_with_arm_count(self):
        # 10 jobs x 1.5G need = 15G > MIN_FREE_GB 12G — 13G free must
        # still refuse even though it clears the flat floor
        args = self._args(fixture="all", arm="opencode,devin",
                          allow_devin=True)
        with patch.object(mod, "probe", return_value=mkprobe()), \
                patch.object(mod, "route_fixture",
                             return_value={"rung": "L2", "model": "m"}), \
                patch.object(mod, "list_fixtures",
                             return_value=["a", "b", "c", "d", "e"]), \
                patch.object(mod.shutil, "disk_usage",
                             return_value=SimpleNamespace(
                                 free=13 * 1024 ** 3)), \
                patch.object(mod, "run_arm") as ra, \
                patch.object(mod, "prune_runs", return_value=[]):
            rc = mod.cmd_run(args)
        self.assertEqual(rc, 2)
        ra.assert_not_called()

    def test_adequate_disk_proceeds(self):
        seen = []

        def fake_arm(*a, **kw):
            seen.append(a)
            return {"fixture": a[1], "arm": a[2], "verdict": "pass"}

        with patch.object(mod, "probe", return_value=mkprobe()), \
                patch.object(mod, "route_fixture",
                             return_value={"rung": "L2", "model": "m"}), \
                patch.object(mod.shutil, "disk_usage",
                             return_value=SimpleNamespace(
                                 free=100 * 1024 ** 3)), \
                patch.object(mod, "run_arm", side_effect=fake_arm), \
                patch.object(mod, "prune_runs", return_value=[]), \
                patch("sys.stdout"):
            rc = mod.cmd_run(self._args())
        self.assertEqual(rc, 0)
        self.assertEqual(len(seen), 1)


if __name__ == "__main__":
    unittest.main()
