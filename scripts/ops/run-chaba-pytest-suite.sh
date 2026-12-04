#!/usr/bin/env bash
set -euo pipefail

# Canonical runner for chaba-pytest-suite (OPS-0003 / ops-pytest-suite-pinned-env).
# Uses a dedicated venv when present to avoid system-python drift, while
# inheriting system site-packages for the broad test dependency set.
# Cross-repo dependency: ada-voice checkout is expected beside chaba at
# ~/CascadeProjects/ada-voice (tests import backend.* from that tree).

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
VENV_PY="${CHABA_PYTEST_PYTHON:-$HOME/.venvs/chaba-pytest/bin/python}"
if [[ ! -x "$VENV_PY" ]]; then
  echo "WARN: pinned pytest venv not found at $VENV_PY; falling back to system python3" >&2
  VENV_PY="$(command -v python3)"
fi

"$VENV_PY" - <<'PY'
import importlib, sys
missing = []
for mod in ("pytest", "google.genai"):
    try:
        importlib.import_module(mod)
    except Exception as e:
        missing.append(f"{mod}: {e}")
if missing:
    print("FATAL: chaba-pytest-suite preflight missing deps:", file=sys.stderr)
    for m in missing:
        print("  - " + m, file=sys.stderr)
    print("Fix: create ~/.venvs/chaba-pytest (--system-site-packages) and install required deps.", file=sys.stderr)
    raise SystemExit(2)
PY

export ADA_VOICE_ROOT="${ADA_VOICE_ROOT:-$HOME/CascadeProjects/ada-voice}"
cd "$ROOT"
if [[ $# -eq 0 ]]; then
  set -- tests -q
fi
exec "$VENV_PY" -m pytest "$@"
