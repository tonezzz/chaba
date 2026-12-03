#!/usr/bin/env bash
set -euo pipefail
# Verify chaba<->ada-voice test contract (ops-chaba-ada-voice-test-contract).
# Contract: ada-voice checkout at ADA_VOICE_ROOT (default sibling ~/CascadeProjects/ada-voice).
ADA_VOICE_ROOT="${ADA_VOICE_ROOT:-$HOME/CascadeProjects/ada-voice}"
if [[ ! -d "$ADA_VOICE_ROOT" ]]; then
  echo "FAIL: ADA_VOICE_ROOT not found: $ADA_VOICE_ROOT" >&2
  exit 2
fi
if git -C "$ADA_VOICE_ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  rev=$(git -C "$ADA_VOICE_ROOT" rev-parse --short HEAD 2>/dev/null || echo unknown)
  dirty=$(git -C "$ADA_VOICE_ROOT" status --short 2>/dev/null | wc -l | tr -d ' ')
  echo "ada-voice: $ADA_VOICE_ROOT rev=$rev dirty=$dirty"
else
  echo "ada-voice: $ADA_VOICE_ROOT (not a git checkout)"
fi
PYTHON="${CHABA_PYTEST_PYTHON:-$HOME/.venvs/chaba-pytest/bin/python}"
[[ -x "$PYTHON" ]] || PYTHON="$(command -v python3)"
ADA_VOICE_ROOT="$ADA_VOICE_ROOT" "$PYTHON" - <<'PY'
import os, sys
root = os.environ["ADA_VOICE_ROOT"]
if root not in sys.path:
    sys.path.insert(0, root)
try:
    import backend.tool_runner.memory  # noqa: F401
    print("import: backend.tool_runner.memory OK")
except Exception as e:
    print(f"FAIL: cannot import backend.tool_runner.memory: {e}", file=sys.stderr)
    raise SystemExit(1)
PY
