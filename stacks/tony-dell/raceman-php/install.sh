#!/usr/bin/env bash
# Install/refresh the raceman-php quadlet on THIS host.
# Canonical copy: chaba/stacks/tony-dell/raceman-php/raceman-php.container
# Usage: bash install.sh    (copies quadlet -> ~/.config/containers/systemd/, daemon-reload, try-restart)
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.config/containers/systemd/raceman-php.container"

install -m 0644 "$SCRIPT_DIR/raceman-php.container" "$DEST"
systemctl --user daemon-reload
systemctl --user try-restart raceman-php.service 2>/dev/null || true
echo "installed raceman-php.container -> $DEST"
