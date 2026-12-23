#!/bin/bash
set -e
docker rm -f $(docker ps -aq --filter 'ancestor=ghcr.io/github/github-mcp-server:latest' 2>/dev/null) >/dev/null 2>&1 || true
if [ -f ~/.config/secrets/github-mcp.env ]; then
  set -a
  source ~/.config/secrets/github-mcp.env
  set +a
fi
if [ -z "${GITHUB_ACCESS_TOKEN:-}${GITHUB_PERSONAL_ACCESS_TOKEN:-}" ]; then
  echo "ERROR: GITHUB_ACCESS_TOKEN or GITHUB_PERSONAL_ACCESS_TOKEN not set" >&2
  exit 1
fi
export GITHUB_PERSONAL_ACCESS_TOKEN="${GITHUB_PERSONAL_ACCESS_TOKEN:-$GITHUB_ACCESS_TOKEN}"
export GITHUB_TOKEN="${GITHUB_TOKEN:-$GITHUB_PERSONAL_ACCESS_TOKEN}"
_user_bus="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/bus"
[ -S "$_user_bus" ] && export DBUS_SESSION_BUS_ADDRESS="unix:path=$_user_bus"
# default,actions = the stock 44 tools + the actions toolset
# (actions_list/actions_get/actions_run_trigger/get_job_logs — CI log
# access). GITHUB_TOOLSETS replaces the default set, so "actions" alone
# would hide everything else; override via github-mcp.env if needed.
export GITHUB_TOOLSETS="${GITHUB_TOOLSETS:-default,actions}"
exec docker run -i --rm -e GITHUB_ACCESS_TOKEN -e GITHUB_PERSONAL_ACCESS_TOKEN -e GITHUB_TOKEN -e GITHUB_TOOLSETS "ghcr.io/github/github-mcp-server:latest"
