"""Unit tests for set_buyback_paper.py buyback-watch live stream integration."""
from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "experiments" / "gold-thb-usd-causality" / "live" / "set_buyback_paper.py"

spec = importlib.util.spec_from_file_location("set_buyback_paper", SCRIPT)
sbp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sbp)


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")


class TestSetBuybackPaperWatchIntegration(unittest.TestCase):
    def test_normalize_watch_event_filters_and_anchors(self) -> None:
        same = sbp.normalize_watch_event({
            "type": "buyback",
            "ticker": "ptt",
            "event_date": "2027-01-05",
            "anchor": "same",
            "title": "โครงการซื้อหุ้นคืน",
        })
        self.assertIsNotNone(same)
        self.assertEqual(same["entity"], "PTT")
        self.assertEqual(same["ann_date"], "2027-01-05")
        self.assertEqual(same["source"], "buyback-watch")
        self.assertEqual(same["meta"]["filed_at"], "2027-01-05T09:00:00+07:00")

        nxt = sbp.normalize_watch_event({
            "type": "buyback",
            "ticker": "SCB",
            "event_date": "2027-01-05",
            "anchor": "next",
            "title": "ซื้อหุ้นคืนหลังปิดตลาด",
        })
        self.assertIsNotNone(nxt)
        self.assertEqual(nxt["meta"]["filed_at"], "2027-01-05T17:00:00+07:00")

        # Non-buyback types ignored
        self.assertIsNone(sbp.normalize_watch_event({
            "type": "rights",
            "ticker": "PTT",
            "event_date": "2027-01-05",
        }))
        # Missing ticker/date ignored
        self.assertIsNone(sbp.normalize_watch_event({"type": "buyback", "event_date": "2027-01-05"}))
        self.assertIsNone(sbp.normalize_watch_event({"type": "buyback", "ticker": "PTT"}))
        self.assertIsNone(sbp.normalize_watch_event({"type": "buyback", "ticker": "PTT", "event_date": "bad-date"}))

    def test_load_and_dedup_merges_and_skips_missing_watch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base_p = root / "base.jsonl"
            live_p = root / "live.jsonl"
            watch_p = root / "watch.jsonl"
            missing_p = root / "missing_watch.jsonl"

            _write_jsonl(base_p, [
                {"class": "buyback", "entity": "AAA", "ann_date": "2027-01-05", "meta": {"filed_at": "2027-01-05T09:00:00+07:00"}},
            ])
            _write_jsonl(live_p, [
                {"class": "buyback", "entity": "BBB", "ann_date": "2027-01-10", "meta": {"filed_at": "2027-01-10T10:30:00+07:00"}},
            ])

            # Missing watch file silently skipped
            ev_no_watch, n_watch0 = sbp.load_and_dedup_events(base_p, live_p, watch_path=missing_p)
            self.assertEqual(n_watch0, 0)
            self.assertEqual([(e["entity"], e["ann_date"]) for e in ev_no_watch], [("AAA", "2027-01-05"), ("BBB", "2027-01-10")])

            # Present watch file: one rights (ignored), one AAA dup (<30d -> dropped), one AAA (>=30d -> kept), one CCC (kept)
            _write_jsonl(watch_p, [
                {"type": "rights", "ticker": "DDD", "event_date": "2027-01-06", "anchor": "same"},
                {"type": "buyback", "ticker": "AAA", "event_date": "2027-01-20", "anchor": "same"},
                {"type": "buyback", "ticker": "AAA", "event_date": "2027-02-10", "anchor": "next"},
                {"type": "buyback", "ticker": "CCC", "event_date": "2027-01-12", "anchor": "next"},
            ])
            ev_merged, n_watch = sbp.load_and_dedup_events(base_p, live_p, watch_path=watch_p)
            self.assertEqual(n_watch, 3)
            self.assertEqual(
                [(e["entity"], e["ann_date"]) for e in ev_merged],
                [
                    ("AAA", "2027-01-05"),
                    ("AAA", "2027-02-10"),
                    ("BBB", "2027-01-10"),
                    ("CCC", "2027-01-12"),
                ],
            )

    def test_determine_t0_maps_watch_anchor(self) -> None:
        dates = pd.DatetimeIndex(["2027-01-04", "2027-01-05", "2027-01-06"])
        same_ev = sbp.normalize_watch_event({"type": "buyback", "ticker": "AAA", "event_date": "2027-01-05", "anchor": "same"})
        next_ev = sbp.normalize_watch_event({"type": "buyback", "ticker": "AAA", "event_date": "2027-01-05", "anchor": "next"})

        self.assertEqual(sbp.determine_t0_and_e1(same_ev, dates), (1, "tr_open", 1))
        self.assertEqual(sbp.determine_t0_and_e1(next_ev, dates), (2, "tr_open", 2))


if __name__ == "__main__":
    unittest.main()
