import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.devnest import devnest_report_feed as feed

REMOTE = "gdrive:ada-nest/devnest"


class SeenKeysTests(unittest.TestCase):
    def test_parses_seen_markers_only(self):
        with patch.object(
            feed, "rclone", return_value="a.seen\nb.json\nsub/c.seen\n"
        ) as rc:
            keys = feed.seen_keys(REMOTE)
        rc.assert_called_once_with("lsf", f"{REMOTE}/sources")
        self.assertEqual(keys, {"a", "sub/c"})

    def test_listing_failure_means_nothing_seen(self):
        with patch.object(feed, "rclone", side_effect=RuntimeError("down")):
            self.assertEqual(feed.seen_keys(REMOTE), set())


class ProduceTests(unittest.TestCase):
    def _produce(self, root: Path, listing: str):
        calls = []

        def fake_rc(*args, input_text=None):
            calls.append(args)
            if args[:2] == ("lsf", f"{REMOTE}/sources"):
                return listing
            return ""

        with patch.object(feed, "rclone", side_effect=fake_rc):
            result = feed.produce(
                [root], root, remote=REMOTE,
                max_age_s=3600, max_new=5,
            )
        return result, calls

    def test_one_listing_covers_all_candidates(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "report.md").write_text("durable report body")
            result, calls = self._produce(root, "")
        self.assertEqual(len(result["submitted"]), 1)
        lsf = [c for c in calls if c[0] == "lsf"]
        self.assertEqual(len(lsf), 1)
        self.assertEqual(lsf[0][1], f"{REMOTE}/sources")

    def test_seen_key_skips_without_extra_probes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path = root / "report.md"
            path.write_text("durable report body")
            key, _ = feed.make_task(path, root)
            result, calls = self._produce(root, f"{key}.seen\n")
        self.assertEqual(result["submitted"], [])
        self.assertEqual(result["skipped"], ["report.md:seen"])
        self.assertEqual(len([c for c in calls if c[0] == "lsf"]), 1)


if __name__ == "__main__":
    unittest.main()
