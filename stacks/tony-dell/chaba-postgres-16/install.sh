#!/usr/bin/env bash
# Install/refresh the chaba-postgres-16 quadlet on THIS host.
# Canonical copy: chaba/stacks/tony-dell/chaba-postgres-16/chaba-postgres-16.container
# Usage: bash install.sh    (copies quadlet -> ~/.config/containers/systemd/, daemon-reload, try-restart)
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.config/containers/systemd/chaba-postgres-16.container"

install -m 0644 "$SCRIPT_DIR/chaba-postgres-16.container" "$DEST"
systemctl --user daemon-reload
systemctl --user try-restart chaba-postgres-16.service 2>/dev/null || true
echo "installed chaba-postgres-16.container -> $DEST"
