#!/usr/bin/env bash
# Install/refresh the mddb-cms quadlet on THIS host.
# Canonical copy: chaba/stacks/idc03/mddb-cms/mddb-cms.container
# Usage: bash install.sh    (copies quadlet -> ~/.config/containers/systemd/, daemon-reload, try-restart)
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.config/containers/systemd/mddb-cms.container"

install -m 0644 "$SCRIPT_DIR/mddb-cms.container" "$DEST"
systemctl --user daemon-reload
systemctl --user try-restart mddb-cms.service 2>/dev/null || true
echo "installed mddb-cms.container -> $DEST"
