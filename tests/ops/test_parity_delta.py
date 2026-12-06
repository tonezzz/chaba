"""parity-delta.py finding computation (card
nesttools-scorecard-delta-findings).

Pins the meaningful-change contract the weekly scorecard job relies on:
coverage drops >=5pp, parity pass->fail transitions, lane-dark
transitions, and the BEN-1923 policy_bypass/drift verdicts — plus the
signature dedupe that keeps an identical rerun silent.
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/nesttools/parity-delta.py"

spec = importlib.util.spec_from_file_location("parity_delta", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["parity_delta"] = mod
spec.loader.exec_module(mod)


def _doc(coverage=None, fixtures=None, lane_totals=None):
    return {
        "coverage": coverage or {},
        "parity": {"fixtures": fixtures or [],
                   "lane_totals": lane_totals or {}},
    }


def _lane(pct=90.0, matched=9, declared=10, status="ok",
          live="ok"):
    return {"declared": declared, "matched": matched,
            "coverage_pct": pct, "lane_status": status,
            "live_status": live}


def _fx(fid, lanes):
    return {"id": fid, "lanes": lanes}


class ComputeFindings(unittest.TestCase):

    def test_no_change_no_findings(self):
        doc = _doc({"ada-voice": _lane()},
                   [_fx("f1", {"ada-voice": {"status": "pass"}})])
        self.assertEqual(mod.compute_findings(doc, doc), [])

    def test_coverage_drop_threshold(self):
        prev = _doc({"ada-voice": _lane(pct=90.0)})
        cur = _doc({"ada-voice": _lane(pct=84.9)})   # -5.1pp -> finding
        self.assertEqual(len(mod.compute_findings(prev, cur)), 1)
        cur2 = _doc({"ada-voice": _lane(pct=85.1)})  # -4.9pp -> none
        self.assertEqual(mod.compute_findings(prev, cur2), [])

    def test_parity_pass_to_fail(self):
        prev = _doc(fixtures=[_fx("board-read",
                                 {"ada-voice": {"status": "pass"}})])
        cur = _doc(fixtures=[_fx("board-read",
                                {"ada-voice": {"status": "fail",
                                               "detail": "timeout"}})])
        f = mod.compute_findings(prev, cur)
        self.assertEqual(len(f), 1)
        self.assertEqual(f[0]["kind"], "parity_regress")
        self.assertEqual(f[0]["severity"], "warning")

    def test_parity_fail_to_fail_not_a_finding(self):
        prev = _doc(fixtures=[_fx("f", {"l": {"status": "fail"}})])
        cur = _doc(fixtures=[_fx("f", {"l": {"status": "fail"}})])
        self.assertEqual(mod.compute_findings(prev, cur), [])

    def test_policy_bypass_is_critical(self):
        prev = _doc(fixtures=[_fx("gate", {"ada-voice":
                                          {"status": "pass"}})])
        cur = _doc(fixtures=[_fx("gate", {"ada-voice":
                                         {"status": "policy_bypass",
                                          "detail": "ungated exec"}})])
        f = mod.compute_findings(prev, cur)
        self.assertEqual(len(f), 1)
        self.assertEqual(f[0]["kind"], "policy_bypass")
        self.assertEqual(f[0]["severity"], "critical")

    def test_policy_bypass_flag_variant(self):
        prev = _doc(fixtures=[_fx("gate", {"l": {"status": "fail"}})])
        cur = _doc(fixtures=[_fx("gate", {"l": {"status": "fail",
                                              "policy_bypass": True}})])
        f = mod.compute_findings(prev, cur)
        self.assertEqual([x["kind"] for x in f], ["policy_bypass"])

    def test_policy_drift_is_warning(self):
        prev = _doc(fixtures=[_fx("gate", {"l": {"status": "pass"}})])
        cur = _doc(fixtures=[_fx("gate", {"l": {"status": "drift",
                                              "detail": "danger-scoped"}})])
        f = mod.compute_findings(prev, cur)
        self.assertEqual(f[0]["kind"], "policy_drift")
        self.assertEqual(f[0]["severity"], "warning")

    def test_lane_dark_transition(self):
        prev = _doc({"devin": _lane(status="ok")})
        cur = _doc({"devin": _lane(matched=0, pct=0.0,
                                   status="probe_failed",
                                   live="ssh timeout")})
        f = mod.compute_findings(prev, cur)
        kinds = [x["kind"] for x in f]
        self.assertIn("lane_dark", kinds)
        self.assertNotIn("all_lanes_dark", kinds)  # only one lane declared

    def test_persistent_dark_not_reflagged(self):
        prev = _doc({"devin": _lane(matched=0, pct=0.0,
                                    status="probe_failed")})
        cur = _doc({"devin": _lane(matched=0, pct=0.0,
                                   status="probe_failed")})
        self.assertEqual(mod.compute_findings(prev, cur), [])

    def test_all_lanes_dark_critical(self):
        cov_prev = {"a": _lane(), "b": _lane()}
        cov_cur = {"a": _lane(matched=0, pct=0.0, status="probe_failed"),
                   "b": _lane(matched=0, pct=0.0, status="probe_failed")}
        f = mod.compute_findings(_doc(cov_prev), _doc(cov_cur))
        kinds = [x["kind"] for x in f]
        self.assertIn("all_lanes_dark", kinds)
        self.assertNotIn("lane_dark", kinds)  # superseded
        self.assertEqual(
            next(x for x in f if x["kind"] == "all_lanes_dark")
            ["severity"], "critical")

    def test_subset_report_cannot_prove_all_dark(self):
        # --lanes subset: prev covered 3 lanes, cur only probed 1 and it
        # is dark — per-lane finding yes, all_lanes_dark critical no
        prev = _doc({"a": _lane(), "b": _lane(), "c": _lane()})
        cur = _doc({"a": _lane(matched=0, pct=0.0,
                               status="probe_failed")})
        f = mod.compute_findings(prev, cur)
        kinds = [x["kind"] for x in f]
        self.assertIn("lane_dark", kinds)
        self.assertNotIn("all_lanes_dark", kinds)

    def test_zero_declared_lane_never_dark(self):
        # antigravity-style lane: probe ok, nothing declared -> not dark
        prev = _doc({"agy": _lane(declared=0, matched=0, pct=0.0)})
        cur = _doc({"agy": _lane(declared=0, matched=0, pct=0.0)})
        self.assertEqual(mod.compute_findings(prev, cur), [])


class Signature(unittest.TestCase):

    def _findings(self):
        return [
            {"kind": "coverage_drop", "severity": "warning",
             "lane": "ada-voice", "from": 90.1, "to": 82.0,
             "bucket": 82, "detail": "x"},
            {"kind": "parity_regress", "severity": "warning",
             "fixture": "f1", "lane": "ada-voice",
             "detail": "y"},
        ]

    def test_deterministic(self):
        self.assertEqual(mod.signature(self._findings()),
                         mod.signature(self._findings()))

    def test_detail_text_not_in_sig(self):
        f2 = self._findings()
        f2[0]["detail"] = "different wording"
        f2[1]["detail"] = "other"
        self.assertEqual(mod.signature(self._findings()),
                         mod.signature(f2))

    def test_bucket_distinguishes_deeper_drop(self):
        f2 = self._findings()
        f2[0]["to"], f2[0]["bucket"] = 75.0, 75
        self.assertNotEqual(mod.signature(self._findings()),
                            mod.signature(f2))

    def test_order_independent(self):
        f = self._findings()
        self.assertEqual(mod.signature(f), mod.signature(list(reversed(f))))


if __name__ == "__main__":
    unittest.main()
