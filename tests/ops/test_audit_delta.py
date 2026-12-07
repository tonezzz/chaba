"""audit-delta.py finding computation (card
nesttools-audit-findings-consumer).

Pins the meaningful-change contract the weekly nesttools-efficiency-audit
job relies on: host dark/recover transitions, backend route_ok flips and
fleet outages, agent config surface appeared/lost, utilization
staleness — plus the signature dedupe that keeps an identical rerun
silent and the baseline mode that proves the pipe on first contact.
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/nesttools/audit-delta.py"

spec = importlib.util.spec_from_file_location("audit_delta", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["audit_delta"] = mod
spec.loader.exec_module(mod)


def _snap(backends=None, agent_configs=None, utilization=None,
          unreachable=False, error=""):
    return {"unreachable": unreachable, "error": error,
            "backends": backends if backends is not None else {},
            "agent_configs": (agent_configs if agent_configs is not None
                              else {}),
            "utilization": (utilization if utilization is not None
                            else {})}


def _host(state="ok", snap=None):
    return {"state": state, "snap": snap if snap is not None else _snap()}


def _run(ts, hosts):
    return {"ts": ts, "hosts": hosts, "summary": {}}


def _backend(ok=True, reachable=True, route_ok=True, http=200):
    if not reachable:
        return {"reachable": False, "error": "timeout"}
    return {"reachable": True, "http": http, "route_ok": route_ok}


BACKENDS_OK = {"board_api": _backend(), "mddb": _backend(),
               "ha_tony": _backend()}


class HostTransitions(unittest.TestCase):

    def test_no_change_no_findings(self):
        hosts = {"idc03": _host("ok", _snap(backends=BACKENDS_OK))}
        self.assertEqual(
            mod.compute_findings(_run("t1", hosts), _run("t2", hosts)), [])

    def test_host_dark_warning_for_managed(self):
        prev = _run("t1", {"idc03": _host("ok")})
        cur = _run("t2", {"idc03": _host("unreachable",
                                         _snap(unreachable=True,
                                               error="timed out"))})
        f = mod.compute_findings(prev, cur)
        self.assertEqual(len(f), 1)
        self.assertEqual(f[0]["kind"], "host_dark")
        self.assertEqual(f[0]["severity"], "warning")
        self.assertEqual(f[0]["host"], "idc03")

    def test_expected_dark_host_is_info(self):
        for h in ("kk-mac", "tony-macbook", "mn01"):
            prev = _run("t1", {h: _host("ok")})
            cur = _run("t2", {h: _host("unreachable",
                                       _snap(unreachable=True))})
            f = mod.compute_findings(prev, cur)
            self.assertEqual(f[0]["severity"], "info", h)
            self.assertEqual(f[0]["kind"], "host_dark")

    def test_host_recovered(self):
        prev = _run("t1", {"idc03": _host("unreachable",
                                          _snap(unreachable=True))})
        cur = _run("t2", {"idc03": _host("ok")})
        f = mod.compute_findings(prev, cur)
        self.assertEqual([x["kind"] for x in f], ["host_recovered"])
        self.assertEqual(f[0]["severity"], "info")

    def test_dark_to_dark_not_a_finding(self):
        prev = _run("t1", {"idc03": _host("unreachable",
                                          _snap(unreachable=True))})
        cur = _run("t2", {"idc03": _host("error", _snap(error="rc=1"))})
        self.assertEqual(mod.compute_findings(prev, cur), [])

    def test_unprobed_never_a_finding(self):
        # --limit partial run: coverage gap is not a host fact
        prev = _run("t1", {"idc03": _host("ok"),
                           "mn01": _host("ok")})
        cur = _run("t2", {"idc03": _host("ok"),
                          "mn01": _host("unprobed")})
        self.assertEqual(mod.compute_findings(prev, cur), [])
        cur2 = _run("t2", {"idc03": _host("unprobed"),
                           "mn01": _host("ok")})
        self.assertEqual(mod.compute_findings(prev, cur2), [])

    def test_host_joined_and_missing(self):
        prev = _run("t1", {"idc03": _host("ok"), "old1": _host("ok")})
        cur = _run("t2", {"idc03": _host("ok"), "new1": _host("ok")})
        kinds = [f["kind"] for f in mod.compute_findings(prev, cur)]
        self.assertIn("host_missing", kinds)   # old1 dropped
        self.assertIn("host_joined", kinds)    # new1 appeared

    def test_hosts_dark_critical_supersedes(self):
        managed = ["idc02", "idc03", "con01", "tony-dell", "tony-omen"]
        prev = _run("t1", {h: _host("ok") for h in managed})
        cur_hosts = {}
        for i, h in enumerate(managed):
            cur_hosts[h] = (_host("unreachable",
                                  _snap(unreachable=True))
                            if i < 3 else _host("ok"))
        f = mod.compute_findings(prev, _run("t2", cur_hosts))
        kinds = [x["kind"] for x in f]
        self.assertIn("hosts_dark", kinds)
        self.assertNotIn("host_dark", kinds)  # superseded
        agg = next(x for x in f if x["kind"] == "hosts_dark")
        self.assertEqual(agg["severity"], "critical")

    def test_single_host_dark_stays_warning(self):
        managed = ["idc02", "idc03", "con01", "tony-dell", "tony-omen"]
        prev = _run("t1", {h: _host("ok") for h in managed})
        cur_hosts = {h: _host("ok") for h in managed}
        cur_hosts["idc03"] = _host("unreachable",
                                   _snap(unreachable=True))
        f = mod.compute_findings(prev, _run("t2", cur_hosts))
        kinds = [x["kind"] for x in f]
        self.assertIn("host_dark", kinds)
        self.assertNotIn("hosts_dark", kinds)


class BackendFindings(unittest.TestCase):

    def _hosts(self, backends):
        return {h: _host("ok", _snap(backends=backends))
                for h in ("idc02", "idc03", "con01")}

    def test_route_ok_flip(self):
        # single-host route_ok flip -> per-host warning, not fleet-down
        good = self._hosts(BACKENDS_OK)
        flipped = self._hosts(BACKENDS_OK)
        flipped["idc03"]["snap"]["backends"] = {
            **BACKENDS_OK,
            "board_api": _backend(route_ok=False, http=503)}
        f = mod.compute_findings(_run("t1", good), _run("t2", flipped))
        hits = [x for x in f if x["kind"] == "backend_lost"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["host"], "idc03")
        self.assertEqual(hits[0]["backend"], "board_api")
        self.assertEqual(hits[0]["severity"], "warning")
        self.assertNotIn("backend_fleet_down",
                         [x["kind"] for x in f])

    def test_backend_recovery(self):
        down = self._hosts({**BACKENDS_OK,
                            "mddb": _backend(reachable=False)})
        good = self._hosts(BACKENDS_OK)
        f = mod.compute_findings(_run("t1", down), _run("t2", good))
        kinds = [x["kind"] for x in f]
        self.assertIn("backend_back", kinds)
        self.assertNotIn("backend_fleet_down", kinds)

    def test_backend_fleet_down_critical(self):
        good = self._hosts(BACKENDS_OK)
        down_map = {**BACKENDS_OK,
                    "board_api": _backend(reachable=False)}
        bad = self._hosts(down_map)
        f = mod.compute_findings(_run("t1", good), _run("t2", bad))
        kinds = [x["kind"] for x in f]
        self.assertIn("backend_fleet_down", kinds)
        self.assertNotIn("backend_lost", kinds)  # superseded
        agg = next(x for x in f if x["kind"] == "backend_fleet_down")
        self.assertEqual(agg["severity"], "critical")
        self.assertEqual(agg["backend"], "board_api")

    def test_partial_outage_not_fleet(self):
        # 1 of 3 reporters down -> per-host warning, no critical
        prev = self._hosts(BACKENDS_OK)
        cur = self._hosts(BACKENDS_OK)
        cur["idc03"]["snap"]["backends"] = {
            **BACKENDS_OK, "mddb": _backend(reachable=False)}
        f = mod.compute_findings(_run("t1", prev), _run("t2", cur))
        kinds = [x["kind"] for x in f]
        self.assertIn("backend_lost", kinds)
        self.assertNotIn("backend_fleet_down", kinds)


class AgentSurfaceFindings(unittest.TestCase):

    def _hosts(self, agent_configs):
        return {"idc03": _host("ok", _snap(agent_configs=agent_configs))}

    def test_surface_lost_and_up(self):
        prev = self._hosts({"devin": {"present": True,
                                      "servers": ["mddb"]},
                            "windsurf": {"present": False}})
        cur = self._hosts({"devin": {"present": False},
                           "windsurf": {"present": True,
                                        "servers": ["github"]}})
        f = mod.compute_findings(_run("t1", prev), _run("t2", cur))
        kinds = {(x["kind"], x["surface"]) for x in f}
        self.assertIn(("agent_surface_lost", "devin"), kinds)
        self.assertIn(("agent_surface_up", "windsurf"), kinds)
        lost = next(x for x in f if x["kind"] == "agent_surface_lost")
        self.assertEqual(lost["severity"], "warning")

    def test_servers_changed_info(self):
        prev = self._hosts({"devin": {"present": True,
                                      "servers": ["a", "b"]}})
        cur = self._hosts({"devin": {"present": True,
                                     "servers": ["a", "c"]}})
        f = mod.compute_findings(_run("t1", prev), _run("t2", cur))
        self.assertEqual(len(f), 1)
        self.assertEqual(f[0]["kind"], "agent_servers_changed")
        self.assertEqual(f[0]["severity"], "info")
        self.assertIn("+c", f[0]["detail"])
        self.assertIn("-b", f[0]["detail"])

    def test_no_config_change_no_findings(self):
        ac = {"devin": {"present": True, "servers": ["a"]}}
        self.assertEqual(
            mod.compute_findings(_run("t1", self._hosts(ac)),
                                 _run("t2", self._hosts(ac))), [])


class UtilFindings(unittest.TestCase):

    def _hosts(self, utilization):
        return {"idc03": _host("ok", _snap(utilization=utilization))}

    def test_fresh_to_stale(self):
        prev = self._hosts({"ada_call_logs":
                            {"exists": True, "newest_age_hours": 10.0}})
        cur = self._hosts({"ada_call_logs":
                           {"exists": True, "newest_age_hours": 200.0}})
        f = mod.compute_findings(_run("t1", prev), _run("t2", cur))
        self.assertEqual(len(f), 1)
        self.assertEqual(f[0]["kind"], "util_stale")
        self.assertEqual(f[0]["severity"], "warning")
        self.assertEqual(f[0]["bucket"], 1)  # ~1 week stale

    def test_source_lost(self):
        prev = self._hosts({"devin_sessions_db":
                            {"exists": True, "age_hours": 5.0}})
        cur = self._hosts({"devin_sessions_db": {"exists": False}})
        f = mod.compute_findings(_run("t1", prev), _run("t2", cur))
        self.assertEqual([x["kind"] for x in f], ["util_lost"])

    def test_stale_to_fresh_back(self):
        prev = self._hosts({"ada_call_logs":
                            {"exists": True, "newest_age_hours": 300.0}})
        cur = self._hosts({"ada_call_logs":
                           {"exists": True, "newest_age_hours": 5.0}})
        f = mod.compute_findings(_run("t1", prev), _run("t2", cur))
        self.assertEqual([x["kind"] for x in f], ["util_back"])

    def test_persistent_stale_not_reflagged(self):
        u = {"ada_call_logs": {"exists": True,
                               "newest_age_hours": 300.0}}
        self.assertEqual(
            mod.compute_findings(_run("t1", self._hosts(u)),
                                 _run("t2", self._hosts(u))), [])

    def test_deeper_stale_bucket_changes_sig(self):
        u1 = {"ada_call_logs": {"exists": True,
                                "newest_age_hours": 200.0}}
        u2 = {"ada_call_logs": {"exists": True,
                                "newest_age_hours": 400.0}}
        f1 = mod.compute_findings(_run("t1", self._hosts(u1)),
                                  _run("t2", self._hosts(u1)))
        # same stale state both runs -> no finding; staleness growing
        # across runs is caught when fresh->stale first fires. bucket
        # distinguishes severity of the SAME transition kind.
        f2 = mod.compute_findings(
            _run("t1", self._hosts({"ada_call_logs":
                                    {"exists": True,
                                     "newest_age_hours": 10.0}})),
            _run("t2", self._hosts(u2)))
        self.assertEqual(f2[0]["bucket"], 2)
        self.assertNotEqual(mod.signature(f1), mod.signature(f2))


class BaselineFindings(unittest.TestCase):
    """prev=None -> current-state findings, no transition semantics."""

    def test_baseline_reports_current_state(self):
        hosts = {
            "idc03": _host("ok", _snap(backends=BACKENDS_OK,
                                       utilization={
                                           "ada_call_logs":
                                           {"exists": True,
                                            "newest_age_hours": 10.0}})),
            "kk-mac": _host("unreachable",
                            _snap(unreachable=True, error="timeout")),
            "mn01": _host("ok", _snap(utilization={
                "ada_call_logs": {"exists": True,
                                  "newest_age_hours": 1400.0}})),
        }
        f = mod.compute_findings(None, _run("t1", hosts))
        kinds = {(x["kind"], x.get("host")) for x in f}
        self.assertIn(("host_dark", "kk-mac"), kinds)
        self.assertIn(("util_stale", "mn01"), kinds)
        stale = next(x for x in f if x["kind"] == "util_stale")
        self.assertEqual(stale["source"], "ada_call_logs")
        # agent surfaces and util 'lost' need a previous run — absent
        self.assertFalse(any(x["kind"].startswith("agent_") for x in f))
        self.assertFalse(any(x["kind"] == "util_lost" for x in f))
        kk = next(x for x in f if x.get("host") == "kk-mac")
        self.assertEqual(kk["severity"], "info")  # expected-dark

    def test_baseline_fleet_down_critical(self):
        down = _backend(reachable=False)
        hosts = {h: _host("ok", _snap(backends={
                    "board_api": down, "mddb": _backend()}))
                 for h in ("idc02", "idc03", "con01")}
        f = mod.compute_findings(None, _run("t1", hosts))
        kinds = [x["kind"] for x in f]
        self.assertIn("backend_fleet_down", kinds)
        self.assertNotIn("backend_lost", kinds)

    def test_baseline_clean(self):
        hosts = {"idc03": _host("ok", _snap(backends=BACKENDS_OK))}
        self.assertEqual(
            mod.compute_findings(None, _run("t1", hosts)), [])


class Signature(unittest.TestCase):

    def _findings(self):
        return [
            {"kind": "host_dark", "severity": "warning",
             "host": "idc03", "from": "ok", "to": "unreachable",
             "detail": "x"},
            {"kind": "util_stale", "severity": "warning",
             "host": "mn01", "source": "ada_call_logs", "bucket": 1,
             "detail": "y"},
        ]

    def test_deterministic(self):
        self.assertEqual(mod.signature(self._findings()),
                         mod.signature(self._findings()))

    def test_detail_text_not_in_sig(self):
        f2 = self._findings()
        for f in f2:
            f["detail"] = "different wording"
        self.assertEqual(mod.signature(self._findings()),
                         mod.signature(f2))

    def test_order_independent(self):
        f = self._findings()
        self.assertEqual(mod.signature(f),
                         mod.signature(list(reversed(f))))

    def test_bucket_distinguishes(self):
        f2 = self._findings()
        f2[1]["bucket"] = 2
        self.assertNotEqual(mod.signature(self._findings()),
                            mod.signature(f2))


if __name__ == "__main__":
    unittest.main()
