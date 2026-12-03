#!/usr/bin/env python3
"""Summarize a chaba.card-evidence/v1 JSON artifact.

Usage:
  card-evidence-summary.py <evidence.json> [--format text|markdown|json]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def load(path: str) -> dict:
    return json.loads(Path(path).read_text())


def as_text(d: dict) -> str:
    checks = d.get("checks", [])
    ok = sum(1 for c in checks if c.get("ok"))
    lines = [
        f"[{d.get('status','unknown')}] {d.get('host')} {d.get('unit')} ({d.get('card_id','')})",
        f"classification={d.get('classification','unknown')} confidence={d.get('confidence','unknown')}",
        f"summary: {d.get('summary','')}",
        f"checks: {ok}/{len(checks)} ok",
    ]
    for c in checks:
        mark = "OK" if c.get("ok") else "FAIL"
        lines.append(f" - [{mark}] {c.get('id')}: {c.get('detail','')}")
    if d.get("next_green_run_required"):
        lines.append("next_green_run_required: true")
    if d.get("recommended_actions"):
        lines.append("recommended_actions: " + "; ".join(d["recommended_actions"]))
    return "\n".join(lines)


def as_markdown(d: dict) -> str:
    checks = d.get("checks", [])
    ok = sum(1 for c in checks if c.get("ok"))
    lines = [
        f"### Card evidence: `{d.get('unit','')}` on `{d.get('host','')}`",
        f"- **Status:** {d.get('status','unknown')}",
        f"- **Classification:** {d.get('classification','unknown')} ({d.get('confidence','unknown')} confidence)",
        f"- **Summary:** {d.get('summary','')}",
        f"- **Checks:** {ok}/{len(checks)} ok",
        "",
        "| Check | Result | Detail |",
        "|---|---|---|",
    ]
    for c in checks:
        mark = "ok" if c.get("ok") else "fail"
        detail = str(c.get("detail", "")).replace("|", "\\|").replace("\n", " ")
        lines.append(f"| `{c.get('id')}` | {mark} | {detail} |")
    if d.get("recommended_actions"):
        lines += ["", "**Recommended actions:**"]
        for a in d["recommended_actions"]:
            lines.append(f"- {a}")
    if d.get("next_green_run_required"):
        lines += ["", "_Next green run required before close._"]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    ap.add_argument("--post-comment", action="store_true",
                    help="Post markdown summary as board comment (uses board-cli)")
    ap.add_argument("--card-id", default=None, help="Override card id from artifact")
    ap.add_argument("--from", dest="frm", default="devin", help="Comment author (devin|ada|chaba|tony)")
    ap.add_argument("--board-cli", default=None, help="Path to board-cli.py")
    args = ap.parse_args()
    d = load(args.path)
    if args.format == "json":
        out = json.dumps(d, indent=2, ensure_ascii=False) + "\n"
        print(out, end="")
    elif args.format == "markdown":
        out = as_markdown(d)
        print(out)
    else:
        out = as_text(d)
        print(out)
    if args.post_comment:
        import subprocess
        card_id = args.card_id or d.get("card_id")
        if not card_id or card_id == "unknown":
            print("ERROR: --post-comment requires card_id in artifact or --card-id", file=sys.stderr)
            return 2
        board_cli = args.board_cli or str(Path(__file__).resolve().parents[1] / "board/board-cli.py")
        body = as_markdown(d)
        cmd = [sys.executable, board_cli, "comment", card_id, body, "--from", args.frm]
        r = subprocess.run(cmd, text=True, capture_output=True)
        if r.stdout:
            print(r.stdout, end="")
        if r.returncode != 0:
            if r.stderr:
                print(r.stderr, file=sys.stderr, end="")
            return r.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
