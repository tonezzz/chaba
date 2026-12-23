#!/usr/bin/env python3
"""DevJev T0 CLI skeleton. render + verify; no execution; no secrets.

  python3 devjev.py render BLOCK.json --params PARAMS.json --out OUTDIR
  python3 devjev.py verify BLOCK.json --params PARAMS.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from renderer import canon, render  # noqa: E402
from verifier import verify, verdict_json  # noqa: E402


def _load(p: str):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser(prog="devjev")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("render", "verify"):
        s = sub.add_parser(c)
        s.add_argument("block")
        s.add_argument("--params", default=None)
        if c == "render":
            s.add_argument("--out", default=None)
    a = ap.parse_args()

    block = _load(a.block)
    params = _load(a.params) if a.params else {}

    art, render_errors = render(block, params)
    verdict = verify(art, block)
    rejected = bool(render_errors) or (not verdict["ok"])

    if a.cmd == "render":
        out = Path(a.out) if a.out else None
        if out:
            out.mkdir(parents=True, exist_ok=True)
            (out / "pack.yml").write_text(art.pack_yml, encoding="utf-8")
            (out / "verdict.json").write_text(verdict_json(verdict) + "\n",
                                              encoding="utf-8")
            (out / "provenance.json").write_text(canon(art.provenance) + "\n",
                                                 encoding="utf-8")
        else:
            sys.stdout.write(art.pack_yml)
    print(verdict_json({
        "render_errors": render_errors,
        "verdict": verdict,
        "rejected": rejected,
        "out": str(a.out) if a.cmd == "render" and a.out else None,
    }), file=sys.stderr)
    return 1 if rejected else 0


if __name__ == "__main__":
    sys.exit(main())
