#!/bin/bash
# Serve the cast-desktop HLS output at the URL camera.tony_omen_desktop_1
# expects (http://100.75.102.88:8082/tony-omen/desktop/index0.m3u8).
# Replaces the disabled caddy-tony-omen :8082 block with a single-purpose
# server — only the cast stream dir is exposed.
exec /usr/bin/python3 -m http.server 8082 --bind 0.0.0.0 \
  --directory "$HOME/.local/share/cast-stream"
