#!/usr/bin/env python3
"""set-research track CLI — ONE entry point for SET strategy/research scripts.

Card trading-tracks-consolidation (OPS-3710). The track's scripts live in
three places; this __main__ indexes them all and dispatches in place
(scripts/trading/_trackcli.py) — nothing is copied::

    python3 scripts/trading/set --list
    python3 scripts/trading/set --status
    python3 scripts/trading/set set-paper-trade --tag dryrun
    python3 scripts/trading/set set-anomaly-scan

Sources:
  - scripts/trading/set/                    ops wrappers + settrade sync
  - experiments/gold-thb-usd-causality/{live,research}/  every script
    whose stem marks it SET-scoped (set_*, *_set_*, set50_*)
  - scripts/{lab,ops}/settrade_*            aihub/email ingest clients
  - experiments/fdi-sector-impact set_*     SET flow/margin research

Experiment scripts run with the experiment root as cwd and prefer its
.venv — same convention as the systemd jobs. Shared non-SET lab scripts
in the same experiment dirs are indexed by the gold CLI.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "trading"))

import _trackcli  # noqa: E402

HERE = Path(__file__).resolve().parent
EXP = ROOT / "experiments" / "gold-thb-usd-causality"
FDI = ROOT / "experiments" / "fdi-sector-impact"

entries = []
entries += _trackcli.scan_dir(HERE, cwd=ROOT)
for sub in ("live", "research"):
    for pat in ("set_*.py", "*_set_*.py", "set50_*.py", "set50_*.sh",
                "set_*.sh"):
        entries += _trackcli.scan_glob(
            f"experiments/gold-thb-usd-causality/{sub}/{pat}",
            cwd=EXP, venv=EXP / ".venv")
for pat in ("set_*.py", "*_set_*.py"):
    entries += _trackcli.scan_glob(
        f"experiments/fdi-sector-impact/**/{pat}", cwd=FDI,
        venv=FDI / ".venv")
entries += _trackcli.scan_glob("scripts/lab/settrade_*.py", cwd=ROOT)
entries += _trackcli.scan_glob("scripts/ops/settrade-*.py", cwd=ROOT)

_trackcli.main(
    "set-research",
    entries,
    "SET-research track — SET paper ledgers, anomaly/dist-climax/pump "
    "scans, factor/sector/lowvol/buyback/52wh-high screens, settrade "
    "ingest (aihub portfolio, email sync, ops monitors).",
)
