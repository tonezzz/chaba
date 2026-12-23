#!/usr/bin/env bash
# Install/refresh the camwall-edge quadlet on THIS host.
# Canonical copy: chaba/stacks/idc02/camwall-edge/camwall-edge.container
# Usage: bash install.sh    (copies quadlet -> ~/.config/containers/systemd/, daemon-reload, try-restart)
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.config/containers/systemd/camwall-edge.container"

install -m 0644 "$SCRIPT_DIR/camwall-edge.container" "$DEST"
systemctl --user daemon-reload
systemctl --user try-restart camwall-edge.service 2>/dev/null || true
echo "installed camwall-edge.container -> $DEST"
