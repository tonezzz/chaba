"""Thin wrapper around scripts/board/board-cli.py (source of truth for auth/routing)."""
from __future__ import annotations
import json, subprocess, sys, os
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BOARD = [sys.executable, str(REPO / 'scripts/board/board-cli.py')]

class BoardError(RuntimeError):
    pass


def run(*args: str) -> dict:
    r = subprocess.run(BOARD + list(args), capture_output=True, text=True, cwd=str(REPO))
    out = (r.stdout or '').strip()
    err = (r.stderr or '').strip()
    if r.returncode != 0:
        raise BoardError(err or out or f'board-cli exited {r.returncode}')
    try:
        return json.loads(out) if out else {"ok": True}
    except Exception as e:
        raise BoardError(f'non-json output: {out[:500]} ({e})')
