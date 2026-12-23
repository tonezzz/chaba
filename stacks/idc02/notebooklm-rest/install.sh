#!/usr/bin/env bash
# Install/refresh the notebooklm-rest quadlet on THIS host.
# Canonical copy: chaba/stacks/idc02/notebooklm-rest/notebooklm-rest.container
# Usage: bash install.sh    (copies quadlet -> ~/.config/containers/systemd/, daemon-reload, try-restart)
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.config/containers/systemd/notebooklm-rest.container"

install -m 0644 "$SCRIPT_DIR/notebooklm-rest.container" "$DEST"
systemctl --user daemon-reload
systemctl --user try-restart notebooklm-rest.service 2>/dev/null || true
echo "installed notebooklm-rest.container -> $DEST"
