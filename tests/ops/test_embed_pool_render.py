"""embed-pool-render coverage (card embed-pool-control-plane, MEM-1881).

Pins the Phase-1 contract: ssot.embed-pool.yml is the single declaration
of embed-pool upstreams; the renderer emits exactly the enabled hosts'
URLs split primary/overflow, disabled hosts (idc03 local exclusion,
macbook unverified) never reach the drop-in, and the manifest validates
clean. Membership tracks the live SSOT: idc02 is overflow (MEM-1880),
tony-dell via the :11446 tunnel (enabled 2026-12-08); kk-mac's :11447
shim leg is disabled while the host is unreachable (OPS-3776,
2026-12-30).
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
        # omen is the sole primary racer; idc02/con01 are CPU overflow,
        # tony-dell rides its loopback tunnel upstream; kk-mac's shim leg
        # is disabled while the host is unreachable.
        self.assertEqual(prim, ["http://100.75.102.88:11434"])
        self.assertEqual(
            ovf,
            ["http://100.123.163.11:11434", "http://100.72.146.39:11434",
             "http://127.0.0.1:11446"])

    def test_disabled_hosts_never_render(self):
        content = mod.render_content(self.doc)
        # idc03's local ollama (deliberate exclusion), macbook's
        # unverified node, kk-mac's disabled :11447 shim leg, and the
        # raw tailnet binds of kk-mac/tony-dell (tony-dell renders via
        # its loopback tunnel upstream instead) stay out of the drop-in.
        for dead in ("100.108.217.17", "100.102.134.91:11434",
                     "127.0.0.1:11454", "100.77.76.112", "100.68.142.13",
                     "127.0.0.1:11447"):
            self.assertNotIn(dead, content)

    def test_plan_shape_for_shim_host(self):
        plan = mod.render_plan(self.doc, "idc03")
        self.assertEqual(plan["unit"], "embed-pool-shim.service")
        self.assertEqual(plan["scope"], "user")
        self.assertTrue(plan["path"].endswith(
            "embed-pool-shim.service.d/zzzzzz-embed-pool-ssot.conf"))
        self.assertIn("Environment=EMBED_POOL_UPSTREAMS="
                      "http://100.75.102.88:11434\n", plan["content"])
        self.assertIn(
            "Environment=EMBED_POOL_DEFER_UPSTREAMS="
            "http://100.123.163.11:11434,http://100.72.146.39:11434,"
            "http://127.0.0.1:11446,"
            "http://100.102.134.91:11440\n",
            plan["content"])
        self.assertIn("EMBED_POOL_TIMEOUT_S=16", plan["content"])
        self.assertIn("EMBED_POOL_DEFER_AFTER_MS=2500", plan["content"])
        # legacy hand drop-ins are slated for removal
        self.assertEqual(len(plan["legacy_dropin_paths"]), 5)
        self.assertTrue(all(p.endswith(".conf") for p in
                            plan["legacy_dropin_paths"]))
        # expected membership mirrors what /health should report
        self.assertEqual(plan["expected_upstreams"],
                         ["http://100.75.102.88:11434"])
        self.assertEqual(
            plan["expected_defer_upstreams"],
            ["http://100.123.163.11:11434", "http://100.72.146.39:11434",
             "http://127.0.0.1:11446",
             "http://100.102.134.91:11440"])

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
        # macbook is the declared-but-disabled node with models: [] —
        # flipping it on must fail validation (no bge-m3 in the space).
        doc["hosts"]["macbook"]["enabled"] = True
        errs = mod.validate(doc)
        self.assertTrue(any("macbook" in e and "bge-m3" in e
                            for e in errs))

    def test_validation_catches_duplicate_upstreams(self):
        import copy
        doc = copy.deepcopy(self.doc)
        doc["hosts"]["con01"]["upstream"] = "http://100.123.163.11:11434"
        errs = mod.validate(doc)
        self.assertTrue(any("duplicates" in e for e in errs))


if __name__ == "__main__":
    unittest.main()
