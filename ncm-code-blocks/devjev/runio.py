"""Run-directory convention: runs are immutable.

Every run writes to its own directory; an existing non-empty directory is
never reused -- the next free suffix (`-r2`, `-r3`, ...) is taken instead.
Smoke runs go under `smoke/` so they can never clobber real artifacts
(the 2026-12 incident: a run overwrote an earlier run's outputs, and smoke
runs wrote into real run dirs).

Convention:
  out = run_dir("p1v29")                  # real run
  out = run_dir("p1v29", smoke=True)      # -> smoke/p1v29[-rN]

The run scripts read `DEVJEV_SMOKE` (set it to 1 for smoke invocations) when
`smoke` is not passed explicitly.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _empty(p: Path) -> bool:
    return not p.exists() or not any(p.iterdir())


def run_dir(name: str, smoke: bool | None = None, root: Path | None = None) -> Path:
    if smoke is None:
        smoke = os.environ.get("DEVJEV_SMOKE", "") not in ("", "0", "false", "False")
    base = (root or ROOT) / ("smoke" if smoke else "") / name
    if _empty(base):
        base.mkdir(parents=True, exist_ok=True)
        return base
    k = 2
    while True:
        cand = base.with_name(f"{base.name}-r{k}")
        if _empty(cand):
            cand.mkdir(parents=True, exist_ok=True)
            return cand
        k += 1
