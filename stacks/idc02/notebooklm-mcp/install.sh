#!/usr/bin/env bash
# Install/refresh the notebooklm-mcp quadlet on THIS host.
# Canonical copy: chaba/stacks/idc02/notebooklm-mcp/notebooklm-mcp.container
# Usage: bash install.sh    (copies quadlet -> ~/.config/containers/systemd/, daemon-reload, try-restart)
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.config/containers/systemd/notebooklm-mcp.container"

install -m 0644 "$SCRIPT_DIR/notebooklm-mcp.container" "$DEST"
systemctl --user daemon-reload
systemctl --user try-restart notebooklm-mcp.service 2>/dev/null || true
echo "installed notebooklm-mcp.container -> $DEST"
