#!/usr/bin/env bash
# Install/refresh the gpu-queue quadlet on THIS host.
# Canonical copy: chaba/stacks/tony-dell/gpu-queue/gpu-queue.container
# Usage: bash install.sh    (copies quadlet -> ~/.config/containers/systemd/, daemon-reload, try-restart)
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.config/containers/systemd/gpu-queue.container"

install -m 0644 "$SCRIPT_DIR/gpu-queue.container" "$DEST"
systemctl --user daemon-reload
systemctl --user try-restart gpu-queue.service 2>/dev/null || true
echo "installed gpu-queue.container -> $DEST"
