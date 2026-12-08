"""Unit tests for the mcp-colab queue-start command gate."""

from __future__ import annotations

import importlib.util
import json
import sys
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
SERVER = REPO / "mcp-servers/mcp-colab/server.py"
BOOT = "e115005b-b512-4d29-8b76-80bc30f853c3"


class FakeFastMCP:
    def __init__(self, _name):
        pass

    def tool(self):
        return lambda fn: fn


def load_server():
    fake_mcp = types.ModuleType("mcp")
    fake_server = types.ModuleType("mcp.server")
    fake_fastmcp = types.ModuleType("mcp.server.fastmcp")
    fake_fastmcp.FastMCP = FakeFastMCP
    modules = {
        "mcp": fake_mcp,
        "mcp.server": fake_server,
        "mcp.server.fastmcp": fake_fastmcp,
    }
    spec = importlib.util.spec_from_file_location("mcp_colab_under_test", SERVER)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
    return module


class TestColabQueueStart(unittest.TestCase):
    def setUp(self):
        self.server = load_server()
        self.record = {
            "boot_id": BOOT,
            "kind": "managed-notebook",
            "ts": time.time(),
            "gpu": "Tesla T4",
            "gpu_gb": 15,
            "drive_mounted": True,
        }
        self.captured = {}

    def fake_rclone(self, *args, **_kwargs):
        op = args[0]
        if op == "mkdir":
            return 0, ""
        if op == "lsf":
            return 0, f"{BOOT}.json"
        if op == "cat":
            path = args[1]
            if path.endswith(f"{BOOT}.json"):
                return 0, json.dumps(self.record)
            if path.endswith("/runner.id"):
                if self.captured.get("runner_id"):
                    return 0, json.dumps(self.captured["runner_id"])
                return 3, "not found"
            if path.endswith("/heartbeat"):
                return 0, f"{time.time() - 3600:.0f} idle exit"
            if path.endswith("/lease"):
                return 0, json.dumps({
                    "worker": "old-worker", "epoch": 4,
                    "ts": time.time() - 3600,
                })
            if path == self.captured.get("ack_path"):
                return 0, json.dumps(self.captured["ack"])
            return 3, "not found"
        if op == "copyto":
            payload = json.loads(Path(args[1]).read_text())
            self.captured["request"] = payload
            self.captured["ack_path"] = args[2].replace("/requests/", "/acks/")
            self.captured["ack"] = {
                "request_id": payload["request_id"],
                "target_boot_id": BOOT,
                "status": "started",
                "message": "queue pid 123",
            }
            return 0, ""
        raise AssertionError(f"unexpected rclone operation: {args}")

    def test_requires_explicit_confirmation_before_drive_io(self):
        with patch.object(self.server, "_rclone") as rclone:
            result = self.server.colab_queue_start(BOOT, confirm=False)
        self.assertIn("REFUSED", result)
        rclone.assert_not_called()

    def test_stale_runtime_refused_without_queue_request(self):
        self.record["ts"] = time.time() - 600
        with patch.object(self.server, "_rclone", side_effect=self.fake_rclone):
            result = self.server.colab_queue_start(BOOT, confirm=True)
        self.assertIn("stale", result)
        self.assertNotIn("request", self.captured)

    def test_existing_runner_refused(self):
        self.captured["runner_id"] = {
            "pid": 123, "boot_id": BOOT, "worker": "current-worker",
            "epoch": 2, "ts": time.time(),
        }
        with patch.object(self.server, "_rclone", side_effect=self.fake_rclone):
            result = self.server.colab_queue_start(BOOT, confirm=True)
        self.assertIn("runner.id is present", result)
        self.assertNotIn("request", self.captured)

    def test_fresh_runtime_gets_targeted_request_and_ack(self):
        with patch.object(self.server, "_rclone", side_effect=self.fake_rclone):
            result = self.server.colab_queue_start(BOOT, confirm=True)
            status = self.server.colab_queue_request_status(
                self.captured["request"]["request_id"])
        self.assertIn("started", result)
        self.assertEqual(self.captured["request"]["command"], "start_queue")
        self.assertTrue(self.captured["request"]["confirmed"])
        self.assertEqual(self.captured["request"]["target_boot_id"], BOOT)
        self.assertIn("started", status)

    def test_session_status_formats_legacy_record_without_epoch_overflow(self):
        legacy = {
            "boot_id": BOOT,
            "last_seen": time.time() - 3600,
            "gpu": {"name": "Tesla T4", "memory_mib": 15360, "used_mib": 0},
            "drive_mounted": True,
        }

        def fake_rclone(*args, **_kwargs):
            if args[0] == "cat":
                path = args[1]
                if path.endswith("/heartbeat"):
                    return 0, f"{time.time() - 3600:.0f} old-job exit"
                if path.endswith("/lease"):
                    return 0, json.dumps({"worker": "old", "epoch": 1,
                                         "ts": time.time() - 3600})
                if path.endswith("/runner.id"):
                    return 3, "not found"
            raise AssertionError(f"unexpected rclone operation: {args}")

        with patch.object(
                self.server, "_runtime_records",
                return_value=([legacy], "")), patch.object(
                    self.server, "_rclone", side_effect=fake_rclone):
            result = self.server.colab_session_status()
        self.assertIn(BOOT, result)
        self.assertIn("Tesla T4 15.0GB", result)
        self.assertIn("STALE 60min", result)
        self.assertNotIn("unknownmin", result)


class TestQuotaGuard(unittest.TestCase):
    """Item 2 (colab-lane-hardening): colab_queue_start reports the
    monthly quota estimate and can refuse over-budget starts when
    COLAB_QUOTA_ENFORCE=1 + COLAB_MONTHLY_GPU_MIN are set."""

    def setUp(self):
        self.server = load_server()
        self.record = {
            "boot_id": BOOT, "kind": "managed-notebook",
            "ts": time.time(), "gpu": "Tesla T4", "gpu_gb": 15,
            "drive_mounted": True,
        }
        self.captured = {}
        self.quota_status = {
            "ts": time.time(), "month": "2026-12",
            "gpu_min_actual": 120.0, "vm_min_actual": 300.0,
            "events": 9, "pending_gpu_min": 30.0,
            "pending_vm_min": 45.0, "pending_units": 2,
        }
        self.pack_costs = {"entries": {
            "job-a": {"kind": "job", "scope": "work", "est_s": 1800,
                      "gpu_gb": 4},
            "pack-x": {"kind": "pack", "scope": "pack", "est_s": 900,
                       "gpu_gb": 0},
        }}
        # packs lsf: pack-a has pack.yml but no done -> pending;
        # pack-b has both -> done, excluded
        self.packs_lsf = "pack-a/pack.yml\npack-b/pack.yml\npack-b/done\n"
        self.job_dones_lsf = ""

    def fake_rclone(self, *args, **_kwargs):
        op = args[0]
        path = args[1] if len(args) > 1 else ""
        if op == "mkdir":
            return 0, ""
        if op == "lsf":
            if path.endswith("runtime-sessions/") or \
                    "runtime-sessions" in path:
                return 0, f"{BOOT}.json"
            if "queue/done" in path:
                return 0, self.job_dones_lsf
            if "/packs" in path:
                return 0, self.packs_lsf
            return 0, ""
        if op == "cat":
            if path.endswith(f"{BOOT}.json"):
                return 0, json.dumps(self.record)
            if path.endswith("/runner.id"):
                return 3, "not found"
            if path.endswith("/heartbeat"):
                return 0, f"{time.time() - 3600:.0f} idle exit"
            if path.endswith("/lease"):
                return 0, json.dumps({"worker": "old", "epoch": 1,
                                      "ts": time.time() - 3600})
            if path.endswith("/quota-status.json"):
                return 0, json.dumps(self.quota_status)
            if path.endswith("/pack-costs.json"):
                return 0, json.dumps(self.pack_costs)
            if path == self.captured.get("ack_path"):
                return 0, json.dumps(self.captured["ack"])
            return 3, "not found"
        if op == "copyto":
            payload = json.loads(Path(args[1]).read_text())
            self.captured["request"] = payload
            self.captured["ack_path"] = args[2].replace(
                "/requests/", "/acks/")
            self.captured["ack"] = {
                "request_id": payload["request_id"],
                "target_boot_id": BOOT, "status": "started",
                "message": "queue pid 123",
            }
            return 0, ""
        raise AssertionError(f"unexpected rclone operation: {args}")

    def test_estimate_only_reports_quota_line(self):
        with patch.dict("os.environ", {}, clear=False), \
                patch.object(self.server, "_rclone",
                             side_effect=self.fake_rclone):
            for k in ("COLAB_QUOTA_ENFORCE", "COLAB_MONTHLY_GPU_MIN"):
                import os
                os.environ.pop(k, None)
            result = self.server.colab_queue_start(BOOT, confirm=True)
        self.assertIn("started", result)
        self.assertIn("quota[2026-12]", result)
        self.assertIn("120.0 GPU-min actual", result)
        self.assertIn("estimate-only", result)

    def test_enforce_refuses_over_budget(self):
        import os
        with patch.dict("os.environ",
                        {"COLAB_QUOTA_ENFORCE": "1",
                         "COLAB_MONTHLY_GPU_MIN": "100"}), \
                patch.object(self.server, "_rclone",
                             side_effect=self.fake_rclone):
            result = self.server.colab_queue_start(BOOT, confirm=True)
        self.assertIn("REFUSED", result)
        self.assertIn("quota projection", result)
        self.assertNotIn("request", self.captured)

    def test_enforce_under_budget_and_override(self):
        import os
        env = {"COLAB_QUOTA_ENFORCE": "1", "COLAB_MONTHLY_GPU_MIN": "10000"}
        with patch.dict("os.environ", env), \
                patch.object(self.server, "_rclone",
                             side_effect=self.fake_rclone):
            result = self.server.colab_queue_start(BOOT, confirm=True)
        self.assertIn("started", result)

        # over budget but override_quota bypasses once
        self.captured.clear()
        env2 = {"COLAB_QUOTA_ENFORCE": "1",
                "COLAB_MONTHLY_GPU_MIN": "100"}
        with patch.dict("os.environ", env2), \
                patch.object(self.server, "_rclone",
                             side_effect=self.fake_rclone):
            result = self.server.colab_queue_start(
                BOOT, confirm=True, override_quota=True)
        self.assertIn("started", result)
        self.assertIn("request", self.captured)

    def test_pending_estimate_counts_unpriced_packs_as_gpu(self):
        # pack-a pending (pack.yml, no done); pack-b done -> excluded.
        # job-a work-scope pending, job-x env always pending.
        self.pack_costs["entries"]["job-x"] = {
            "kind": "job", "scope": "env", "est_s": 600, "gpu_gb": 0}
        with patch.object(self.server, "_rclone",
                          side_effect=self.fake_rclone):
            pend = self.server._pending_estimate(self.pack_costs)
        self.assertEqual(pend["units"], 3)   # pack-a + job-a + job-x
        # pack-x gpu_gb=0 -> CPU; job-x env cpu; job-a gpu 4 -> gpu_min
        # = (900 pack-x? no: pack-x not pending) -> job-a 1800s gpu +
        # pack-a unpriced? pack-a IS in entries? no -> DEFAULT_EST_S gpu
        self.assertGreater(pend["gpu_min"], 0)
        self.assertIn("pack-a", pend["names"])
        self.assertIn("job-a", pend["names"])
        self.assertIn("job-x", pend["names"])
        self.assertNotIn("pack-b", pend["names"])


if __name__ == "__main__":
    unittest.main()
