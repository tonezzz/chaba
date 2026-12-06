#!/bin/bash
# Preload bge-m3 after ollama starts on tony-omen (the embed pool's fast GPU
# lane). A cold load takes ~14s but embed-pool-shim races with an 8s timeout,
# so without this the first request cancels the load and omen never wins.
# OLLAMA_KEEP_ALIVE=-1 keeps it resident once loaded.
#
# Failures are logged but return 0: ollama.service has Restart=on-failure,
# and restarting ollama cannot fix a stuck warm — it would only loop. The
# pool still has idc03's CPU ollama as fallback.
set -u
API=http://127.0.0.1:11434
MODEL=bge-m3:latest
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

# ollama.service is Type=simple, so ExecStartPost can fire before the API
# is actually listening. Wait up to 30s.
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

if resident; then
    log "$MODEL already resident"
    exit 0
fi

t0=$(date +%s)
code=$(curl -sS --max-time 60 -o "$LOGFILE.last" -w '%{http_code}' \
    -X POST "$API/api/embed" -H 'Content-Type: application/json' \
    -d '{"model":"bge-m3","input":["embed pool warm-up"]}' 2>/dev/null)
rc=$?
elapsed=$(( $(date +%s) - t0 ))

if [ "$rc" -ne 0 ] || [ "$code" != "200" ]; then
    log "warm failed (rc=$rc http=$code) after ${elapsed}s"
    exit 0
fi

if resident; then
    log "$MODEL resident after ${elapsed}s"
else
    log "warm returned 200 but $MODEL not resident"
fi
exit 0
