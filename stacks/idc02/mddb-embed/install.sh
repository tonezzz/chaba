#!/usr/bin/env bash
# Install/refresh the mddb-embed quadlet on THIS host.
# Canonical copy: chaba/stacks/idc02/mddb-embed/mddb-embed.container
# Usage: bash install.sh    (copies quadlet -> ~/.config/containers/systemd/, daemon-reload, try-restart)
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.config/containers/systemd/mddb-embed.container"

install -m 0644 "$SCRIPT_DIR/mddb-embed.container" "$DEST"
systemctl --user daemon-reload
systemctl --user try-restart mddb-embed.service 2>/dev/null || true
echo "installed mddb-embed.container -> $DEST"
