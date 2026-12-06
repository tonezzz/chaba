#!/usr/bin/env bash
# Install/refresh the node-red quadlet on THIS host.
# Canonical copy: chaba/stacks/tony-omen/node-red/node-red.container
# Usage: bash install.sh    (copies quadlet -> ~/.config/containers/systemd/, daemon-reload, try-restart)
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.config/containers/systemd/node-red.container"

install -m 0644 "$SCRIPT_DIR/node-red.container" "$DEST"
systemctl --user daemon-reload
systemctl --user try-restart node-red.service 2>/dev/null || true
echo "installed node-red.container -> $DEST"
