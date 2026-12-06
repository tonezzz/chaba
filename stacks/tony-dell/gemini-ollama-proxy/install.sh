#!/usr/bin/env bash
# Install/refresh the gemini-ollama-proxy quadlet on THIS host.
# Canonical copy: chaba/stacks/tony-dell/gemini-ollama-proxy/gemini-ollama-proxy.container
# Usage: bash install.sh    (copies quadlet -> ~/.config/containers/systemd/, daemon-reload, try-restart)
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.config/containers/systemd/gemini-ollama-proxy.container"

install -m 0644 "$SCRIPT_DIR/gemini-ollama-proxy.container" "$DEST"
systemctl --user daemon-reload
systemctl --user try-restart gemini-ollama-proxy.service 2>/dev/null || true
echo "installed gemini-ollama-proxy.container -> $DEST"
