#!/bin/bash
# run-colab-mcp.sh — official Google Colab MCP (kernel-level, googlecolab/colab-mcp).
# Declared in ssot.mcp.yml `colab-mcp` (scope: tony_omen only — the other
# agent lane uses the chaba mcp-colab pack control plane instead).
# Deployed by ansible/playbooks/deploy-mcp-scripts.yml; converge-check.py
# audits it via the existing deploy-mcp-scripts CONVERGES entries.
#
# uvx lives in the colab-test venv on omen; COLAB_MCP_UVX overrides the
# path, PATH uvx is the fallback. Args mirror the verified live invocation
# (`uvx git+https://github.com/googlecolab/colab-mcp`).
set -e

UVX="${COLAB_MCP_UVX:-$HOME/.local/venvs/colab-test/bin/uvx}"
if [ ! -x "$UVX" ]; then
  UVX="$(command -v uvx 2>/dev/null || true)"
fi
if [ -z "${UVX:-}" ] || [ ! -x "$UVX" ]; then
  echo "ERROR: uvx not found — expected ~/.local/venvs/colab-test/bin/uvx or uvx on PATH" >&2
  exit 1
fi

exec "$UVX" git+https://github.com/googlecolab/colab-mcp
