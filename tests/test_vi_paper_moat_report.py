"""vi-paper.py scorer-v2 moat reporting (card vi-moat-proxy-replace).

The scorer-v2 shadow variant must keep reporting WHAT feeds the v2
moat_proxies sub-score — per-pick component + raw proxy inputs plus
universe coverage — inside period['shadow'][id]['moat']. Non-v2
scorers report nothing (v1 moat is flat by design; v1-no-quality/v3
neutralize it). No network.
"""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "trading" / "vi" / "vi-paper.py"

spec = importlib.util.spec_from_file_location("vi_paper", SCRIPT)
vp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vp)


def _rows():
    """Two scored rows: A has full v2 moat inputs, B has them missing."""
    return [
        {"sym": "AAA", "score": 70.0, "gate": True,
         "components": {"moat_proxies": 0.325},
         "moat_inputs": {"revenue": None, "capex_rev": None,
                         "rd_rev": None, "has_rd": False,
                         "op_margin_cv_ts": 0.4,
                         "gp_margin_cv_ts": 0.5},
         "alt": {"v2": {
             "score": 72.0, "iv": 10.0, "gate": True,
             "comps": {"moat_proxies": 0.81,
                       "profitability": 0.7},
             "moat_inputs": {"revenue": 1e10, "capex_rev": 0.03,
                             "rd_rev": 0.12, "has_rd": True,
                             "op_margin_cv_ts": 0.1,
                             "gp_margin_cv_ts": 0.15}}}},
        {"sym": "BBB", "score": 65.0, "gate": False,
         "components": {"moat_proxies": 0.325},
         "moat_inputs": {"revenue": None, "capex_rev": None,
                         "rd_rev": None, "has_rd": False,
                         "op_margin_cv_ts": None,
                         "gp_margin_cv_ts": None},
         "alt": {"v2": {
             "score": 66.0, "iv": None, "gate": False,
             "comps": {"moat_proxies": 0.33},
             "moat_inputs": {"revenue": None, "capex_rev": None,
                             "rd_rev": None, "has_rd": False,
                             "op_margin_cv_ts": None,
                             "gp_margin_cv_ts": None}}}},
    ]


class TestShadowMoat(unittest.TestCase):
    def test_non_v2_scorer_reports_nothing(self):
        for sc in ("v1", "v3", "v1-no-quality", "dividend-owner", "bank"):
            v = {"id": "x", "scorer": sc, "sector_cap": None}
            self.assertIsNone(vp._shadow_moat(v, _rows(), []))

    def test_v2_reports_coverage_and_picks(self):
        v = {"id": "scorer-v2", "scorer": "v2", "sector_cap": None}
        sel = [{"sym": "AAA", "score": 72.0, "gate": True,
                "comps": {"moat_proxies": 0.81},
                "moat_inputs": {"revenue": 1e10, "capex_rev": 0.03,
                                "rd_rev": 0.12, "has_rd": True,
                                "op_margin_cv_ts": 0.1,
                                "gp_margin_cv_ts": 0.15}}]
        out = vp._shadow_moat(v, _rows(), sel)
        self.assertIsNotNone(out)
        cov = out["coverage"]
        # AAA has data, BBB missing -> coverage 1/2 on every key
        for k in ("revenue", "capex_rev", "rd_rev",
                  "op_margin_cv_ts", "gp_margin_cv_ts"):
            self.assertEqual(cov[k], {"n": 1, "n_total": 2}, k)
        self.assertNotIn("has_rd", cov)  # bool, no missing-data signal
        pick = out["picks"][0]
        self.assertEqual(pick["sym"], "AAA")
        self.assertAlmostEqual(pick["moat_proxies"], 0.81)
        self.assertAlmostEqual(pick["capex_rev"], 0.03)
        self.assertAlmostEqual(pick["rd_rev"], 0.12)
        self.assertTrue(pick["has_rd"])

    def test_variant_view_carries_moat_fields(self):
        rows = _rows()
        v2 = {"id": "scorer-v2", "scorer": "v2", "sector_cap": None}
        view = vp.variant_view(v2, rows)
        self.assertEqual(view[0]["comps"]["moat_proxies"], 0.81)
        self.assertEqual(view[0]["moat_inputs"]["capex_rev"], 0.03)
        self.assertIsNone(view[1]["moat_inputs"]["revenue"])
        # v1 view reads live fields
        v1 = {"id": "live", "scorer": "v1", "sector_cap": None}
        view1 = vp.variant_view(v1, rows)
        self.assertEqual(view1[0]["comps"], {"moat_proxies": 0.325})


if __name__ == "__main__":
    unittest.main()
