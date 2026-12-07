#!/usr/bin/env bash
# Install/refresh the tony-ha quadlet on THIS host.
# Canonical copy: chaba/stacks/tony-omen/tony-ha/tony-ha.container
# Usage: bash install.sh    (copies quadlet -> ~/.config/containers/systemd/, daemon-reload, try-restart)
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.config/containers/systemd/tony-ha.container"

install -m 0644 "$SCRIPT_DIR/tony-ha.container" "$DEST"
systemctl --user daemon-reload
systemctl --user try-restart tony-ha.service 2>/dev/null || true
echo "installed tony-ha.container -> $DEST"
