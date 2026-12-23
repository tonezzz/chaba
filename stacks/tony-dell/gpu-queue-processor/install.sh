#!/usr/bin/env bash
# Install/refresh the gpu-queue-processor quadlet on THIS host.
# Canonical copy: chaba/stacks/tony-dell/gpu-queue-processor/gpu-queue-processor.container
# Usage: bash install.sh    (copies quadlet -> ~/.config/containers/systemd/, daemon-reload, try-restart)
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.config/containers/systemd/gpu-queue-processor.container"

install -m 0644 "$SCRIPT_DIR/gpu-queue-processor.container" "$DEST"
systemctl --user daemon-reload
systemctl --user try-restart gpu-queue-processor.service 2>/dev/null || true
echo "installed gpu-queue-processor.container -> $DEST"
