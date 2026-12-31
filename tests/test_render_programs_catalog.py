import contextlib
import datetime as dt
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import yaml


def _load_module():
    script = Path(__file__).resolve().parents[1] / "scripts/render-programs-catalog.py"
    spec = importlib.util.spec_from_file_location("render_programs_catalog", script)
    module = importlib.util.module_from_spec(spec)
    sys.modules["render_programs_catalog"] = module
    spec.loader.exec_module(module)
    return module


def _write_card(directory: Path, card: dict) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{card['id']}.yml").write_text(
        yaml.safe_dump(card, sort_keys=False)
    )


class TestRenderProgramsCatalog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load_module()

    def _build_fixture(self, root: Path):
        registry = root / "ssot.programs.yml"
        cards_dir = root / "cards"
        archive_dir = cards_dir / "archive"
        out_dir = root / "generated"

        registry.write_text(yaml.safe_dump({
            "config": {"last_updated": "2026-12-31"},
            "programs": {
                "alpha": {
                    "status": "active",
                    "owner": "tony",
                    "epic": "alpha-epic",
                },
                "beta-empty": {
                    "status": "planned",
                    "owner": "ada",
                    "epic_exempt": True,
                },
                "gamma-old": {
                    "status": "active",
                    "owner": "tony",
                    "epic": "gamma-epic",
                },
            },
        }, sort_keys=False))

        # Live cards
        _write_card(cards_dir, {
            "id": "alpha-epic",
            "title": "Alpha epic",
            "column": "doing",
            "program": "alpha",
            "updated": "2026-12-30 10:00",
            "action": {"repo": "chaba"},
            "comms": [{"at": "2026-12-31 09:15", "from": "tony", "text": "go"}],
            "requests": [
                {"id": "r1", "ask": "q1", "status": "open", "at": "2026-12-20 08:00"},
                {"id": "r2", "ask": "q2", "status": "answered", "at": "2026-12-10 08:00"},
                {"id": "r3", "ask": "q3", "status": "closed", "at": "2026-12-11 08:00"},
            ],
        })
        _write_card(cards_dir, {
            "id": "alpha-task-2",
            "title": "Alpha review task",
            "column": "review",
            "program": "alpha",
            "updated": "2026-12-29",
            "action": {"target_host": "idc03"},
        })
        _write_card(cards_dir, {
            "id": "gamma-stale-card",
            "title": "Gamma old card",
            "column": "backlog",
            "program": "gamma-old",
            "updated": "2026-11-01 12:00",
            "action": {"repo": "ada-voice"},
        })
        _write_card(cards_dir, {
            "id": "timer-untagged-1",
            "title": "Untagged timer alert",
            "column": "backlog",
            "updated": "2026-12-31 08:00",
            "requests": [{"id": "ru1", "ask": "q", "status": "open", "at": "2026-12-30"}],
        })
        _write_card(cards_dir, {
            "id": "misc-untagged-2",
            "title": "Untagged lab card",
            "column": "lab",
            "updated": "2026-12-28",
        })

        # Archived card (excluded unless --include-archive; gamma-epic archived as done)
        _write_card(archive_dir, {
            "id": "gamma-epic",
            "title": "Gamma epic",
            "column": "done",
            "program": "gamma-old",
            "updated": "2026-10-15",
        })

        return registry, cards_dir, archive_dir, out_dir

    def test_rollups_flags_untagged_and_archive_opt_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            reg, cards_dir, arch_dir, out_dir = self._build_fixture(root)
            now = dt.datetime(2026, 12, 31, 12, 0, 0)

            cat = self.mod.build_catalog(
                registry_path=reg,
                cards_dir=cards_dir,
                cards_archive=arch_dir,
                include_archive=False,
                now=now,
            )

            self.assertEqual(cat["totals"], {
                "live_cards": 5,
                "cards_with_program": 3,
                "untagged": 2,
            })
            self.assertEqual(cat["uncataloged"]["count"], 2)
            self.assertEqual(cat["uncataloged"]["cards"], {
                "backlog": 1, "doing": 0, "review": 0, "done": 0, "lab": 1,
            })
            self.assertEqual(cat["uncataloged"]["open_requests"], 1)

            alpha = cat["programs"]["alpha"]
            self.assertEqual(alpha["status"], "active")
            self.assertEqual(alpha["owner"], "tony")
            self.assertEqual(alpha["epic"], {
                "id": "alpha-epic", "column": "doing", "status": "doing",
            })
            self.assertEqual(alpha["cards"], {
                "backlog": 0, "doing": 1, "review": 1, "done": 0, "lab": 0,
            })
            self.assertEqual(alpha["open_requests"], 1)
            self.assertEqual(alpha["last_activity"], "2026-12-31T09:15:00")
            self.assertEqual(alpha["repos"], ["chaba", "idc03"])
            self.assertEqual(alpha["flags"], ["request_aging"])

            beta = cat["programs"]["beta-empty"]
            self.assertIsNone(beta["epic"])
            self.assertTrue(beta["epic_exempt"])
            self.assertIsNone(beta["last_activity"])
            self.assertEqual(beta["flags"], ["no_cards"])

            gamma = cat["programs"]["gamma-old"]
            self.assertEqual(gamma["epic"], {
                "id": "gamma-epic", "column": "done", "status": "archived",
            })
            self.assertEqual(gamma["flags"], ["epic_done_program_active", "stale"])

            # --include-archive counts archived cards too
            cat_arch = self.mod.build_catalog(
                registry_path=reg,
                cards_dir=cards_dir,
                cards_archive=arch_dir,
                include_archive=True,
                now=now,
            )
            self.assertEqual(cat_arch["totals"]["live_cards"], 6)
            self.assertEqual(cat_arch["programs"]["gamma-old"]["cards"]["done"], 1)

    def test_determinism_cli_flags_and_freshness_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            reg, cards_dir, arch_dir, out_dir = self._build_fixture(root)

            with mock.patch.object(self.mod, "REGISTRY", reg), \
                    mock.patch.object(self.mod, "CARDS_DIR", cards_dir), \
                    mock.patch.object(self.mod, "CARDS_ARCHIVE", arch_dir):
                # 1. Write via CLI (--quiet)
                with mock.patch.object(
                    sys, "argv",
                    ["render-programs-catalog.py", "--out", str(out_dir),
                     "--quiet", "--now", "2026-12-31T12:00:00"],
                ):
                    rc = self.mod.main()
                self.assertEqual(rc, 0)
                out_file = out_dir / "programs.yml"
                first_bytes = out_file.read_text()
                self.assertIn("generated: true  # DO NOT EDIT — rendered by scripts/render-programs-catalog.py", first_bytes)

                # 2. Re-run must be byte-for-byte identical
                with mock.patch.object(
                    sys, "argv",
                    ["render-programs-catalog.py", "--out", str(out_dir),
                     "--quiet", "--now", "2026-12-31T12:00:00"],
                ):
                    rc = self.mod.main()
                self.assertEqual(rc, 0)
                self.assertEqual(out_file.read_text(), first_bytes)

                # 3. --check passes on fresh file
                buf = io.StringIO()
                with mock.patch.object(
                    sys, "argv",
                    ["render-programs-catalog.py", "--out", str(out_dir),
                     "--check", "--now", "2026-12-31T12:00:00"],
                ), contextlib.redirect_stdout(buf):
                    rc = self.mod.main()
                self.assertEqual(rc, 0)
                self.assertIn("OK:", buf.getvalue())

                # 4. --check fails on drifted file
                out_file.write_text(first_bytes + "\n# drifted\n")
                err_buf = io.StringIO()
                with mock.patch.object(
                    sys, "argv",
                    ["render-programs-catalog.py", "--out", str(out_dir),
                     "--check", "--now", "2026-12-31T12:00:00"],
                ), contextlib.redirect_stderr(err_buf):
                    rc = self.mod.main()
                self.assertEqual(rc, 1)
                self.assertIn("DRIFT:", err_buf.getvalue())

                # 5. --json prints valid JSON without touching file
                json_buf = io.StringIO()
                with mock.patch.object(
                    sys, "argv",
                    ["render-programs-catalog.py", "--json",
                     "--now", "2026-12-31T12:00:00"],
                ), contextlib.redirect_stdout(json_buf):
                    rc = self.mod.main()
                self.assertEqual(rc, 0)
                parsed = json.loads(json_buf.getvalue())
                self.assertEqual(parsed["totals"]["live_cards"], 5)


if __name__ == "__main__":
    unittest.main()
