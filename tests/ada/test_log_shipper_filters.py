"""Unit tests for log-shipper's keyword self-match fix.

Card log-shipper-unit-description-keyword-selfmatch: journald lifecycle
MESSAGEs embed the unit name and its Description= text
("Finished rika-wx-alert.service - RK600 weather alert poll (60s) ..."),
so keywords in the description made every Started/Finished/Consumed
line of keyword-named units shippable. classify() must score keywords
against a stripped signal body while genuine failure lines from the
same units keep shipping.
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ship = load("log_shipper_classify_under_test", "scripts/ada/log-shipper.py")


class TestLifecycleKeywordSelfMatch(unittest.TestCase):
    """Lifecycle bookkeeping of keyword-named units must not ship."""

    def test_finished_keyword_unit_dropped(self):
        self.assertIsNone(ship.classify(
            "Finished rika-wx-alert.service - RK600 weather alert poll "
            "(60s) (job:rika-wx-alert, rendered from ssot.jobs.yml — do "
            "not edit)."))

    def test_starting_keyword_unit_dropped(self):
        self.assertIsNone(ship.classify(
            "Starting timer-sentinel.service - Timer sentinel — fires "
            "timer-alert-* cards (job:timer-sentinel, rendered from "
            "ssot.jobs.yml — do not edit)..."))

    def test_finished_no_description_still_dropped(self):
        # Units without Description= emit "Finished x.service." with no
        # trailer — the keyword lives in the unit name alone.
        self.assertIsNone(ship.classify("Finished rika-wx-alert.service."))

    def test_consumed_keyword_unit_dropped(self):
        self.assertIsNone(ship.classify(
            "rika-wx-alert.service: Consumed 1.003s CPU time, 11.4M "
            "memory peak, 0B memory swap peak."))

    def test_unit_prefix_without_keyword_tail_dropped(self):
        # "watchdog" in the unit name is not itself a KINDS keyword, but
        # the prefix strip must not invent signal either way.
        self.assertIsNone(ship.classify(
            "board-api-watchdog.service: Consumed 1.011s CPU time, "
            "12.0M memory peak, 0B memory swap peak."))

    def test_deactivated_dropped(self):
        self.assertIsNone(ship.classify(
            "rika-wx-alert.service: Deactivated successfully."))


class TestFailuresStillShip(unittest.TestCase):
    """Genuine failure lines from the same units must keep shipping."""

    def test_failed_to_start_keyword_unit(self):
        self.assertEqual("failed", ship.classify(
            "Failed to start trade-api.service - Trade API — uvicorn "
            "src.legacy_api:app on 127.0.0.1:9002."))

    def test_failed_with_result_keyword_unit(self):
        self.assertEqual("failed", ship.classify(
            "rika-wx-alert.service: Failed with result 'exit-code'."))

    def test_failed_to_start_keyword_named_unit(self):
        # keyword lives in the unit name AND description — body still
        # carries "Failed to start"
        self.assertEqual("failed", ship.classify(
            "Failed to start mddb-cms-wedge-watchdog.service - wedge "
            "watchdog alert + gated auto-restart."))

    def test_main_process_exited_code_killed_kept(self):
        # code=killed is the unit-level OOM/signal record — not dropped
        self.assertIsNotNone(ship.classify(
            "rika-wx-alert.service: Main process exited, code=killed, "
            "status=9/KILL"))


class TestAppLinesUnaffected(unittest.TestCase):
    """Real application output is not lifecycle bookkeeping."""

    def test_app_error_still_ships(self):
        self.assertEqual("error", ship.classify(
            "trade-api: upstream alert feed returned 503"))

    def test_app_line_starting_with_verb_not_stripped(self):
        # "Started" + non-unit token must NOT be treated as a lifecycle
        # trailer — the line still ships (restart kind wins first-match,
        # pre-existing KINDS ordering).
        self.assertEqual("restart", ship.classify(
            "Started processing batch - alert threshold exceeded"))

    def test_started_unit_keeps_restart_kind(self):
        # Started/Stopped are the restart-kind signal — lifecycle strip
        # removes only the description, not the bookkeeping verb+unit.
        self.assertEqual("restart", ship.classify(
            "Started rika-wx-alert.service - RK600 weather alert poll."))


class TestNewDropSignatures(unittest.TestCase):
    def test_aer_correctable_dropped(self):
        self.assertIsNone(ship.classify(
            "pcieport 0000:00:1c.0: AER: Correctable error message "
            "received from 0000:01:00.0"))

    def test_pcie_bus_error_correctable_dropped(self):
        self.assertIsNone(ship.classify(
            "pcieport 0000:00:1c.0: PCIe Bus Error: severity=Correctable, "
            "type=Physical Layer, (Receiver ID)"))

    def test_aer_uncorrectable_still_ships(self):
        self.assertIsNotNone(ship.classify(
            "pcieport 0000:00:1c.0: AER: Uncorrectable (Non-Fatal) "
            "error received"))

    def test_tailscaled_conntrack_timeout_dropped(self):
        self.assertIsNone(ship.classify(
            "open-conn-track: timeout opening (TCP 100.102.134.91:40846 "
            "=> 100.77.76.112:22) to node [+DKlu]; online=no"))


if __name__ == "__main__":
    unittest.main()
