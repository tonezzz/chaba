#!/usr/bin/env bash
# spec-decode-run-omen.sh — orchestrate the speculative-decode bench on
# tony-omen. Runs all arms sequentially against localhost endpoints.
# Card: llm-speculative-decode-bench (BEN-2057).
#
# Arms:
#   1. ollama   llama3.2:3b baseline via /api/generate (GPU-resident)
#   2. plain    llama.cpp server-cuda, target 3B only
#   3. quality  (under plain)  greedy non-streamed reference outputs
#   4. spec     llama.cpp server-cuda, target 3B + draft 1B
#   5. quality  (under spec)   same prompts — lossless spot-check
#   6. spec2p   2 concurrent gen500 calls (NUM_PARALLEL=2 parity w/ ollama)
#
# Usage: nohup ./spec-decode-run-omen.sh > run.log 2>&1 &
set -u
BENCH=/home/tony/bench/spec-decode-20261208
MODELS=$BENCH/models
OUT=$BENCH/results.json
PY=/usr/bin/python3
SCRIPT=$BENCH/spec-decode-bench.py
IMG=ghcr.io/ggml-org/llama.cpp:server-cuda
PORT=8010
CTX=4096

log() { echo "[$(date +%H:%M:%S)] $*"; }

wait_health() {
  for i in $(seq 1 60); do
    curl -sf -m2 "http://127.0.0.1:$PORT/health" >/dev/null 2>&1 && return 0
    sleep 2
  done
  return 1
}

start_server() { # $1 = extra args
  podman rm -f spec-bench >/dev/null 2>&1
  log "starting llama-server $*"
  podman run -d --name spec-bench --replace \
    --security-opt=label=disable \
    --device nvidia.com/gpu=all \
    -p 127.0.0.1:$PORT:8010 \
    -v "$MODELS:/models:ro" \
    "$IMG" "$@" >> "$BENCH/server.log" 2>&1
  wait_health && log "server healthy" || { log "SERVER FAILED"; return 1; }
}

stop_server() {
  log "stopping llama-server"
  podman logs spec-bench >> "$BENCH/server.log" 2>&1
  podman rm -f spec-bench >/dev/null 2>&1
}

log "=== arm 1: ollama baseline llama3.2:3b ==="
$PY "$SCRIPT" --arm ollama --base-url http://127.0.0.1:11434 \
  --model llama3.2:3b --runs 2 --out "$OUT"

log "=== arm 2: llama.cpp plain (target only) ==="
start_server -m /models/Llama-3.2-3B-Instruct-Q4_K_M.gguf \
  -ngl all -c $CTX -ctk q8_0 -ctv q8_0 \
  --flash-attn on -np 2 --port 8010 --host 0.0.0.0 \
  && $PY "$SCRIPT" --arm plain --base-url http://127.0.0.1:$PORT \
     --model local --runs 2 --out "$OUT" \
  && $PY "$SCRIPT" --arm quality --base-url http://127.0.0.1:$PORT \
     --model local --runs 1 --out "$OUT"
stop_server

log "=== arm 3: llama.cpp spec (3B + 1B draft) ==="
start_server -m /models/Llama-3.2-3B-Instruct-Q4_K_M.gguf \
  -md /models/Llama-3.2-1B-Instruct-Q4_K_M.gguf \
  -ngl all -ngld all -c $CTX -ctk q8_0 -ctv q8_0 \
  -ctkd q8_0 -ctvd q8_0 \
  --spec-draft-n-max 8 --spec-draft-n-min 2 \
  --flash-attn on -np 2 --port 8010 --host 0.0.0.0 \
  && $PY "$SCRIPT" --arm spec --base-url http://127.0.0.1:$PORT \
     --model local --runs 2 --out "$OUT" \
  && $PY "$SCRIPT" --arm quality --base-url http://127.0.0.1:$PORT \
     --model local --runs 1 --out "$OUT" \
  && $PY "$SCRIPT" --arm spec2p --base-url http://127.0.0.1:$PORT \
     --model local --out "$OUT"
stop_server

log "=== done ==="
nvidia-smi --query-gpu=memory.used --format=csv,noheader
