#!/usr/bin/env bash
# DEPRECATED 2026-12-18 (card ansible-doc-archive-deploy-playbook):
# superseded by ansible/playbooks/deploy-doc-archive.yml — use that for
# deploys. This script is kept for reference/manual-fallback only.
#
# Deploy doc-archive to idc03: copy source, build a venv, install the systemd
# USER unit. Idempotent. Does NOT touch master, git, or Drive content.
set -euo pipefail
#
# Prereqs on idc03:
#   - ~/.config/secrets/doc-archive.env  (see doc-archive.env.example; 0600)
#   - ~/.config/rclone/rclone.conf with a [gdrive] section holding
#     client_id/client_secret/token (copied from tony-dell per the design doc)
#   - python3 >= 3.12 with venv
#
# Quadlet alternative: install doc-archive.container into
# ~/.config/containers/systemd/ and `podman build -t localhost/doc-archive`
# from APP_DIR instead of the venv+service steps below.
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
HOST="${1:-idc03}"
APP_DIR='.local/share/doc-archive'

ssh "$HOST" "mkdir -p $APP_DIR .config/systemd/user .config/secrets"

scp "$SCRIPT_DIR/drive_client.py" "$SCRIPT_DIR/doc_archive.py" \
    "$SCRIPT_DIR/gmail_client.py" "$SCRIPT_DIR/mirror-to-ha-www.sh" \
    "$SCRIPT_DIR/requirements.txt" \
    "$HOST:$APP_DIR/"
scp "$SCRIPT_DIR/doc-archive.service" \
    "$HOST:.config/systemd/user/doc-archive.service"

ssh "$HOST" "set -e
    test -f .config/secrets/doc-archive.env || {
        echo 'MISSING .config/secrets/doc-archive.env — see doc-archive.env.example' >&2; exit 1; }
    test -f .config/rclone/rclone.conf || {
        echo 'MISSING .config/rclone/rclone.conf ([gdrive] creds) — copy from tony-dell' >&2; exit 1; }
    cd $APP_DIR
    python3 -m venv venv
    venv/bin/pip install --quiet -r requirements.txt
    systemctl --user daemon-reload
    systemctl --user enable --now doc-archive.service
    sleep 3
    systemctl --user is-active doc-archive.service
    BIND=\$(grep -E '^DOC_ARCHIVE_BIND=' .config/secrets/doc-archive.env | cut -d= -f2)
    PORT=\$(grep -E '^DOC_ARCHIVE_PORT=' .config/secrets/doc-archive.env | cut -d= -f2)
    curl -sf \"http://\${BIND:-100.102.134.91}:\${PORT:-11025}/health\"
    # /v1/gmail/* ships with gmail_client.py — a 404 means a stale
    # doc_archive.py; 401 = auth-enforced, 503 = gmail token file absent.
    GMAIL_CODE=\$(curl -s -o /dev/null -w '%{http_code}' \
        \"http://\${BIND:-100.102.134.91}:\${PORT:-11025}/v1/gmail/profile\")
    [ \"\$GMAIL_CODE\" != 404 ] || {
        echo \"gmail route missing (HTTP 404) — stale doc_archive.py?\" >&2; exit 1; }
    echo \"gmail route check: HTTP \$GMAIL_CODE\""

echo
echo "doc-archive deployed on $HOST"
