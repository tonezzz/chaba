"""deploy-map-audit parser coverage (card deploy-map-conformance-report).

Pins the tolerant-parse contract: each deploy path's declared unit map
must keep yielding host -> unit sets, and a reshaped script must surface
as MAP-UNPARSEABLE rather than silently producing an empty map (an empty
map would report every live unit LIVE-UNMAPPED — or worse, nothing).
"""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/deploy/deploy-map-audit.py"

spec = importlib.util.spec_from_file_location("deploy_map_audit", SCRIPT)
dma = importlib.util.module_from_spec(spec)
sys.modules["deploy_map_audit"] = dma
spec.loader.exec_module(dma)


class TestMapParsers(unittest.TestCase):
    def test_deploy_ada_hosts_and_units(self):
        unparseable = []
        maps = dma.parse_deploy_ada(unparseable)
        self.assertEqual(unparseable, [])
        self.assertIn("idc03", maps)
        self.assertIn("ada-ai-kraut.service", maps["idc03"]["units"])
        self.assertIn("ada-tg-relay-mn.service", maps["idc03"]["units"])
        # live-unmapped units declared on idc03 (deploy-map audit
        # 2026-12-18): ada-relay-fwd / ada-scenario-full / ada-scenario-smoke
        # / ada-stt are all mapped now
        for u in ("ada-relay-fwd.service", "ada-scenario-full.service",
                  "ada-scenario-smoke.service", "ada-stt.service"):
            self.assertIn(u, maps["idc03"]["units"])
        self.assertIn("mn01", maps)
        self.assertIn("ada-ha-tony.service", maps["mn01"]["units"])
        # tony-dell has no deploy-ada units — the bogus chaba-guest.service
        # entry was removed from the deploy-ada map
        self.assertNotIn("tony-dell", maps)
        # 'all' is a union selector, never a probe target
        self.assertNotIn("all", maps)

    def test_deploy_diff_rows(self):
        unparseable = []
        maps = dma.parse_deploy_diff(unparseable)
        self.assertEqual(unparseable, [])
        self.assertIn("idc03", maps)
        self.assertIn("ada-ai-kraut.service", maps["idc03"]["units"])
        self.assertIn("tony-dell", maps)
        # tony-dell: bogus mapped-missing units removed, live-unmapped
        # units declared (deploy-map audit 2026-12-18)
        for u in ("chaba-postgres-16.service", "chaba-services-regen-fail.service"):
            self.assertIn(u, maps["tony-dell"]["units"])
        for u in ("chaba-board-api.service", "chaba-monitoring-dashboard.service"):
            self.assertNotIn(u, maps["tony-dell"]["units"])

    def test_deploy_mn_ha_dev(self):
        unparseable = []
        maps = dma.parse_deploy_mn_ha_dev(unparseable)
        self.assertEqual(unparseable, [])
        self.assertEqual(maps, {"mn01": {"units": {"mn-ha-dev.service"},
                                      "source": "deploy-mn-ha-dev"}})

    def test_promote_lane_parses(self):
        unparseable = []
        maps = dma.parse_promote_lane(unparseable)
        self.assertEqual(unparseable, [])
        # prod instances may legitimately resolve to zero units today
        # (no quadlet declared for tony-ha/ada-ha on tony-omen) — the
        # contract is "parses without MAP-UNPARSEABLE", not non-empty.

    def test_collect_maps_normalizes_hosts(self):
        unparseable = []
        maps = dma.collect_maps(unparseable)
        self.assertIn("idc03", maps)
        self.assertTrue(all("_" not in h for h in maps))
        # repo-only deploy-diff rows legitimately yield empty unit sets
        nonempty = {h: s for h, s in maps.items() if s["units"]}
        self.assertTrue(nonempty)
        for slot in nonempty.values():
            self.assertTrue(slot["prefixes"])
            self.assertTrue(slot["by_source"])

    def test_jobs_coverage_has_rendered_names(self):
        cov = dma.jobs_coverage()
        self.assertIn("con01", cov)
        self.assertIn("deploy-map-audit.service", cov["con01"])
        self.assertIn("deploy-map-audit.timer", cov["con01"])
        self.assertIn("idc03", cov)

    def test_unparseable_on_missing_script(self):
        # a renamed/reshaped deploy-ada.sh must surface MAP-UNPARSEABLE,
        # never an empty-but-clean map
        with tempfile.TemporaryDirectory() as td:
            fake = Path(td) / "deploy-ada.sh"
            fake.write_text("#!/bin/bash\necho reshaped\n")
            old = dma.DEPLOY_ADA
            dma.DEPLOY_ADA = fake
            try:
                unparseable = []
                out = dma.parse_deploy_ada(unparseable)
                self.assertEqual(out, {})
                self.assertTrue(unparseable)
            finally:
                dma.DEPLOY_ADA = old

    def test_analyze_classes(self):
        maps = {"units": {"ada-x.service", "ada-y.service"},
                "prefixes": {"ada-"}}
        probe = {
            "files": {"ada-x.service": "enabled",
                      "ada-live.service": "enabled",
                      "other.service": "enabled",
                      "ada-off.service": "disabled"},
            "active": [],
            "load": {"ada-x.service": "loaded",
                     "ada-y.service": "not-found"},
        }
        res = dma.analyze("h", maps, probe, set())
        self.assertEqual(res["mapped_missing"],
                         ["ada-y.service (LoadState=not-found)"])
        self.assertEqual(res["live_unmapped"],
                         ["ada-live.service (enabled)"])
        # 'other.service' is outside mapped namespaces; ada-off is
        # disabled and inactive — neither is live-unmapped.


if __name__ == "__main__":
    unittest.main()
