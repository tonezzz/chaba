#!/bin/bash
# mcp-docs-ssh.sh
# Run docs-mcp-server MCP locally
set -euo pipefail

# Bundled playwright expects a chromium revision not present; point at the
# existing install so ensurePlaywrightBrowsersInstalled() doesn't block on a
# silent `npm exec playwright install --with-deps` at every startup.
export PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/home/tony/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome

exec /usr/bin/node /home/tony/CascadeProjects/chaba-tony-dell/node_modules/@arabold/docs-mcp-server/dist/index.js mcp \
  --protocol stdio \
  --store-path /home/tony/.local/share/docs-mcp-server \
  --logo false
