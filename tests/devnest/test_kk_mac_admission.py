import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import scripts.devnest.kk_mac_admission as admission_mod
from scripts.devnest.kk_mac_admission import (
    local_snapshot, snapshot, thermal_gate)


def doc(body):
    return {"contentMd": json.dumps(body)}


class TempStateIsolated(unittest.TestCase):
    """Keep thermal hysteresis state out of the real user's cache."""

    def setUp(self):
        fd, path = tempfile.mkstemp(prefix="kk-admission-state-")
        os.close(fd)
        os.unlink(path)
        state = patch(
            "scripts.devnest.kk_mac_admission.TEMP_STATE_PATH", path
        )
        state.start()
        self.addCleanup(state.stop)
        self.addCleanup(lambda: os.path.exists(path) and os.unlink(path))


class KkMacAdmissionTests(TempStateIsolated):
    def setUp(self):
        super().setUp()
        # snapshot()'s SSH temp fallback would otherwise probe the real
        # kk-mac (and its hot GPU) from unit tests. Keep it deterministic.
        probe = patch(
            "scripts.devnest.kk_mac_admission._run_text",
            side_effect=lambda cmd, **kw: (
                "40.0\n" if "smctemp -c" in str(cmd) else
                "42.0\n" if "smctemp -g" in str(cmd) else None
            ),
        )
        probe.start()
        self.addCleanup(probe.stop)

    def test_fresh_healthy_heartbeat_is_eligible(self):
        now = time.time()
        with patch(
            "scripts.devnest.kk_mac_admission._search",
            return_value=[doc({
                "host": "KKs-Mac-Studio",
                "ts": now - 30,
                "ollama_ok": True,
                "disk_free_gb": 78,
                "load_1m": 1.2,
            })],
        ):
            result = snapshot(now=now)
        self.assertTrue(result["eligible"])
        self.assertEqual(result["reasons"], [])

    def test_stale_heartbeat_fails_closed(self):
        now = time.time()
        with patch(
            "scripts.devnest.kk_mac_admission._search",
            return_value=[doc({
                "host": "KKs-Mac-Studio",
                "ts": now - 901,
                "ollama_ok": True,
                "disk_free_gb": 78,
                "load_1m": 1.2,
            })],
        ):
            result = snapshot(now=now)
        self.assertFalse(result["eligible"])
        self.assertIn("heartbeat_stale", result["reasons"])

    def test_unhealthy_or_low_disk_fails_closed(self):
        now = time.time()
        with patch(
            "scripts.devnest.kk_mac_admission._search",
            return_value=[doc({
                "host": "KKs-Mac-Studio",
                "ts": now - 30,
                "ollama_ok": False,
                "disk_free_gb": 19,
                "load_1m": 1.2,
            })],
        ):
            result = snapshot(now=now)
        self.assertFalse(result["eligible"])
        self.assertEqual(
            result["reasons"], ["ollama_unhealthy", "disk_low"]
        )

    def test_missing_heartbeat_fails_closed(self):
        with patch("scripts.devnest.kk_mac_admission._search", return_value=[]):
            result = snapshot()
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reasons"], ["heartbeat_missing"])

    def test_high_load_fails_closed(self):
        now = time.time()
        with patch(
            "scripts.devnest.kk_mac_admission._search",
            return_value=[doc({
                "host": "KKs-Mac-Studio",
                "ts": now - 30,
                "ollama_ok": True,
                "disk_free_gb": 78,
                "load_1m": 4.1,
            })],
        ):
            result = snapshot(now=now)
        self.assertFalse(result["eligible"])
        self.assertIn("load_high", result["reasons"])

    def test_load_is_normalized_by_reported_core_count(self):
        # 9.0 on a 14-core Mac is 0.64/core — not the overload that the
        # old absolute 4.0 gate reported every minute on KK-Mac.
        now = time.time()
        with patch(
            "scripts.devnest.kk_mac_admission._search",
            return_value=[doc({
                "host": "KKs-Mac-Studio",
                "ts": now - 30,
                "ollama_ok": True,
                "disk_free_gb": 78,
                "load_1m": 9.0,
                "cpu_cores": 14,
            })],
        ):
            result = snapshot(now=now)
        self.assertTrue(result["eligible"], result["reasons"])
        self.assertEqual(result["reasons"], [])
        self.assertEqual(result["cpu_cores"], 14)
        self.assertEqual(result["load_limit"], 14.0)

    def test_per_core_gate_still_denies_real_overload(self):
        now = time.time()
        with patch(
            "scripts.devnest.kk_mac_admission._search",
            return_value=[doc({
                "host": "KKs-Mac-Studio",
                "ts": now - 30,
                "ollama_ok": True,
                "disk_free_gb": 78,
                "load_1m": 15.0,
                "cpu_cores": 14,
            })],
        ):
            result = snapshot(now=now)
        self.assertFalse(result["eligible"])
        self.assertIn("load_high", result["reasons"])
        self.assertEqual(result["load_limit"], 14.0)

    def test_unknown_core_count_keeps_absolute_limit(self):
        # Legacy heartbeats have no cpu_cores: fail closed with 4.0.
        now = time.time()
        with patch(
            "scripts.devnest.kk_mac_admission._search",
            return_value=[doc({
                "host": "KKs-Mac-Studio",
                "ts": now - 30,
                "ollama_ok": True,
                "disk_free_gb": 78,
                "load_1m": 4.1,
            })],
        ):
            result = snapshot(now=now)
        self.assertFalse(result["eligible"])
        self.assertIn("load_high", result["reasons"])
        self.assertIsNone(result["cpu_cores"])
        self.assertEqual(result["load_limit"], 4.0)

    def test_old_heartbeat_uses_read_only_ssh_load_fallback(self):
        now = time.time()
        with patch(
            "scripts.devnest.kk_mac_admission._search",
            return_value=[doc({
                "host": "KKs-Mac-Studio",
                "ts": now - 30,
                "ollama_ok": True,
                "disk_free_gb": 78,
            })],
        ), patch(
            "scripts.devnest.kk_mac_admission._ssh_load",
            return_value=1.5,
        ):
            result = snapshot(now=now)
        self.assertTrue(result["eligible"])
        self.assertEqual(result["load_source"], "ssh_read_only_fallback")

    def test_old_ip_key_can_match_by_tailnet_identity(self):
        now = time.time()
        with patch(
            "scripts.devnest.kk_mac_admission._search",
            return_value=[doc({
                "host": "192",
                "tailnet_ip": "100.108.217.17",
                "ts": now - 30,
                "ollama_ok": True,
                "disk_free_gb": 78,
                "load_1m": 1.2,
            })],
        ):
            result = snapshot(now=now)
        self.assertTrue(result["eligible"])
        self.assertTrue(result["identity_alias"])

    def test_alias_prefers_freshest_shadow_doc(self):
        # renamed host keys accumulate alias docs under one tailnet_ip —
        # a stale shadow must not deny the fresh canonical heartbeat
        now = time.time()
        docs = [
            doc({"host": "192", "tailnet_ip": "100.108.217.17",
                 "ts": now - 30000, "ollama_ok": True,
                 "disk_free_gb": 55}),  # stale alias, listed first
            doc({"host": "New-Name", "tailnet_ip": "100.108.217.17",
                 "ts": now - 60, "ollama_ok": True,
                 "disk_free_gb": 79, "load_1m": 1.5}),
        ]
        with patch("scripts.devnest.kk_mac_admission._search",
                   return_value=docs):
            result = snapshot(host="kk-mac", now=now)
        self.assertTrue(result["eligible"])
        self.assertEqual(result["disk_free_gb"], 79)

    def test_busy_node_defers_lane(self):
        now = time.time()
        with patch(
            "scripts.devnest.kk_mac_admission._search",
            return_value=[doc({
                "host": "KKs-Mac-Studio",
                "ts": now - 30,
                "ollama_ok": True,
                "disk_free_gb": 78,
                "load_1m": 1.2,
                "tmux_jobs": "vimax-render",
            })],
        ):
            result = snapshot(now=now)
        self.assertFalse(result["eligible"])
        self.assertTrue(result["node_busy"])
        self.assertIn("node_busy:tmux_jobs", result["reasons"])
        # an idle tmux_jobs field does not block
        with patch(
            "scripts.devnest.kk_mac_admission._search",
            return_value=[doc({
                "host": "KKs-Mac-Studio",
                "ts": now - 30,
                "ollama_ok": True,
                "disk_free_gb": 78,
                "load_1m": 1.2,
                "tmux_jobs": "",
            })],
        ):
            result = snapshot(now=now)
        self.assertTrue(result["eligible"])

    def test_load_signals_gate_overload(self):
        now = time.time()
        with patch(
            "scripts.devnest.kk_mac_admission._search",
            return_value=[doc({
                "host": "KKs-Mac-Studio",
                "ts": now - 30,
                "ollama_ok": True,
                "disk_free_gb": 78,
                "load_ok": False,
                "load_1m": 1.2,
            })],
        ):
            result = snapshot(now=now)
        self.assertFalse(result["eligible"])
        self.assertIn("node_busy:load_ok", result["reasons"])
        with patch(
            "scripts.devnest.kk_mac_admission._search",
            return_value=[doc({
                "host": "KKs-Mac-Studio",
                "ts": now - 30,
                "ollama_ok": True,
                "disk_free_gb": 78,
                "load1": 30.0,
                "cpu_cores": 14,
            })],
        ):
            result = snapshot(now=now)
        self.assertFalse(result["eligible"])
        self.assertIn("node_busy:load1", result["reasons"])


class LocalAdmissionLoadTests(TempStateIsolated):
    """On-host worker gate must use the same per-core ceiling."""

    def _snapshot(self, load, cores):
        class _Resp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        stat = type("Stat", (), {"f_bavail": 100, "f_frsize": 10 ** 9})()
        with patch(
            "scripts.devnest.kk_mac_admission.urllib.request.urlopen",
            return_value=_Resp(),
        ), patch(
            "scripts.devnest.kk_mac_admission.os.statvfs", return_value=stat
        ), patch(
            "scripts.devnest.kk_mac_admission._local_load_1m",
            return_value=load,
        ), patch(
            "scripts.devnest.kk_mac_admission.os.cpu_count",
            return_value=cores,
        ), patch(
            "scripts.devnest.kk_mac_admission._local_temp_c",
            return_value=40.0,
        ), patch(
            "scripts.devnest.kk_mac_admission._local_gpu_temp_c",
            return_value=None,
        ), patch(
            "scripts.devnest.kk_mac_admission._local_tmux_jobs",
            return_value="",
        ):
            return local_snapshot()

    def test_local_load_normalized_by_cpu_count(self):
        result = self._snapshot(load=9.0, cores=14)
        self.assertTrue(result["eligible"], result["reasons"])
        self.assertEqual(result["cpu_cores"], 14)
        self.assertEqual(result["load_limit"], 14.0)

    def test_local_overload_denied(self):
        result = self._snapshot(load=15.0, cores=14)
        self.assertFalse(result["eligible"])
        self.assertIn("load_high", result["reasons"])

    def test_local_unknown_cpu_count_falls_back_to_absolute(self):
        result = self._snapshot(load=4.5, cores=0)
        self.assertFalse(result["eligible"])
        self.assertIn("load_high", result["reasons"])
        self.assertEqual(result["load_limit"], 4.0)


class ThermalGateTests(TempStateIsolated):
    """The 55C gate must see the hotter of CPU and GPU sensors."""

    def _local(self, cpu, gpu, *, at=None):
        class _Resp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        stat = type("Stat", (), {"f_bavail": 100, "f_frsize": 10 ** 9})()
        with patch(
            "scripts.devnest.kk_mac_admission.urllib.request.urlopen",
            return_value=_Resp(),
        ), patch(
            "scripts.devnest.kk_mac_admission.os.statvfs", return_value=stat
        ), patch(
            "scripts.devnest.kk_mac_admission._local_load_1m",
            return_value=1.0,
        ), patch(
            "scripts.devnest.kk_mac_admission.os.cpu_count",
            return_value=14,
        ), patch(
            "scripts.devnest.kk_mac_admission._local_temp_c",
            return_value=cpu,
        ), patch(
            "scripts.devnest.kk_mac_admission._local_gpu_temp_c",
            return_value=gpu,
        ), patch(
            "scripts.devnest.kk_mac_admission._local_tmux_jobs",
            return_value="",
        ):
            return local_snapshot(now=at)

    def test_local_gpu_hot_denies_when_cpu_cool(self):
        result = self._local(40.0, 72.3)
        self.assertFalse(result["eligible"])
        self.assertIn("temp_high", result["reasons"])
        self.assertEqual(result["cpu_temp_c"], 72.3)
        self.assertEqual(result["gpu_temp_c"], 72.3)

    def test_local_cpu_hotter_wins(self):
        result = self._local(66.6, 40.0)
        self.assertEqual(result["cpu_temp_c"], 66.6)
        self.assertIn("temp_high", result["reasons"])

    def test_local_both_cool_admits(self):
        result = self._local(40.0, 42.0)
        self.assertTrue(result["eligible"], result["reasons"])

    def test_snapshot_uses_hotter_heartbeat_field(self):
        now = time.time()
        with patch(
            "scripts.devnest.kk_mac_admission._search",
            return_value=[doc({
                "host": "KKs-Mac-Studio",
                "ts": now - 30,
                "ollama_ok": True,
                "disk_free_gb": 78,
                "load_1m": 1.2,
                "cpu_temp_c": 40.0,
                "gpu_temp_c": 72.3,
            })],
        ):
            result = snapshot(now=now)
        self.assertFalse(result["eligible"])
        self.assertIn("temp_high", result["reasons"])
        self.assertEqual(result["cpu_temp_c"], 72.3)
        self.assertEqual(result["gpu_temp_c"], 72.3)

    def test_snapshot_ssh_fallback_probes_both_sensors(self):
        now = time.time()
        readings = {"-c": "40.0\n", "-g": "72.3\n"}
        with patch(
            "scripts.devnest.kk_mac_admission._search",
            return_value=[doc({
                "host": "KKs-Mac-Studio",
                "ts": now - 30,
                "ollama_ok": True,
                "disk_free_gb": 78,
                "load_1m": 1.2,
            })],
        ), patch(
            "scripts.devnest.kk_mac_admission._run_text",
            side_effect=lambda cmd, **kw: readings.get(cmd[-1].split()[-1]),
        ):
            result = snapshot(now=now)
        self.assertFalse(result["eligible"])
        self.assertIn("temp_high", result["reasons"])
        self.assertEqual(result["cpu_temp_c"], 72.3)
        self.assertEqual(result["gpu_temp_c"], 72.3)

    def test_snapshot_hysteresis_holds_until_resume_temp(self):
        now = time.time()

        def snap(temp, at):
            with patch(
                "scripts.devnest.kk_mac_admission._search",
                return_value=[doc({
                    "host": "KKs-Mac-Studio",
                    "ts": at - 30,
                    "ollama_ok": True,
                    "disk_free_gb": 78,
                    "load_1m": 1.2,
                    "cpu_temp_c": temp,
                    "gpu_temp_c": temp,
                })],
            ):
                return snapshot(now=at)

        hot = snap(60.0, now)
        self.assertIn("temp_high", hot["reasons"])
        warm = snap(52.0, now + 60)
        self.assertFalse(warm["eligible"])
        self.assertIn("temp_cooldown", warm["reasons"])
        self.assertTrue(warm["temp_cooling"])
        # Cool enough, but inside the minimum cool-down window: still held.
        early = snap(48.0, now + 120)
        self.assertFalse(early["eligible"])
        self.assertIn("temp_cooldown", early["reasons"])
        cool = snap(48.0, now + 360)
        self.assertTrue(cool["eligible"], cool["reasons"])
        self.assertFalse(cool["temp_cooling"])

    def test_local_hysteresis_holds_until_resume_temp(self):
        now = time.time()
        hot = self._local(60.0, None, at=now)
        self.assertIn("temp_high", hot["reasons"])
        warm = self._local(52.0, None, at=now + 60)
        self.assertFalse(warm["eligible"])
        self.assertIn("temp_cooldown", warm["reasons"])
        early = self._local(48.0, None, at=now + 120)
        self.assertIn("temp_cooldown", early["reasons"])
        cool = self._local(48.0, None, at=now + 360)
        self.assertTrue(cool["eligible"], cool["reasons"])


class ThermalFailClosedTests(TempStateIsolated):
    """Off-host heartbeat has no temperature (root-owned script): the gate
    must deny rather than admit a hot node it cannot measure, unless the
    operator explicitly opted out."""

    def _docs(self, **extra):
        now = time.time()
        body = {"host": "KKs-Mac-Studio", "ts": now - 30,
                "ollama_ok": True, "disk_free_gb": 78, "load_1m": 1.2}
        body.update(extra)
        return [doc(body)]

    def test_unknown_temperature_denies_off_host(self):
        with patch("scripts.devnest.kk_mac_admission._search",
                   return_value=self._docs()):
            result = snapshot(ssh_fallback=False)
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reasons"], ["temp_unknown"])
        self.assertIsNone(result["cpu_temp_c"])

    def test_allow_unknown_temp_opt_in_restores_admission(self):
        with patch("scripts.devnest.kk_mac_admission._search",
                   return_value=self._docs()):
            result = snapshot(ssh_fallback=False, allow_unknown_temp=True)
        self.assertTrue(result["eligible"], result["reasons"])

    def test_thermal_opt_out_disables_high_and_unknown(self):
        with patch("scripts.devnest.kk_mac_admission._search",
                   return_value=self._docs(cpu_temp_c=60.0, gpu_temp_c=60.0)):
            hot = snapshot(thermal_opt_out=True)
        self.assertTrue(hot["eligible"], hot["reasons"])
        self.assertTrue(hot["thermal_opt_out"])
        self.assertEqual(hot["cpu_temp_c"], 60.0)
        with patch("scripts.devnest.kk_mac_admission._search",
                   return_value=self._docs()):
            unknown = snapshot(ssh_fallback=False, thermal_opt_out=True)
        self.assertTrue(unknown["eligible"], unknown["reasons"])

    def test_cooling_state_survives_unknown_temperature(self):
        with patch("scripts.devnest.kk_mac_admission._search",
                   return_value=self._docs(cpu_temp_c=60.0,
                                           gpu_temp_c=60.0)):
            hot = snapshot()
        self.assertIn("temp_high", hot["reasons"])
        with patch("scripts.devnest.kk_mac_admission._search",
                   return_value=self._docs()):
            # ssh_fallback=False -> no sensor; the sticky hold still denies.
            held = snapshot(ssh_fallback=False, allow_unknown_temp=True)
        self.assertFalse(held["eligible"])
        self.assertEqual(held["reasons"], ["temp_cooldown"])

    def test_thermal_gate_projection_filters_other_gates(self):
        with patch("scripts.devnest.kk_mac_admission._search",
                   return_value=self._docs(cpu_temp_c=60.0,
                                           gpu_temp_c=60.0,
                                           load_1m=99.0)):
            gate = thermal_gate()
        self.assertFalse(gate["eligible"])
        self.assertEqual(gate["reasons"], ["temp_high"])
        self.assertEqual(gate["cpu_temp_c"], 60.0)

    def test_default_ssh_fallback_failed_probes_deny(self):
        """The live heartbeat emits cpu_temp_c=null. With the DEFAULT
        ssh_fallback=True, two failed read-only smctemp probes must still
        fail closed with temp_unknown (the narrow opt-out remains available)."""
        probes = []

        def run(cmd, timeout=None):
            probes.append(" ".join(cmd))
            return None

        with patch("scripts.devnest.kk_mac_admission._search",
                   return_value=self._docs()), patch(
            "scripts.devnest.kk_mac_admission._run_text",
            side_effect=run):
            result = snapshot()
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reasons"], ["temp_unknown"])
        self.assertEqual(sum("smctemp -c" in p for p in probes), 1)
        self.assertEqual(sum("smctemp -g" in p for p in probes), 1)


class ThermalStateFailureTests(TempStateIsolated):
    """An unwritable cache must not quietly open the gate, and the
    per-host (not shared) hold limitation is asserted explicitly."""

    def _docs(self, temp, at):
        return [doc({"host": "KKs-Mac-Studio", "ts": at - 30,
                     "ollama_ok": True, "disk_free_gb": 78,
                     "load_1m": 1.2, "cpu_temp_c": temp,
                     "gpu_temp_c": temp})]

    def _snap(self, temp, at, path):
        with patch("scripts.devnest.kk_mac_admission._search",
                   return_value=self._docs(temp, at)), patch.object(
            admission_mod, "TEMP_STATE_PATH", path):
            return snapshot(now=at)

    def test_unwritable_cache_preserves_cooldown_in_process(self):
        with tempfile.TemporaryDirectory() as td:
            blocker = Path(td) / "not-a-dir"
            blocker.write_text("block")
            unwritable = str(blocker / "state.json")
            now = time.time()
            hot = self._snap(60.0, now, unwritable)
            self.assertIn("temp_high", hot["reasons"])
            warm = self._snap(52.0, now + 60, unwritable)
            self.assertIn("temp_cooldown", warm["reasons"])
            self.assertFalse(warm["eligible"])
            self.assertTrue(warm["temp_cooling"])
            # Even after the clock-based cool-down, a FAILED clear keeps
            # the hold (fail closed instead of silently re-admitting).
            late = self._snap(47.0, now + 400, unwritable)
            self.assertIn("temp_cooldown", late["reasons"])
            self.assertFalse(late["eligible"])

    def test_each_host_enforces_its_own_hold(self):
        """Documented limitation: state is per-host/path, not a shared
        cross-host ledger. A on host A must not open host B's gate."""
        with tempfile.TemporaryDirectory() as td:
            a, b = str(Path(td) / "a.json"), str(Path(td) / "b.json")
            now = time.time()
            hot_a = self._snap(60.0, now, a)
            self.assertIn("temp_high", hot_a["reasons"])
            at = now + 120
            held_a = self._snap(47.0, at, a)
            self.assertIn("temp_cooldown", held_a["reasons"])
            self.assertFalse(held_a["eligible"])
            free_b = self._snap(47.0, at, b)
            self.assertEqual(free_b["reasons"], [])
            self.assertTrue(free_b["eligible"])


class ThermalConfigValidationTests(TempStateIsolated):
    def _snap(self, **kw):
        now = time.time()
        with patch("scripts.devnest.kk_mac_admission._search",
                   return_value=[doc({
                       "host": "KKs-Mac-Studio", "ts": now - 30,
                       "ollama_ok": True, "disk_free_gb": 78,
                       "load_1m": 1.2,
                       "cpu_temp_c": kw.pop("_temp", 40.0),
                       "gpu_temp_c": 40.0})]):
            return snapshot(**kw)

    def test_resume_above_hold_denies_hot_node(self):
        result = self._snap(_temp=56.0, resume_temp_c=70.0)
        self.assertIn("thermal_config_invalid", result["reasons"])
        self.assertIn("temp_high", result["reasons"])
        self.assertFalse(result["eligible"])

    def test_negative_cooldown_denies(self):
        result = self._snap(min_cooldown_s=-1.0)
        self.assertIn("thermal_config_invalid", result["reasons"])
        self.assertFalse(result["eligible"])

    def test_invalid_env_default_denies(self):
        with patch.object(admission_mod, "THERMAL_ENV_INVALID", True):
            result = self._snap()
        self.assertIn("thermal_config_invalid", result["reasons"])
        self.assertFalse(result["eligible"])


class QuietHoursTests(unittest.TestCase):
    """quiet_hours_active: do-not-run window in kk-mac local time (ICT
    +7), wraps midnight; malformed windows return None so callers can
    fail closed."""

    def _ts(self, hm):
        # anchor an ICT wall-clock time: 2026-11-20 is a Friday; the
        # helper only reads hour/minute in the +7 zone.
        from datetime import datetime, timedelta, timezone
        h, m = (int(x) for x in hm.split(":"))
        dt = datetime(2026, 11, 20, h, m,
                      tzinfo=timezone(timedelta(hours=7)))
        return dt.timestamp()

    def test_inside_simple_window(self):
        from scripts.devnest.kk_mac_admission import quiet_hours_active
        self.assertIs(quiet_hours_active("23:00-07:00",
                                         now=self._ts("23:30")), True)
        self.assertIs(quiet_hours_active("23:00-07:00",
                                         now=self._ts("02:15")), True)

    def test_outside_window(self):
        from scripts.devnest.kk_mac_admission import quiet_hours_active
        self.assertIs(quiet_hours_active("23:00-07:00",
                                         now=self._ts("12:00")), False)
        self.assertIs(quiet_hours_active("23:00-07:00",
                                         now=self._ts("07:00")), False)
        self.assertIs(quiet_hours_active("08:00-18:00",
                                         now=self._ts("09:00")), True)

    def test_malformed_windows(self):
        from scripts.devnest.kk_mac_admission import quiet_hours_active
        for bad in ("", "overnight", "23-07", "25:00-07:00",
                    "23:60-07:00", "07:00-07:00"):
            self.assertIsNone(quiet_hours_active(bad,
                                                 now=self._ts("12:00")),
                              msg=bad)
