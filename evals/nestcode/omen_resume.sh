#!/usr/bin/env bash
# nestcode-p0-specgap omen resume — opportunistic runner.
# Card: nestcode-p0-followup-reps-ref-tests-spec-gap (OPS-3695).
# Waits for tony-omen ollama to accept generations (the lane was
# 503-saturated ~16:44-17:00 by other tenants), then:
#   1. finishes the hermes3:8b stage-1 screen (19 cells dropped as
#      infra-503 failures; dedup skips the 25 good rows already in
#      results-stage1-screen-omen.jsonl)
#   2. runs weak stage-2 llama3.2:3b @ omen direct,pct reps=2
#      -> results-rust-p3-llama32.jsonl (same dedup keys as tails
#      card OPS-3692 item 3 — rows are interchangeable)
#   3. mirrors both files to tony-dell:~/nestcode-eval-results/
# Infra-failed rows (HTTP/Timeout/503/URLError in 'error', or
# stage1_error/stage2_error fields) are dropped between attempts so
# dedup-resume retries them instead of counting them as failures.
# All outputs are gitignored runtime artifacts; every step is
# dedup-idempotent so re-runs only fill missing cells.
set -u
EVAL=/home/tony/nestcode-eval-run
OLLAMA=http://tony-omen.taila0626a.ts.net:11434
LOG=/home/tony/nestcode-omen-resume.log
DELL=tony-dell:~/nestcode-eval-results/

probe() {  # $1=model — rc 0 when ollama serves a tiny generation
  curl -s -m 240 "$OLLAMA/api/generate" \
    -d "{\"model\":\"$1\",\"prompt\":\"ok\",\"stream\":false,\"think\":false,\"keep_alive\":\"30m\",\"options\":{\"num_predict\":4}}" \
    | grep -q '"response"'
}

wait_ollama() {  # $1=model $2=max_seconds
  local deadline=$(( $(date +%s) + $2 )) model="$1"
  while [ "$(date +%s)" -lt "$deadline" ]; do
    if probe "$model"; then
      echo "[$(date '+%F %T')] probe OK: $model" >> "$LOG"
      return 0
    fi
    echo "[$(date '+%F %T')] probe busy: $model — sleep 300" >> "$LOG"
    sleep 300
  done
  echo "[$(date '+%F %T')] probe deadline exceeded: $model" >> "$LOG"
  return 1
}

mirror() {
  rsync -az -e "ssh -o BatchMode=yes -o ConnectTimeout=10" \
    "$EVAL/results-stage1-screen-omen.jsonl" \
    "$EVAL/results-rust-p3-llama32.jsonl" "$DELL" >> "$LOG" 2>&1 || true
}

cd "$EVAL" || exit 1
echo "[$(date '+%F %T')] resume script start (pid $$)" >> "$LOG"

# --- leg 1: hermes3:8b stage-1 screen (up to 3 congestion-retry passes)
if wait_ollama hermes3:8b 21600; then
  for attempt in 1 2 3; do
    python3 stage1_screen.py --ollama "$OLLAMA" --models hermes3:8b \
      --templates pc,pct --corpus rust-tasks.jsonl \
      --out results-stage1-screen-omen.jsonl >> "$LOG" 2>&1
    dropped=$(python3 - "$PWD/results-stage1-screen-omen.jsonl" <<'PY'
import json, sys
path = sys.argv[1]
rows = [json.loads(l) for l in open(path)]
bad = lambda r: any(t in (r.get("error") or "")
                    for t in ("HTTP", "Timeout", "503", "URLError"))
keep = [r for r in rows if not bad(r)]
d = len(rows) - len(keep)
with open(path, "w") as f:
    for r in keep:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
print(d)
PY
)
    echo "[$(date '+%F %T')] screen pass $attempt done — dropped $dropped infra rows" >> "$LOG"
    mirror
    [ "$dropped" = "0" ] && break
    wait_ollama hermes3:8b 7200 || break
  done
else
  echo "[$(date '+%F %T')] giving up on screen leg" >> "$LOG"
fi

# --- leg 2: weak stage-2 llama3.2:3b @ omen direct,pct reps=2
if wait_ollama llama3.2:3b 21600; then
  for attempt in 1 2 3; do
    python3 run_eval.py --lang rust --arms direct,pct \
      --corpus rust-tasks.jsonl --limit 11 \
      --stage1-backend litellm --stage1-model gemini-3.5-flash-lite-free \
      --stage2-backend ollama --stage2-model llama3.2:3b --ollama "$OLLAMA" \
      --rust-host tony-dell --rust-dir "~/nestcode-eval-p4llama/crate" \
      --rust-target "~/nestcode-eval-p4llama/target" \
      --fix-iters 3 --reps 2 --store-raw \
      --out results-rust-p3-llama32.jsonl >> "$LOG" 2>&1
    dropped=$(python3 - "$PWD/results-rust-p3-llama32.jsonl" <<'PY'
import json, sys, os
path = sys.argv[1]
if not os.path.exists(path):
    print(0); raise SystemExit
rows = [json.loads(l) for l in open(path)]
bad = lambda r: bool(r.get("stage1_error") or r.get("stage2_error"))
keep = [r for r in rows if not bad(r)]
d = len(rows) - len(keep)
with open(path, "w") as f:
    for r in keep:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
print(d)
PY
)
    echo "[$(date '+%F %T')] stage2 pass $attempt done — dropped $dropped infra rows" >> "$LOG"
    mirror
    [ "$dropped" = "0" ] && break
    wait_ollama llama3.2:3b 7200 || break
  done
else
  echo "[$(date '+%F %T')] giving up on stage-2 leg" >> "$LOG"
fi

mirror
echo "[$(date '+%F %T')] resume script done" >> "$LOG"
