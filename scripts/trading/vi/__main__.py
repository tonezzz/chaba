#!/usr/bin/env python3
"""vi-quant track CLI — ONE entry point over scripts/trading/vi/.

Card trading-tracks-consolidation (OPS-3710). Every vi-* script lives in
this directory; this __main__ turns the directory itself into the track's
single CLI::

    python3 scripts/trading/vi --list
    python3 scripts/trading/vi --status
    python3 scripts/trading/vi vi-paper status
    python3 scripts/trading/vi vi-score --thai 40 --us 40

Subcommand = file stem (unambiguous suffixes resolve, e.g. ``score`` ->
``vi-score``). .sh commit wrappers are dispatchable too. Dispatch is
in-place via scripts/trading/_trackcli.py — nothing is copied; jobs keep
their direct ExecStart paths. ``--status`` goes through trading_core's
registry loader.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "trading"))

import _trackcli  # noqa: E402

HERE = Path(__file__).resolve().parent

entries = _trackcli.scan_dir(HERE, cwd=ROOT)

_trackcli.main(
    "vi-quant",
    entries,
    "VI-quant track — SET/US valuation scoring, paper ledgers, eval "
    "scoreboards, verdicts (scripts/trading/vi/).",
)
