#!/usr/bin/env bash
# Install/refresh the ollama quadlet on THIS host.
# Canonical copy: chaba/stacks/con01/ollama/ollama.container
# Usage: bash install.sh    (copies quadlet -> ~/.config/containers/systemd/, daemon-reload, try-restart)
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.config/containers/systemd/ollama.container"

install -m 0644 "$SCRIPT_DIR/ollama.container" "$DEST"
systemctl --user daemon-reload
systemctl --user try-restart ollama.service 2>/dev/null || true
echo "installed ollama.container -> $DEST"
