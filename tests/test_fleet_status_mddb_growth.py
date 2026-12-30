import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "fleet_status", REPO / "scripts" / "chaba" / "fleet-status.py")
fleet_status = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = fleet_status
spec.loader.exec_module(fleet_status)

GIB = 2 ** 30


def _snaps(days_bytes):
    """[(days_ago, {store: bytes})] -> jsonl text with 'at'/'m' keys."""
    now = datetime.now(fleet_status.ICT)
    lines = []
    for days_ago, m in days_bytes:
        at = (now - timedelta(days=days_ago)).isoformat()
        lines.append(json.dumps({"at": at, "m": m}))
    return "\n".join(lines) + "\n"


class TestMddbGrowthEpochs(unittest.TestCase):
    def _growth(self, text):
        with tempfile.NamedTemporaryFile(
                "w", suffix=".jsonl", delete=False) as fh:
            fh.write(text)
            path = fh.name
        old = fleet_status.VITALS_SNAP
        fleet_status.VITALS_SNAP = Path(path)
        try:
            return fleet_status.mddb_growth()
        finally:
            fleet_status.VITALS_SNAP = old
            Path(path).unlink()

    def test_compaction_drop_resets_epoch(self):
        # cms bloat -> compact -> small: only post-drop points count.
        # Without epoch split the pre-drop 50G point yields a bogus
        # +72G/wk slope (OPS-3753).
        text = _snaps([
            (8, {"cms": int(5.9 * GIB)}),
            (7, {"cms": int(6.5 * GIB)}),
            (6, {"cms": int(9.0 * GIB)}),
            (5, {"cms": int(27.9 * GIB)}),
            (4, {"cms": int(50.2 * GIB)}),
            (3, {"cms": int(5.2 * GIB)}),   # compaction drop (>50%)
            (2, {"cms": int(5.4 * GIB)}),
            (1, {"cms": int(5.5 * GIB)}),
            (0, {"cms": int(5.6 * GIB)}),
        ])
        g = self._growth(text)["cms"]
        # epoch = [5.2,5.4,5.5,5.6] -> ~+0.13G/day -> ~+0.9G/wk, nowhere
        # near the old false +72G/wk
        self.assertLess(g["week_gib"], 5.0)

    def test_lone_post_compaction_point_renders_size_only(self):
        text = _snaps([
            (5, {"cms": int(50.2 * GIB)}),
            (1, {"cms": int(5.2 * GIB)}),   # only point in new epoch
        ])
        self.assertNotIn("cms", self._growth(text))

    def test_normal_growth_still_measured(self):
        text = _snaps([
            (3, {"ops": int(10 * GIB)}),
            (2, {"ops": int(11 * GIB)}),
            (1, {"ops": int(12 * GIB)}),
            (0, {"ops": int(13 * GIB)}),
        ])
        g = self._growth(text)["ops"]
        self.assertGreater(g["week_gib"], 5.0)

    def test_small_decline_is_not_a_compaction(self):
        # 10->9G is a normal fluctuation, not an epoch break.
        text = _snaps([
            (3, {"ops": int(10 * GIB)}),
            (2, {"ops": int(9.5 * GIB)}),
            (1, {"ops": int(10.5 * GIB)}),
            (0, {"ops": int(11 * GIB)}),
        ])
        g = self._growth(text)["ops"]
        self.assertGreater(g["week_gib"], 0)


if __name__ == "__main__":
    unittest.main()
