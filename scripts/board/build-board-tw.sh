#!/usr/bin/env bash
# Rebuild the board's static Tailwind utilities stylesheet + class
# manifest. Run after adding/removing Tailwind utility classes in
# scripts/render-board2.py — tests/board/test_render_board_outputs.py
# fails on a stale manifest. ~1s, needs network for npx on first run.
set -euo pipefail
cd "$(dirname "$0")/../.."
npx -y tailwindcss@3.4.17 -c scripts/board/tailwind.board.config.js \
  -i scripts/board/tw.input.css -o scripts/board/tw.board.css --minify
python3 scripts/board/tw-classes.py write
