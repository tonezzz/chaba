from __future__ import annotations

import importlib.util
import shutil
import tempfile
import unittest
from pathlib import Path

SCRIPT = (Path(__file__).resolve().parents[1]
          / "scripts/home-assistant/retire-yolo-config.py")
SPEC = importlib.util.spec_from_file_location("retire_yolo_config", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


FIXTURES = {
    "configuration.yaml": """rest_command:
  keep_this:
    url: http://localhost/keep
  yolo_set_source:
    url: http://127.0.0.1:8780/set-source?src=x
    method: get
rest:
  - resource: http://127.0.0.1:8780/detect
    scan_interval: 5
    sensor:
      - name: YOLO Person Count
  - resource: http://localhost/other
    scan_interval: 60
""",
    "input_selects.yaml": """tv_cast_target:
  name: TV target
yolo_camera_source:
  name: YOLO Camera Source
  options: [ip_cam_65_low]
tv_mode:
  name: TV mode
""",
    "templates.yaml": """- image:
    - name: Yolo Annotated
      unique_id: yolo_annotated
      url: http://127.0.0.1:8780/image
    - name: Workspace 1
      unique_id: workspace_1
      url: http://localhost/workspace
""",
    "automations.yaml": """- alias: Coffee Corner fan follows person
  id: coffee_corner_fan_person
  trigger:
  - platform: state
    entity_id: binary_sensor.coffee_corner_person
  action:
  - service: switch.turn_on
- alias: Keep this automation
  id: keep_this
  trigger: []
  action: []
""",
    "scripts.yaml": """keep_this:
  alias: Keep this
  sequence: []
yolo_cast:
  alias: Cast YOLO to TV
  sequence:
  - action: rest_command.yolo_set_source
tv_ok:
  alias: TV OK
  sequence: []
""",
    "desktop-dashboard.yaml": """views:
  - title: Home
    cards: []
  - title: Yolo
    path: yolo
    cards:
      - entity: image.yolo_annotated
  - title: Cameras
    cards: []
""",
}


class RetireYoloHaConfigTest(unittest.TestCase):
    def _fixture_dir(self, root: Path) -> Path:
        config = root / "config"
        config.mkdir()
        for filename, text in FIXTURES.items():
            (config / filename).write_text(text, encoding="utf-8")
        return config

    def test_removes_only_yolo_blocks_and_preserves_other_yaml(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config = self._fixture_dir(root)
            backup = root / "backup"
            backup.mkdir()
            for filename in FIXTURES:
                shutil.copy2(config / filename, backup / filename)

            planned, labels = MODULE._planned_text(config)
            self.assertEqual(len(labels), 7)
            for path, text in planned.items():
                MODULE._write_atomic(path, text)

            MODULE._verify_absent(config)
            self.assertIn("keep_this:", (config / "configuration.yaml").read_text())
            self.assertIn("Workspace 1", (config / "templates.yaml").read_text())
            self.assertIn("Keep this automation",
                          (config / "automations.yaml").read_text())
            self.assertIn("tv_ok:", (config / "scripts.yaml").read_text())
            self.assertIn("title: Cameras",
                          (config / "desktop-dashboard.yaml").read_text())
            planned_again, labels_again = MODULE._planned_text(config)
            self.assertEqual(labels_again, [])
            self.assertTrue(all(path.read_text(encoding="utf-8") == text
                                for path, text in planned_again.items()))

    def test_duplicate_target_fails_before_any_file_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            config = self._fixture_dir(Path(temp))
            path = config / "configuration.yaml"
            original = path.read_text()
            path.write_text(original + "\n  yolo_set_source:\n    url: http://bad\n")

            with self.assertRaisesRegex(ValueError, "found 2"):
                MODULE._planned_text(config)
            self.assertIn("http://bad", path.read_text())


if __name__ == "__main__":
    unittest.main()
