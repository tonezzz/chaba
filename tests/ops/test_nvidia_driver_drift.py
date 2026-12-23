"""Unit tests for nvidia-driver-drift — version parsing + finding legs.

The OPS-1882 regression shape: userspace ahead of the loaded kernel
module must fire version-skew; a host with no nvidia at all must stay
silent (the script is fleet-safe).
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ops" / "nvidia-driver-drift.py"

spec = importlib.util.spec_from_file_location("nvidia_driver_drift", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["nvidia_driver_drift"] = mod
spec.loader.exec_module(mod)


def gathered(module=None, by_ver=None, reboot=False, pkgs=None,
             smi_detail=""):
    return {
        "module": module,
        "userspace": by_ver or {},
        "userspace_modal": next(iter(by_ver), None) if by_ver else None,
        "smi_version": None,
        "smi_detail": smi_detail,
        "reboot_required": reboot,
        "reboot_pkgs": pkgs or [],
    }


DRV = {"595.112.07": ["nvidia-driver-595-open", "nvidia-utils-595",
                      "libnvidia-compute-595"]}


class Parsing(unittest.TestCase):
    def test_upstream_version_strips_revision_and_epoch(self):
        self.assertEqual(mod.upstream_version("595.112.07-0ubuntu0.26.04.1"),
                         "595.112.07")
        self.assertEqual(mod.upstream_version("1:580.95.05-0ubuntu1"),
                         "580.95.05")

    def test_kernel_module_version_parse(self, tmp_path=None):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".txt",
                                         delete=False) as f:
            f.write("NVRM version: NVIDIA UNIX x86_64 Kernel Module  "
                    "595.99.02  Thu Oct 23 00:00:00 2026\n"
                    "GCC version:  gcc version 13.2.0\n")
            path = f.name
        try:
            self.assertEqual(mod.kernel_module_version(path), "595.99.02")
        finally:
            Path(path).unlink()

    def test_kernel_module_version_missing(self):
        self.assertIsNone(
            mod.kernel_module_version("/nonexistent/proc/nvidia/version"))

    def test_version_tuple_orders_dotted(self):
        self.assertGreater(mod.version_tuple("595.112.07"),
                           mod.version_tuple("595.99.02"))
        self.assertEqual(mod.version_tuple("595.112.07"),
                         mod.version_tuple("595.112.07"))


class Evaluate(unittest.TestCase):
    def test_no_nvidia_is_silent(self):
        self.assertEqual(mod.evaluate(gathered()), [])

    def test_ops1882_skew_shape_fires(self):
        g = gathered(module="595.99.02", by_ver=DRV, reboot=True,
                     pkgs=["linux-image-7.0.0-44-generic",
                           "nvidia-driver-595-open"])
        conds = {c for c, _, _ in mod.evaluate(g)}
        self.assertIn("version-skew", conds)
        self.assertIn("reboot-pending", conds)
        skew = next(t for c, _, t in mod.evaluate(g) if c == "version-skew")
        self.assertIn("userspace AHEAD of kernel", skew)

    def test_matched_versions_clean(self):
        g = gathered(module="595.112.07", by_ver=DRV)
        self.assertEqual(mod.evaluate(g), [])

    def test_module_missing_with_userspace(self):
        g = gathered(module=None, by_ver=DRV)
        conds = {c for c, _, _ in mod.evaluate(g)}
        self.assertIn("module-not-loaded", conds)

    def test_userspace_split_flagged(self):
        # modal (most packages) = 580.95.05 vs module 595.112.07 -> skew;
        # the second installed version is the split finding.
        g = gathered(module="595.112.07",
                     by_ver={"580.95.05": ["nvidia-utils-580",
                                           "libnvidia-compute-580"],
                             "595.112.07": ["nvidia-driver-595-open"]})
        conds = {c for c, _, _ in mod.evaluate(g)}
        self.assertIn("userspace-split", conds)
        self.assertIn("version-skew", conds)

    def test_reboot_pending_requires_nvidia_relevance(self):
        # unrelated pending reboot (desktop app only) -> no finding
        g = gathered(module="595.112.07", by_ver=DRV, reboot=True,
                     pkgs=["firefox", "thunderbird"])
        self.assertNotIn("reboot-pending",
                         {c for c, _, _ in mod.evaluate(g)})
        # bare reboot-required (no .pkgs attribution) -> still noted
        g = gathered(module="595.112.07", by_ver=DRV, reboot=True,
                     pkgs=[])
        self.assertIn("reboot-pending",
                      {c for c, _, _ in mod.evaluate(g)})


if __name__ == "__main__":
    unittest.main()
