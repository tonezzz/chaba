#!/bin/bash
# SEC-2125: prefer the dedicated read-only role credentials
# (postgres-mcp-ro.env -> devin_ro, pg_read_all_data) so pg_query's
# arbitrary SQL is bounded by DB grants, not just the tool allowlist.
# Falls back to the RW postgres-mcp.env (still used by
# run-postgres-crud-mcp.sh) with a stderr warning when the ro file is
# absent — deploy postgres-mcp-ro.env on every host running this wrapper.
set -e
if [ -f ~/.config/secrets/postgres-mcp-ro.env ]; then
  set -a
  source ~/.config/secrets/postgres-mcp-ro.env
  set +a
elif [ -f ~/.config/secrets/postgres-mcp.env ]; then
  echo "WARN: postgres-mcp-ro.env missing — falling back to RW DATABASE_URL" >&2
  set -a
  source ~/.config/secrets/postgres-mcp.env
  set +a
fi
if [ -z "${DATABASE_URL:-}" ]; then
  echo "ERROR: DATABASE_URL not set" >&2
  exit 1
fi
export POSTGRES_CONNECTION_STRING="$DATABASE_URL"
echo "DEBUG: POSTGRES_CONNECTION_STRING=$POSTGRES_CONNECTION_STRING" >&2
exec /usr/bin/node /home/tony/.local/mcp-postgres-itunified/node_modules/@itunified.io/mcp-postgres/dist/index.js
