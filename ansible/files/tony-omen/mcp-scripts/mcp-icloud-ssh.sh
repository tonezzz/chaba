#!/bin/bash
# mcp-icloud-ssh.sh
# Run icloud-mcp (MrGo2/mcp-icloud, cloud mode) on mn01 via podman exec stdio.
# Credentials live in ~/.config/secrets/icloud-mcp.env on mn01.
set -euo pipefail

exec /usr/bin/ssh -o BatchMode=yes mn01 \
  'podman exec -i icloud-mcp icloud-mcp'
