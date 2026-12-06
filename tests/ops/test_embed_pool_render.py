"""embed-pool-render coverage (card embed-pool-control-plane, MEM-1881).

Pins the Phase-1 contract: ssot.embed-pool.yml is the single declaration
of embed-pool upstreams; the renderer emits exactly the enabled hosts'
URLs split primary/overflow, disabled hosts (kk-mac offline, idc03 local
exclusion, tony-dell wrong vector space) never reach the drop-in, and the
manifest validates clean.
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/embed-pool-render.py"
SSOT = REPO / "docs/ssot/infrastructure/ssot.embed-pool.yml"

spec = importlib.util.spec_from_file_location("embed_pool_render", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["embed_pool_render"] = mod
spec.loader.exec_module(mod)


class EmbedPoolRenderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = mod.load_ssot(SSOT)

    def test_manifest_validates(self):
        self.assertEqual(mod.validate(self.doc), [])

    def test_enabled_membership(self):
        prim, ovf = mod.pool_members(self.doc)
        # Live pool at 2026-12-06 minus the dead kk-mac entry.
        self.assertEqual(
            prim,
            ["http://100.75.102.88:11434", "http://100.123.163.11:11434"])
        self.assertEqual(ovf, ["http://100.72.146.39:11434"])

    def test_disabled_hosts_never_render(self):
        content = mod.render_content(self.doc)
        for dead in ("127.0.0.1:11447", "100.108.217.17",
                     "100.102.134.91:11434", "100.68.142.13",
                     "100.77.76.112"):
            self.assertNotIn(dead, content)

    def test_plan_shape_for_shim_host(self):
        plan = mod.render_plan(self.doc, "idc03")
        self.assertEqual(plan["unit"], "embed-pool-shim.service")
        self.assertEqual(plan["scope"], "user")
        self.assertTrue(plan["path"].endswith(
            "embed-pool-shim.service.d/zzzzzz-embed-pool-ssot.conf"))
        self.assertIn("EMBED_POOL_UPSTREAMS=http://100.75.102.88:11434,"
                      "http://100.123.163.11:11434", plan["content"])
        self.assertIn("EMBED_POOL_DEFER_UPSTREAMS=http://100.72.146.39:11434",
                      plan["content"])
        self.assertIn("EMBED_POOL_TIMEOUT_S=16", plan["content"])
        self.assertIn("EMBED_POOL_DEFER_AFTER_MS=2500", plan["content"])
        # legacy hand drop-ins are slated for removal
        self.assertEqual(len(plan["legacy_dropin_paths"]), 5)
        self.assertTrue(all(p.endswith(".conf") for p in
                            plan["legacy_dropin_paths"]))
        # expected membership mirrors what /health should report
        self.assertEqual(plan["expected_upstreams"],
                         ["http://100.75.102.88:11434",
                          "http://100.123.163.11:11434"])
        self.assertEqual(plan["expected_defer_upstreams"],
                         ["http://100.72.146.39:11434"])

    def test_plan_empty_off_shim_host(self):
        self.assertEqual(mod.render_plan(self.doc, "idc02"), {})
        self.assertEqual(mod.render_plan(self.doc, "con01"), {})

    def test_validation_catches_bad_role(self):
        import copy
        doc = copy.deepcopy(self.doc)
        doc["hosts"]["idc02"]["role"] = "sidecar"
        errs = mod.validate(doc)
        self.assertTrue(any("idc02" in e and "role" in e for e in errs))

    def test_validation_catches_enabled_without_pool_model(self):
        import copy
        doc = copy.deepcopy(self.doc)
        doc["hosts"]["tony-dell"]["enabled"] = True
        errs = mod.validate(doc)
        self.assertTrue(any("tony-dell" in e and "bge-m3" in e
                            for e in errs))

    def test_validation_catches_duplicate_upstreams(self):
        import copy
        doc = copy.deepcopy(self.doc)
        doc["hosts"]["con01"]["upstream"] = "http://100.123.163.11:11434"
        errs = mod.validate(doc)
        self.assertTrue(any("duplicates" in e for e in errs))


if __name__ == "__main__":
    unittest.main()
