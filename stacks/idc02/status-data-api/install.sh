#!/usr/bin/env bash
# Install/refresh the status-data-api quadlet on THIS host.
# Canonical copy: chaba/stacks/idc02/status-data-api/status-data-api.container
# Usage: bash install.sh    (copies quadlet -> ~/.config/containers/systemd/, daemon-reload, try-restart)
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.config/containers/systemd/status-data-api.container"

install -m 0644 "$SCRIPT_DIR/status-data-api.container" "$DEST"
systemctl --user daemon-reload
systemctl --user try-restart status-data-api.service 2>/dev/null || true
echo "installed status-data-api.container -> $DEST"
