#!/usr/bin/env python3
"""_trackcli.py — shared dispatcher behind the per-track entry CLIs.

Card trading-tracks-consolidation (OPS-3710): each scripts/trading/<track>/
directory gets ONE entry point — ``python3 scripts/trading/<track> ...`` —
via an ``__main__.py`` that calls :func:`main` here. The CLI imports
``trading_core`` (``--status`` queries the strategy registry through it)
and dispatches to the track's scripts IN PLACE — the per-experiment
one-offs are invoked, never copied. systemd jobs keep calling the
scripts directly; the CLI is the discovery + uniform-invocation layer.

Entry spec — ``(name, path, cwd, venv)``:

  name  subcommand (file stem, e.g. ``vi-paper``)
  path  absolute Path to the script
  cwd   child working dir — repo root for scripts/, the experiment root
        for experiments/ scripts (matches the jobs' ``cd`` convention)
  venv  optional Path to a venv dir; ``<venv>/bin/python`` is preferred
        for .py scripts when it exists (experiments keep their own)

Usage::

    python3 scripts/trading/vi --list
    python3 scripts/trading/vi --status
    python3 scripts/trading/vi vi-paper status
    python3 scripts/trading/set set-paper-trade --tag dryrun
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # scripts/trading/_trackcli.py -> repo root


def scan_dir(directory: Path, *, cwd: Path, venv: Path | None = None,
             suffixes: tuple[str, ...] = (".py", ".sh"),
             skip: tuple[str, ...] = ("__main__.py", "_trackcli.py"),
             prefix: str | None = None) -> list[tuple]:
    """Inventory the executables in a track dir as entry specs."""
    out = []
    for p in sorted(directory.iterdir()):
        if not p.is_file() or p.suffix not in suffixes or p.name in skip:
            continue
        if prefix and not p.stem.startswith(prefix):
            continue
        out.append((p.stem, p, cwd, venv))
    return out


def scan_glob(pattern: str, *, cwd: Path, venv: Path | None = None,
              suffixes: tuple[str, ...] = (".py", ".sh")) -> list[tuple]:
    """Inventory scripts matching a glob (e.g. an experiment's set_*.py)."""
    out = []
    for p in sorted(ROOT.glob(pattern)):
        if p.is_file() and p.suffix in suffixes:
            out.append((p.stem, p, cwd, venv))
    return out


def _norm(s: str) -> str:
    return s.replace("_", "-")


def resolve(entries: list[tuple], arg: str) -> tuple | None:
    """Exact stem match, else unique normalized-suffix match.

    ``vi score`` resolves ``vi-score``; ``set paper-trade`` resolves
    ``set-paper-trade``. Ambiguous or unknown names return None.
    """
    exact = [e for e in entries if e[0] == arg]
    if exact:
        return exact[0]
    want = _norm(arg)
    cands = [e for e in entries
             if _norm(e[0]) == want
             or _norm(e[0]).endswith("-" + want)
             or _norm(e[0]).endswith("_" + want)]
    # dedupe identical paths (same script reachable via two globs)
    uniq = {str(e[1]): e for e in cands}
    if len(uniq) == 1:
        return next(iter(uniq.values()))
    return None


def _interpreter(entry: tuple) -> list[str]:
    _name, path, cwd, venv = entry
    if path.suffix == ".sh":
        return ["bash", str(path)]
    # experiment scripts prefer their checkout-local .venv when present
    for base in (Path(cwd) / ".venv", Path(venv) if venv else None,
                 path.parents[1] / ".venv" if "experiments" in path.parts else None):
        py = base / "bin" / "python" if base else None
        if py and py.exists():
            return [str(py), str(path)]
    return [sys.executable, str(path)]


def _status(track: str, entries: list[tuple]) -> int:
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        from trading_core import registry
    except Exception as exc:  # noqa: BLE001 — status must not crash the CLI
        print(f"trading_core unavailable: {exc}")
        return 1
    reg = registry.load_registry()
    print(f"track: {track}  scripts: {len(entries)}")
    print(f"registry: {registry.status_counts(reg)}")
    return 0


def _list(track: str, entries: list[tuple]) -> int:
    width = max((len(e[0]) for e in entries), default=0)
    for name, path, _cwd, _venv in entries:
        print(f"{name:<{width}}  {path.relative_to(ROOT)}")
    return 0


def main(track: str, entries: list[tuple], description: str) -> int:
    # Manual pre-parse: everything after the script name passes through
    # verbatim, so `--help`/flags reach the underlying script's own
    # argparse instead of being eaten by this CLI's parser.
    argv = sys.argv[1:]
    prog = f"scripts/trading/{track}"
    if not argv or argv[0] in ("-h", "--help"):
        print(f"{prog} — {description}\n\n"
              "usage: python3 scripts/trading/<track> <script> [args...]\n"
              "       python3 scripts/trading/<track> --list\n"
              "       python3 scripts/trading/<track> --status\n\n"
              "Subcommands are the track's scripts, invoked in place "
              "(name = file stem; unambiguous suffixes also resolve).")
        return 0
    if argv[0] == "--list":
        return _list(track, entries)
    if argv[0] == "--status":
        return _status(track, entries)

    entry = resolve(entries, argv[0])
    if entry is None:
        names = ", ".join(e[0] for e in entries)
        print(f"unknown script '{argv[0]}' for track '{track}'.\n"
              f"available: {names}", file=sys.stderr)
        return 2
    name, _path, cwd, _venv = entry
    cmd = _interpreter(entry) + argv[1:]
    print(f"[{track}] {name}: {' '.join(cmd)}", file=sys.stderr)
    return subprocess.call(cmd, cwd=str(cwd))
