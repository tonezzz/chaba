#!/usr/bin/env bash
# Install/refresh the google-home-mcp quadlet on THIS host.
# Canonical copy: chaba/stacks/tony-omen/google-home-mcp/google-home-mcp.container
# Usage: bash install.sh    (copies quadlet -> ~/.config/containers/systemd/, daemon-reload, try-restart)
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.config/containers/systemd/google-home-mcp.container"

install -m 0644 "$SCRIPT_DIR/google-home-mcp.container" "$DEST"
systemctl --user daemon-reload
systemctl --user try-restart google-home-mcp.service 2>/dev/null || true
echo "installed google-home-mcp.container -> $DEST"
