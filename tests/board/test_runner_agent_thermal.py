"""Thermal gate on the general kk-mac dispatch-runner claim path.

The runner must reuse kk_mac_admission (no copied thresholds), fail closed
when the temperature is unmeasurable, and keep the try-first fallback: a
hot/unknown node makes the kk_mac lane ineligible, so the card falls
through to the next lane under the same claim instead of being starved.
No network, no systemd — every seam is stubbed.
"""
import importlib.util
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "board" / "runner-agent.py"


def _load():
    spec = importlib.util.spec_from_file_location("runner_agent_thermal",
                                                  SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _card(**kw):
    action = {"type": "dispatch", "executor": "kk_mac_local",
              "status": "queued", "task_class": "summary",
              "prompt": "summarize the host evidence"}
    action.update(kw.pop("action", {}))
    card = {"id": "c-thermal", "column": "backlog", "action": action}
    card.update(kw)
    return card


class _FakeAdm:
    """Mimics the admission module's two-call contract: snapshot() takes
    the probe, thermal_gate(snap=...) projects the SAME snapshot."""

    THERMAL_REASONS = frozenset(
        {"temp_high", "temp_cooldown", "temp_unknown",
         "thermal_config_invalid"})

    def __init__(self, res):
        self.snap = dict(res)
        self.res = dict(res)
        self.snapshot_calls = 0
        self.thermal_calls = 0

    def snapshot(self):
        self.snapshot_calls += 1
        return dict(self.snap)

    def thermal_gate(self, *, snap=None):
        self.thermal_calls += 1
        if snap is None:
            return dict(self.res)
        reasons = [r for r in (snap.get("reasons") or [])
                   if r in self.THERMAL_REASONS]
        return {"eligible": not reasons, "reasons": reasons,
                "cpu_temp_c": snap.get("cpu_temp_c"),
                "temp_cooling": bool(snap.get("temp_cooling"))}


class RunnerThermalTests(unittest.TestCase):
    def setUp(self):
        self.m = _load()
        self.saved = {k: getattr(self.m, k) for k in
                      ("KK_MAC_LANES", "HOST", "LABELS", "push_capable",
                       "shutil_which", "dr_module", "enforce_task_limits",
                       "kk_mac_probe", "_KK_PROBE")}
        self.m.HOST = "testhost"
        self.m.LABELS = set()
        self.m.push_capable = lambda repo: True
        self.m.shutil_which = lambda name: True
        self.m.dr_module = lambda: None
        self.m.enforce_task_limits = lambda *a, **k: None
        self.m._KK_PROBE = [0.0, None]

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(self.m, k, v)

    def _set_adm(self, res):
        fake = _FakeAdm(res)
        self.m.kk_mac_admission_module = lambda: fake
        return fake

    def test_thermal_gate_uses_admission_reasons(self):
        # kk_mac_admission.thermal_gate projects only thermal reasons;
        # passing the existing snapshot must NOT take a second probe.
        fake = self._set_adm({"eligible": False,
                              "reasons": ["temp_high", "load_high"],
                              "cpu_temp_c": 58.0, "temp_cooling": False})
        snap = fake.snapshot()
        out = self.m.kk_mac_thermal_gate(snap=snap)
        self.assertFalse(out["eligible"])
        self.assertEqual(out["reasons"], ["temp_high"])
        self.assertEqual(out["cpu_temp_c"], 58.0)
        self.assertEqual(out["thermal_source"], "kk_mac_admission")
        self.assertEqual(fake.snapshot_calls, 1)
        self.assertEqual(fake.thermal_calls, 1)

    def test_thermal_gate_fails_closed_when_module_missing(self):
        self.m.kk_mac_admission_module = lambda: None
        out = self.m.kk_mac_thermal_gate()
        self.assertFalse(out["eligible"])
        self.assertEqual(out["reasons"], ["thermal_probe_failed"])
        self.assertEqual(out["thermal_source"], "admission_missing")

    def test_probe_denies_lane_on_thermal_hold(self):
        fake = self._set_adm({"eligible": False,
                              "reasons": ["temp_cooldown"],
                              "cpu_temp_c": 52.0, "temp_cooling": True})
        kme = type("K", (), {"probe": lambda self: self._fail()})()
        self.m.kk_mac_module = lambda: kme
        out = self.m.kk_mac_probe()
        self.assertFalse(out["eligible"])
        self.assertEqual(out["reasons"], ["temp_cooldown"])
        self.assertIs(out["thermal"]["temp_cooling"], True)
        # ONE snapshot; the old kme.probe() second read never happens.
        self.assertEqual(fake.snapshot_calls, 1)
        self.assertEqual(fake.thermal_calls, 1)

    def test_probe_allows_lane_when_thermal_ok(self):
        fake = self._set_adm({"eligible": True, "reasons": [],
                              "cpu_temp_c": 41.0})
        kme = type("K", (), {"probe": lambda self: self._fail()})()
        self.m.kk_mac_module = lambda: kme
        self.assertTrue(self.m.kk_mac_probe()["eligible"])
        self.assertEqual(fake.snapshot_calls, 1)

    def test_claim_probe_with_real_admission_module(self):
        """Real kk_mac_admission, not a fake: one snapshot/search, thermal
        denial on the claim path, and the try-first fallback preserved."""
        p = REPO / "scripts" / "devnest" / "kk_mac_admission.py"
        spec = importlib.util.spec_from_file_location(
            "real_kk_mac_admission", p)
        adm = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(adm)
        self.m._KK_ADM, self.m._KK_ADM_TRIED = adm, True
        self.m._KK_PROBE = [0.0, None]
        self.m.KK_MAC_LANES = False
        with tempfile.TemporaryDirectory() as td:
            state = Path(td) / "state.json"
            with mock.patch.object(adm, "TEMP_STATE_PATH", str(state)):
                now = time.time()
                docs = [{"contentMd": json.dumps({
                    "host": "KKs-Mac-Studio", "ts": now - 30,
                    "ollama_ok": True, "disk_free_gb": 78,
                    "load_1m": 1.2, "cpu_temp_c": 60.0,
                    "gpu_temp_c": 60.0})}]
                with mock.patch.object(adm, "_search",
                                       return_value=docs) as search, \
                     mock.patch.object(adm, "snapshot",
                                       wraps=adm.snapshot) as snap_spy:
                    out = self.m.kk_mac_probe()
        self.assertEqual(search.call_count, 1)
        self.assertEqual(snap_spy.call_count, 1)
        self.assertFalse(out["eligible"])
        self.assertIn("temp_high", out["reasons"])
        self.assertEqual(out["thermal"]["reasons"], ["temp_high"])
        # claim path: hot lane -> falls through to a normal dispatch claim
        self.assertEqual(self.m.claimable(_card()), "dispatch")

    def test_hot_lane_falls_through_to_next_claim_lane(self):
        self.m.KK_MAC_LANES = False
        self.m.kk_mac_probe = lambda: {
            "eligible": False, "reasons": ["temp_high"]}
        # Ineligible lane: the card is NOT left waiting for the kk_mac
        # runner; it claims as a normal dispatch card (fallback semantics).
        self.assertEqual(self.m.claimable(_card()), "dispatch")
        # A live lane still defers the card to the capable runner.
        self.m.kk_mac_probe = lambda: {"eligible": True, "reasons": []}
        self.assertEqual(self.m.claimable(_card()), "")


if __name__ == "__main__":
    unittest.main()
