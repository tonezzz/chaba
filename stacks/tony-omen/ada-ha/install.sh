#!/usr/bin/env bash
# Install/refresh the ada-ha quadlet on THIS host.
# Canonical copy: chaba/stacks/tony-omen/ada-ha/ada-ha.container
# Usage: bash install.sh    (copies quadlet -> ~/.config/containers/systemd/, daemon-reload, try-restart)
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.config/containers/systemd/ada-ha.container"

install -m 0644 "$SCRIPT_DIR/ada-ha.container" "$DEST"
systemctl --user daemon-reload
systemctl --user try-restart ada-ha.service 2>/dev/null || true
echo "installed ada-ha.container -> $DEST"
