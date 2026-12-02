#!/usr/bin/env python3
"""Surgically remove YOLO-only blocks from managed Home Assistant YAML."""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import stat
import tempfile
from pathlib import Path


TARGETS = {
    "configuration.yaml": [
        ("rest_command.yolo_set_source", re.compile(
            r"^  yolo_set_source:\n(?:(?: {4,}.*|[ \t]*)(?:\n|$))*",
            re.MULTILINE)),
        ("REST YOLO detector sensors", re.compile(
            r"^  - resource: http://127\.0\.0\.1:8780/detect\n"
            r"(?:(?!^  - resource:).*\n)*",
            re.MULTILINE)),
    ],
    "input_selects.yaml": [
        ("input_select.yolo_camera_source", re.compile(
            r"^yolo_camera_source:\n"
            r"(?:(?!^[A-Za-z0-9_-]+:).*\n)*",
            re.MULTILINE)),
    ],
    "templates.yaml": [
        ("image.yolo_annotated", re.compile(
            r"^    - name: Yolo Annotated\n"
            r"(?:(?!^    - name:).*\n)*",
            re.MULTILINE)),
    ],
    "automations.yaml": [
        ("automation.coffee_corner_fan_follows_person", re.compile(
            r"^- alias: Coffee Corner fan follows person\n"
            r"(?:(?!^- ).*\n)*",
            re.MULTILINE)),
    ],
    "scripts.yaml": [
        ("script.yolo_cast", re.compile(
            r"^yolo_cast:\n(?:(?:[ \t].*|[ \t]*)(?:\n|$))*",
            re.MULTILINE)),
    ],
    "desktop-dashboard.yaml": [
        ("desktop-caster Yolo view", re.compile(
            r"^  - title: Yolo\n(?:(?!^  - title:).*\n)*",
            re.MULTILINE)),
    ],
}


def _planned_text(config_dir: Path) -> tuple[dict[Path, str], list[str]]:
    planned = {}
    labels = []
    for filename, blocks in TARGETS.items():
        path = config_dir / filename
        source = path.read_text(encoding="utf-8")
        result = source
        for label, pattern in blocks:
            matches = list(pattern.finditer(result))
            if len(matches) > 1:
                raise ValueError(
                    f"{path}: expected at most one {label} block, "
                    f"found {len(matches)}")
            if matches:
                result = pattern.sub("", result, count=1)
                labels.append(f"{filename}:{label}")
        planned[path] = result
    return planned, labels


def _verify_absent(config_dir: Path) -> list[str]:
    found = []
    for filename, blocks in TARGETS.items():
        path = config_dir / filename
        source = path.read_text(encoding="utf-8")
        for label, pattern in blocks:
            if pattern.search(source):
                found.append(f"{filename}:{label}")
    if found:
        raise ValueError("YOLO config blocks remain: " + ", ".join(found))
    return [filename for filename in TARGETS]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_atomic(path: Path, text: str) -> None:
    mode = stat.S_IMODE(path.stat().st_mode)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.retire-", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true",
                      help="validate exact targets and print the removal plan")
    mode.add_argument("--apply", action="store_true",
                      help="remove targets after verifying exact backups")
    mode.add_argument("--verify", action="store_true",
                      help="verify every target block is absent")
    parser.add_argument(
        "--config-dir", type=Path,
        default=Path("/home/tony/.config/home-assistant"))
    parser.add_argument("--backup-dir", type=Path,
                        help="required with --apply; must contain exact backups")
    args = parser.parse_args()

    try:
        if args.verify:
            filenames = _verify_absent(args.config_dir)
            print("verified absent: " + ", ".join(filenames))
            return 0

        planned, labels = _planned_text(args.config_dir)
        if args.check:
            if labels:
                print("would remove:")
                for label in labels:
                    print(f"- {label}")
            else:
                print("all YOLO config blocks are already absent")
            return 0

        if not args.backup_dir:
            raise ValueError("--apply requires --backup-dir")
        for path in planned:
            backup = args.backup_dir / path.name
            if not backup.is_file() or _sha256(backup) != _sha256(path):
                raise ValueError(
                    f"backup missing or does not match current file: {backup}")
        for path, text in planned.items():
            if path.read_text(encoding="utf-8") != text:
                _write_atomic(path, text)
        print("removed: " + (", ".join(labels) if labels else "none; already absent"))
        return 0
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
