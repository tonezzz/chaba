#!/usr/bin/env python3
"""gold track CLI — ONE entry point for the gold-thb-usd lab + gold scripts.

Card trading-tracks-consolidation (OPS-3710). The gold-thb-usd-causality
experiment IS the gold lab (gold/XAU, USD/THB, SET context); its root
scripts plus every live/ and research/ script NOT claimed by the set
track's *set* name-pattern are indexed here, alongside scripts/trading/
gold/ ops wrappers::

    python3 scripts/trading/gold --list
    python3 scripts/trading/gold --status
    python3 scripts/trading/gold paper-trade --from 2026-11-01 --tag dryrun

Partition rule (documented, name-based): a script in the experiment
tree belongs to the set track iff its stem matches set_*, *_set_*, or
set50_*; everything else is gold-lab scope. Experiment scripts run with
the experiment root as cwd and prefer its .venv — same convention as
the systemd jobs. experiments/trading-strategy-eval/ is a separate tree
(OPS-3709) and is not indexed here.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "trading"))

import _trackcli  # noqa: E402

HERE = Path(__file__).resolve().parent
EXP = ROOT / "experiments" / "gold-thb-usd-causality"


def _is_set(name: str) -> bool:
    n = name.replace("-", "_")
    return (n.startswith("set_") or n.startswith("set50_")
            or "_set_" in n)


entries = _trackcli.scan_dir(HERE, cwd=ROOT)
# lab root scripts (analyze/collect/eval/walkforward/...) — all gold-lab
entries += [e for e in _trackcli.scan_glob(
    "experiments/gold-thb-usd-causality/*.py", cwd=EXP,
    venv=EXP / ".venv") if not _is_set(e[0])]
# live/ + research/ — everything not claimed by the set track
for sub in ("live", "research"):
    for p in sorted((EXP / sub).glob("*.py")) + sorted(
            (EXP / sub).glob("*.sh")):
        if p.is_file() and not _is_set(p.stem):
            entries.append((p.stem, p, EXP, EXP / ".venv"))

_trackcli.main(
    "gold",
    entries,
    "gold-thb-usd lab track — XAU/USD/THB/SET causality research, gold "
    "paper ledgers, live quotes/watchdogs/TG reports, lab root tools.",
)
