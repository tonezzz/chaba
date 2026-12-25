#!/bin/bash
# Pin bge-m3 resident on an Ollama host (embed pool warm leg).
# Ported from tony-omen's ~/.local/bin/ollama-warm-bge.sh (card
# tei-cuda-leg-vram-budget, 2026-12-08) for tony-dell — card
# pin-bge-m3-resident-on-tony-dell (OPS-3402, follow-up OPS-3224).
#
# Why request-level keep_alive:-1 instead of OLLAMA_KEEP_ALIVE=-1:
# Ollama has no per-model keep_alive (Modelfile 'PARAMETER keep_alive'
# is rejected on 0.40.3) and the env default applies to EVERY model —
# under OLLAMA_MAX_LOADED_MODELS=2 (dell: bge-m3 pin + qwen2.5:7b chat
# must coexist) an env -1 would pin chat/vision models too and evict
# the embed lane (2026-12-08 tei-cuda-leg-vram-budget lesson). The embed
# call below carries "keep_alive":-1 explicitly so only bge-m3 is
# pinned; the ssot.jobs.yml timer re-pins every 10m because a later
# default request would otherwise slide expiry to now+env(30m on dell).
#
# Runs from the rendered embed-pool-warm-bge-<host>.timer (and would be
# safe as an ExecStartPost hook). Every invocation re-pins, not only
# when the model is absent — a keep_alive:-1 pin survives until
# MAX_LOADED_MODELS eviction, so re-arming heals evictions within one
# tick.
#
# Failures are logged but return 0: this is a best-effort warmer; the
# embed pool still has other upstreams as fallback and a stuck warm
# cannot be fixed by restarting anything here.
#
# Env overrides (defaults suit tony-dell):
#   OLLAMA_WARM_API    default http://127.0.0.1:11434
#   OLLAMA_WARM_MODEL  default bge-m3:latest
set -u
API="${OLLAMA_WARM_API:-http://127.0.0.1:11434}"
MODEL="${OLLAMA_WARM_MODEL:-bge-m3:latest}"
# /api/embed takes the model NAME without the :latest tag on some
# versions; send the full ref — ollama accepts both.
EMBED_MODEL="${MODEL%%:*}"
LOGFILE="$HOME/.local/log/ollama-warm-bge.log"
mkdir -p "$(dirname "$LOGFILE")"

log() {
    local msg="$*"
    logger -t ollama-warm-bge "$msg" 2>/dev/null || \
        printf '%s %s\n' "$(date -Is)" "$msg" >> "$LOGFILE"
}

resident() {
    curl -fsS --max-time 5 "$API/api/ps" 2>/dev/null | \
        grep -qF "\"name\":\"$MODEL\""
}

# The warm job can fire while ollama.service is (re)starting. Wait up to
# 30s for the API to answer /api/tags.
ready=0
for _ in $(seq 1 30); do
    if curl -fsS --max-time 2 "$API/api/tags" >/dev/null 2>&1; then
        ready=1
        break
    fi
    sleep 1
done
if [ "$ready" -ne 1 ]; then
    log "ollama API unreachable after 30s; skipping warm"
    exit 0
fi

t0=$(date +%s)
code=$(curl -sS --max-time 60 -o "$LOGFILE.last" -w '%{http_code}' \
    -X POST "$API/api/embed" -H 'Content-Type: application/json' \
    -d "{\"model\":\"$EMBED_MODEL\",\"input\":[\"embed pool warm-up\"],\"keep_alive\":-1}" 2>/dev/null)
rc=$?
elapsed=$(( $(date +%s) - t0 ))

if [ "$rc" -ne 0 ] || [ "$code" != "200" ]; then
    log "warm failed (rc=$rc http=$code) after ${elapsed}s"
    exit 0
fi

if resident; then
    log "$MODEL pinned (keep_alive=-1) after ${elapsed}s"
else
    log "warm returned 200 but $MODEL not resident"
fi
exit 0
