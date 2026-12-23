#!/bin/bash
# ACE-Step 1.5 REST API server wrapper for kk-mac (KKs-Mac-Studio, M4 Max).
# Sources secrets from ~/.config/secrets/acestep-api.env (ACESTEP_API_KEY).
# Launched by ai.chaba.acestep-api.plist (LaunchAgent).
set -euo pipefail

REPO="$HOME/CascadeProjects/ACE-Step-1.5"
SECRETS="$HOME/.config/secrets/acestep-api.env"

# shellcheck disable=SC1090
if [ -f "$SECRETS" ]; then set -a; source "$SECRETS"; set +a; fi

export ACESTEP_LM_BACKEND="mlx"
export ACESTEP_LM_MODEL_PATH="${ACESTEP_LM_MODEL_PATH:-acestep-5Hz-lm-1.7B}"
export ACESTEP_INIT_LLM="${ACESTEP_INIT_LLM:-true}"
export ACESTEP_NO_INIT="${ACESTEP_NO_INIT:-false}"
export ACESTEP_API_HOST="${ACESTEP_API_HOST:-0.0.0.0}"
export ACESTEP_API_PORT="${ACESTEP_API_PORT:-8001}"
export TOKENIZERS_PARALLELISM="false"
export CHECK_UPDATE="false"

cd "$REPO"
exec .venv/bin/acestep-api
