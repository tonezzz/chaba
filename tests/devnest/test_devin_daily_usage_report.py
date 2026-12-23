"""Tests for scripts/devnest/devin_daily_usage_report.py.

Pure functions only: AI Hub dump parsing/selection and the manual-vs-dump
quota merge. No ssh, no host state.
"""
from __future__ import annotations

import unittest

from scripts.devnest import devin_daily_usage_report as report

SAMPLE_TEXT = (
    "Usage & limits Overview Usage history Daily quota 47% used Resets in 3 hours "
    "Weekly quota 12% used Resets in 2 days On-demand usage Your on-demand usage "
    "$6.97 Remaining balance $3.55 Message usage limit Maximum on-demand usage ..."
)

DUMP = {
    "dump": "2026-12-18T07-43-02-506Z_devin_usage.json",
    "received_at": "2026-12-18T07:43:02.506Z",
    "daily_quota_used_pct": 47.0,
    "weekly_quota_used_pct": 12.0,
    "on_demand_usage_usd": 6.97,
    "remaining_balance_usd": 3.55,
}


class ParseUsageTextTests(unittest.TestCase):
    def test_parses_all_four_meters(self):
        self.assertEqual(report.parse_devin_usage_text(SAMPLE_TEXT), {
            "daily_quota_used_pct": 47.0,
            "weekly_quota_used_pct": 12.0,
            "on_demand_usage_usd": 6.97,
            "remaining_balance_usd": 3.55,
        })

    def test_no_meters_or_empty_text_is_empty(self):
        self.assertEqual(report.parse_devin_usage_text(""), {})
        self.assertEqual(report.parse_devin_usage_text("sign in to continue"), {})

    def test_accepts_decimal_percentages(self):
        self.assertEqual(
            report.parse_devin_usage_text("Daily quota 4.5% used"),
            {"daily_quota_used_pct": 4.5})


class PickNewestDumpTests(unittest.TestCase):
    def test_filters_to_devin_or_usage_and_sorts_by_received_at(self):
        dumps = [
            ("/d/2026-12-18T09-00-00-000Z_gemini.json",
             {"url": "https://aistudio.google.com/", "title": "gemini_rate_limits",
              "receivedAt": "2026-12-18T09:00:00Z"}),
            ("/d/2026-12-18T03-00-00-000Z_devin_usage.json",
             {"url": "https://app.devin.ai/settings/usage", "title": "devin_usage",
              "receivedAt": "2026-12-18T03:33:17Z"}),
            ("/d/2026-12-18T07-00-00-000Z_devin_usage.json",
             {"url": "https://app.devin.ai/settings/usage", "title": "devin_usage",
              "receivedAt": "2026-12-18T07:43:02Z"}),
        ]
        path, _ = report.pick_newest_dump(dumps)
        self.assertEqual(path, "/d/2026-12-18T07-00-00-000Z_devin_usage.json")

    def test_filename_time_is_the_fallback(self):
        dumps = [
            ("/d/2026-12-17T01-00-00-000Z_devin_usage.json",
             {"url": "https://app.devin.ai/settings/usage"}),
            ("/d/2026-12-18T01-00-00-000Z_devin_usage.json",
             {"url": "https://app.devin.ai/settings/usage"}),
        ]
        path, _ = report.pick_newest_dump(dumps)
        self.assertEqual(path, "/d/2026-12-18T01-00-00-000Z_devin_usage.json")

    def test_none_without_a_matching_dump(self):
        self.assertIsNone(report.pick_newest_dump(
            [("/d/x.json", {"url": "https://example.com", "title": "x"})]))


class ParseAihubStreamTests(unittest.TestCase):
    def test_splits_nul_terminated_records_and_skips_bad_json(self):
        stream = (
            '===DUMP a_devin_usage.json\n{"url": "u", "text": "t"}\0'
            '===DUMP b_broken.json\nnot json\0'
            '===DUMP c_devin_usage.json\n{"url": "u2"}\0'
        )
        self.assertEqual(report.parse_aihub_stream(stream), [
            ("a_devin_usage.json", {"url": "u", "text": "t"}),
            ("c_devin_usage.json", {"url": "u2"}),
        ])


class MergeQuotaTests(unittest.TestCase):
    def test_dump_fills_the_quota_section(self):
        q = report.merge_quota(None, None, DUMP)
        self.assertEqual(q["remaining_pct"], 53.0)
        self.assertEqual(q["daily_quota_used_pct"], 47.0)
        self.assertEqual(q["weekly_quota_used_pct"], 12.0)
        self.assertEqual(q["on_demand_usage_usd"], 6.97)
        self.assertEqual(q["remaining_balance_usd"], 3.55)
        self.assertIn("2026-12-18T07-43-02-506Z_devin_usage.json", q["source"])

    def test_explicit_remaining_pct_wins_over_the_dump(self):
        q = report.merge_quota(4.0, 1.0, DUMP)
        self.assertEqual(q["remaining_pct"], 4.0)
        self.assertEqual(q["start_used_pct"], 1.0)
        self.assertIn("--remaining-pct", q["source"])

    def test_no_dump_keeps_manual_or_not_supplied(self):
        self.assertEqual(report.merge_quota(4.0, None, None)["source"], "manual")
        q = report.merge_quota(None, None, None)
        self.assertEqual(q["source"], "not supplied")
        self.assertIsNone(q["remaining_pct"])


class MarkdownQuotaTests(unittest.TestCase):
    @staticmethod
    def _report(quota):
        return {
            "generated_at": "2026-12-18T07:00:00+00:00",
            "quota": quota,
            "local": {"sessions": 0, "prompt": 0, "cached": 0, "completion": 0,
                      "models": [], "rows": []},
            "local_cli": {"sessions": 0, "num_tokens": 0, "rows": []},
            "model_audit": [],
            "cloud": [],
            "cost_note": "n/a",
        }

    def test_quota_section_renders_dump_values(self):
        md = report.markdown(self._report(report.merge_quota(None, None, DUMP)))
        self.assertIn("- Daily used now: 47%", md)
        self.assertIn("- Weekly used: 12%", md)
        self.assertIn("- On-demand usage: $6.97", md)
        self.assertIn("- Remaining on-demand balance: $3.55", md)
        self.assertIn("ai-hub dump", md)

    def test_quota_section_keeps_not_supplied_text(self):
        md = report.markdown(self._report(report.merge_quota(None, None, None)))
        self.assertIn("Daily remaining: not supplied", md)
        self.assertIn("not machine-readable on Pro", md)


if __name__ == "__main__":
    unittest.main()
