#!/usr/bin/env bash
# Install/refresh the caddy-edge quadlet on THIS host.
# Canonical copy: chaba/stacks/idc02/caddy-edge/caddy-edge.container
# Usage: bash install.sh    (copies quadlet -> ~/.config/containers/systemd/, daemon-reload, try-restart)
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.config/containers/systemd/caddy-edge.container"

install -m 0644 "$SCRIPT_DIR/caddy-edge.container" "$DEST"
systemctl --user daemon-reload
systemctl --user try-restart caddy-edge.service 2>/dev/null || true
echo "installed caddy-edge.container -> $DEST"
