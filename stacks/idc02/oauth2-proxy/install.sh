#!/usr/bin/env bash
# Install/refresh the oauth2-proxy quadlets on THIS host (idc02 edge).
# Canonical copy: chaba/stacks/idc02/oauth2-proxy/ — cards
# kk-music-public-edge + immich-public-edge-photos.
# Prereqs on host:
#   ~/.config/secrets/oauth2-proxy.env   (from oauth2-proxy.env.example,
#                                         real values — never commit)
#   ~/.config/oauth2-proxy/emails.txt    (allowlist, see emails.txt.example)
# Usage: bash install.sh    (copies quadlets -> ~/.config/containers/systemd/,
#                            daemon-reload, restart units)
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.config/containers/systemd"

for q in oauth2-proxy.container oauth2-proxy-viz.container oauth2-proxy-photos.container; do
  install -m 0644 "$SCRIPT_DIR/$q" "$DEST/$q"
done

install -d -m 0700 "$HOME/.config/oauth2-proxy"
if [ ! -f "$HOME/.config/oauth2-proxy/emails.txt" ]; then
  install -m 0644 "$SCRIPT_DIR/emails.txt.example" "$HOME/.config/oauth2-proxy/emails.txt"
  echo "NOTE: seeded emails.txt from example — EDIT the allowlist before relying on it"
fi

systemctl --user daemon-reload
for u in oauth2-proxy-music oauth2-proxy-viz oauth2-proxy-photos; do
  systemctl --user try-restart "$u.service" 2>/dev/null || \
    systemctl --user start "$u.service" 2>/dev/null || true
done
echo "installed oauth2-proxy quadlets -> $DEST"
