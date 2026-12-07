#!/usr/bin/env bash
# Nightly tar of the Obsidian Ada-memory vault on idc01. Keeps 7 days.
set -u
DIR=~/obsidian-backups
mkdir -p "$DIR"
out=$DIR/obsidian-vault-$(date +%Y%m%d-%H%M%S).tar.gz
tar -C ~/CascadeProjects/chaba-vault/docs -czf "$out" ada-memory || { echo "$(date -Is) vault tar FAILED" >&2; rm -f "$out"; exit 1; }
echo "$(date -Is) exported $out ($(stat -c%s "$out") bytes)"
find "$DIR" -name "obsidian-vault-*.tar.gz" -mtime +7 -delete
