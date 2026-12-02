from __future__ import annotations

import importlib.util
import io
import sys
import unittest
from pathlib import Path

from PIL import Image

REPO = Path(__file__).resolve().parents[2]
SCRIPT_DIR = REPO / "scripts/cam-wall"
sys.path.insert(0, str(SCRIPT_DIR))
SPEC = importlib.util.spec_from_file_location(
    "cam_wall_pull", SCRIPT_DIR / "cam-wall-pull.py")
cam_wall_pull = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(cam_wall_pull)


class RetiredYoloEffectsTest(unittest.TestCase):
    def test_merge_settings_strips_yolo_but_keeps_thumbnail_effects(self):
        merged = cam_wall_pull.merge_settings(
            {"cams": [], "effects": []},
            {"effects": ["yolo:person@0.35", "grid"], "thumb_w": 480},
        )
        self.assertEqual(merged["effects"], ["grid", "thumb_w:480"])

    def test_direct_yolo_effect_is_ignored_without_loading_model(self):
        image = Image.new("RGB", (16, 16), (10, 20, 30))
        encoded = io.BytesIO()
        image.save(encoded, "JPEG")

        output, detections = cam_wall_pull.apply_effects(
            encoded.getvalue(), ["yolo:person@0.35"])

        self.assertTrue(output.startswith(b"\xff\xd8"))
        self.assertEqual(detections, [])
        self.assertFalse(hasattr(cam_wall_pull, "_yolo_session"))


if __name__ == "__main__":
    unittest.main()
