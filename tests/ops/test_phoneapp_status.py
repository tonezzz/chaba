"""Tests for phoneapp.py /status.json live-vitals synthesis
(card fleet-status-phone-vitals-lane-spec-gap).

~/status.json on the phone is a frozen snapshot (telemetry.py retired
2026-12-23, OPS-3149). status_doc() overlays live vitals — termux-api +
/proc + statvfs — so fleet-status.py's phone lane sees fresh
battery_pct / battery_temp_c / wifi_rssi / mem_avail_mb / storage_free /
net_type again. phoneapp.py starts its HTTP server at import (no
__main__ guard), so the vitals functions are lifted out of the AST and
exec'd with stubbed globals — the real code paths, no server.
"""

import ast
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "scripts" / "host" / "chaba-phone" / "phoneapp.py"

NEEDED_FUNCS = {"_termux_api", "_proc_meminfo_mb", "_statvfs_free_bytes",
                "_proc_uptime_s", "_is_num", "live_vitals", "status_doc"}
NEEDED_GLOBALS = {"_REFRESHABLE"}

FROZEN_DOC = {
    "battery_pct": 10, "batt_pct": 10, "battery_temp_c": 99.0,
    "batt_temp_c": 99.0, "wifi_rssi": -99, "rssi": -99,
    "mem_avail_mb": 1, "mem_free_mb": 1, "storage_free": 2,
    "disk_free": 2, "net_type": "stale-net", "net": "stale-net",
    "ts": 1000.0, "accel": [0.1, 0.2, 9.8], "gps": {"lat": 1},
}


def load_ns(home):
    """Exec the vitals functions/assigns from phoneapp.py into a fresh
    namespace bound to a fake HOME."""
    tree = ast.parse(SRC.read_text())
    ns = {"json": json, "os": __import__("os"), "time": time,
          "subprocess": subprocess, "shutil": shutil,
          "HOME": str(home), "TERMUX_BIN": "/nonexistent-termux-bin"}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in NEEDED_FUNCS:
            exec(compile(ast.Module(body=[node], type_ignores=[]),
                         str(SRC), "exec"), ns)
        elif isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id in NEEDED_GLOBALS
                for t in node.targets):
            exec(compile(ast.Module(body=[node], type_ignores=[]),
                         str(SRC), "exec"), ns)
    return ns


def api_map(mapping):
    def _fake(cmd, timeout=2):
        return mapping.get(cmd)
    return _fake


WIFI_ON = {"rssi": -51, "supplicant_state": "COMPLETED",
           "ssid": "TONY-WIFI", "ip": "192.168.2.78"}
BATT = {"percentage": 88, "temperature": 315, "status": "DISCHARGING"}
TEL_OFF = {"data_state": "DISCONNECTED", "sim_operator": "TRUE-H"}


class LiveVitals(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ns = load_ns(self.tmp.name)
        self.ns["_proc_meminfo_mb"] = lambda: 912
        self.ns["_statvfs_free_bytes"] = lambda p: 20 * 1024 ** 3
        self.ns["_proc_uptime_s"] = lambda: 11618.9

    def tearDown(self):
        self.tmp.cleanup()

    def test_all_spec_fields_live_wifi(self):
        self.ns["_termux_api"] = api_map({
            "termux-battery-status": BATT,
            "termux-wifi-connectioninfo": WIFI_ON,
            "termux-telephony-deviceinfo": TEL_OFF})
        v = self.ns["live_vitals"]()
        self.assertEqual(v["battery_pct"], 88)
        self.assertEqual(v["battery_temp_c"], 31.5)  # tenths -> degC
        self.assertEqual(v["battery_status"], "discharging")
        self.assertEqual(v["wifi_rssi"], -51)
        self.assertEqual(v["mem_avail_mb"], 912)
        self.assertEqual(v["storage_free"], 20 * 1024 ** 3)
        self.assertEqual(v["net_type"], "wifi")
        self.assertEqual(v["wifi_ssid"], "TONY-WIFI")
        self.assertEqual(v["uptime_s"], 11618)

    def test_mobile_fallback_when_wifi_associated_but_cell_up(self):
        wifi_off = dict(WIFI_ON, supplicant_state="DISCONNECTED")
        tel = {"data_state": "CONNECTED", "network_type": "LTE",
               "sim_operator": "TRUE-H"}
        self.ns["_termux_api"] = api_map({
            "termux-battery-status": BATT,
            "termux-wifi-connectioninfo": wifi_off,
            "termux-telephony-deviceinfo": tel})
        v = self.ns["live_vitals"]()
        self.assertEqual(v["net_type"], "lte")
        self.assertEqual(v["wifi_rssi"], -51)  # rssi still reported
        self.assertEqual(v["tel_operator"], "TRUE-H")

    def test_net_type_none_when_probes_ok_but_no_link(self):
        self.ns["_termux_api"] = api_map({
            "termux-battery-status": BATT,
            "termux-wifi-connectioninfo": dict(
                WIFI_ON, supplicant_state="DISCONNECTED"),
            "termux-telephony-deviceinfo": TEL_OFF})
        v = self.ns["live_vitals"]()
        self.assertEqual(v["net_type"], "none")

    def test_missing_termux_api_keeps_proc_fields(self):
        self.ns["_termux_api"] = api_map({})
        v = self.ns["live_vitals"]()
        self.assertNotIn("battery_pct", v)
        self.assertNotIn("net_type", v)
        self.assertEqual(v["mem_avail_mb"], 912)
        self.assertEqual(v["storage_free"], 20 * 1024 ** 3)


class StatusDoc(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.ns = load_ns(self.home)
        self.ns["_proc_meminfo_mb"] = lambda: 912
        self.ns["_statvfs_free_bytes"] = lambda p: 20 * 1024 ** 3
        self.ns["_proc_uptime_s"] = lambda: 11618.9
        (self.home / "status.json").write_text(json.dumps(FROZEN_DOC))

    def tearDown(self):
        self.tmp.cleanup()

    def _full_api(self):
        self.ns["_termux_api"] = api_map({
            "termux-battery-status": BATT,
            "termux-wifi-connectioninfo": WIFI_ON,
            "termux-telephony-deviceinfo": TEL_OFF})

    def test_live_overlay_replaces_stale_spec_fields(self):
        self._full_api()
        doc = self.ns["status_doc"]()
        self.assertEqual(doc["battery_pct"], 88)
        self.assertEqual(doc["battery_temp_c"], 31.5)
        self.assertEqual(doc["wifi_rssi"], -51)
        self.assertEqual(doc["mem_avail_mb"], 912)
        self.assertEqual(doc["net_type"], "wifi")
        self.assertGreater(doc["ts"], 1000.0)
        self.assertAlmostEqual(doc["ts"], time.time(), delta=30)
        self.assertEqual(doc["vitals_src"], "phoneapp-live")
        # stale aliases purged — fleet-status reads them too
        for alias in ("batt_pct", "batt_temp_c", "rssi", "mem_free_mb",
                      "disk_free", "net"):
            self.assertNotIn(alias, doc)
        # non-refreshable frozen extras survive untouched
        self.assertEqual(doc["accel"], [0.1, 0.2, 9.8])
        self.assertEqual(doc["gps"], {"lat": 1})

    def test_partial_live_purges_unrefreshable_spec_fields(self):
        """termux-api dead but /proc alive: spec fields that can't be
        refreshed must NOT survive as stale values under a fresh ts."""
        self.ns["_termux_api"] = api_map({})
        doc = self.ns["status_doc"]()
        self.assertEqual(doc["mem_avail_mb"], 912)
        self.assertEqual(doc["storage_free"], 20 * 1024 ** 3)
        for gone in ("battery_pct", "battery_temp_c", "wifi_rssi",
                     "net_type", "batt_pct", "rssi"):
            self.assertNotIn(gone, doc)
        self.assertGreater(doc["ts"], 1000.0)

    def test_empty_live_serves_frozen_file_untouched(self):
        self.ns["_termux_api"] = api_map({})
        self.ns["_proc_meminfo_mb"] = lambda: None
        self.ns["_statvfs_free_bytes"] = lambda p: None
        self.ns["_proc_uptime_s"] = lambda: None
        doc = self.ns["status_doc"]()
        self.assertEqual(doc, FROZEN_DOC)  # incl. original stale ts

    def test_missing_file_with_live_returns_live_doc(self):
        (self.home / "status.json").unlink()
        self._full_api()
        doc = self.ns["status_doc"]()
        self.assertEqual(doc["battery_pct"], 88)
        self.assertEqual(doc["net_type"], "wifi")
        self.assertGreater(doc["ts"], 1000.0)


if __name__ == "__main__":
    unittest.main()
