#!/usr/bin/env bash
# agy-dispatch — launch/track headless Antigravity CLI (`agy`) sessions.
#
# Sibling of claude-dispatch / devin-dispatch with the SAME external
# contract, so runner-agent finish_pass, merge-sweep, dispatch-wt-sweep,
# and the job/<id> ledger all work unchanged:
#   * task dirs live in the shared $DISPATCH_DIR/tasks/<id>/
#   * units are named devin-task-<id> (merge-sweep/dispatch-wt-sweep glob
#     that prefix — an agy-task-* name would be invisible to them)
#   * worktrees are ~/CascadeProjects/dispatch-wt-<id> on branch
#     dispatch/<id>, cut from origin/<default_branch>
#   * meta.json carries "executor": "antigravity" so provenance is recorded
#
# Policy compliance: runs the unmodified `agy` CLI in official headless
# mode (`agy -p --output-format stream-json --no-server --settings ...`).
# Never extracts OAuth tokens, never modifies ~/.gemini/antigravity-cli/
# settings.json, never proxies LiteLLM.
#
# Multi-lane concurrency:
#   * `--no-server` gives each unit an embedded language server + its own
#     git worktree, so multiple concurrent runs are isolated up to RUNNER_CAP.
#   * Runs outside the fleet devin-lane semaphore (same as claude-dispatch).
#
# Usage:
#   agy-dispatch start <repo> "<task>"   launch session, prints task id
#   agy-dispatch status [id]             list tasks / show one
#   agy-dispatch followup <id> "<msg>"   resume the session with a message
#   agy-dispatch logs <id>               journal for the task's unit(s)
#   agy-dispatch tail <id>               tail the event transcript
#   agy-dispatch preflight               check agy binary + auth readiness
#
# Env:
#   AGY_BIN               agy binary (default: PATH, then ~/.local/bin/agy)
#   AGY_AUTH_MODE         api_key (default) | account
#   AGY_API_KEY_FILE      explicit env file with GEMINI_API_KEY=...
#                         (default search: ~/.config/secrets/agy-gemini.env,
#                         then ~/.config/secrets/ada-pi-pwa.env)
#   AGY_GEMINI_BASE_URL   optional override for GOOGLE_GEMINI_BASE_URL;
#                         when unset, GOOGLE_GEMINI_BASE_URL is unset inside
#                         the unit so stray proxy vars cannot redirect agy.
#   AGY_MODEL             default model slug (default: gemini-4-hydrogen-low)
#   DISPATCH_MODEL        kanban action.model -> `agy --model`.
#                         api_key mode accepts bare gemini-* ids;
#                         account mode accepts bare gemini-* or claude-* ids.
#                         Anything else (litellm/*, swe-*, etc.) falls back
#                         to $AGY_MODEL.
#   DISPATCH_EFFORT       -> `agy --effort` (low|medium|high|xhigh|max) when
#                         the selected model has no effort suffix.
#   AGY_PERMISSION_MODE   bypassPermissions (default) | auto | accept-edits
#   AGY_SANDBOX           1 to force --sandbox (default: 0; auto always sets it)
#   AGY_TIMEOUT           -> `agy --print-timeout` (default: 30m)
#   DISPATCH_UNIT_PROPS   extra systemd-run --property= args
#   DISPATCH_DIR          default ~/.local/share/devin-dispatch (shared).

set -euo pipefail

AGY_BIN="${AGY_BIN:-$(command -v agy 2>/dev/null || true)}"
if [[ -z $AGY_BIN && -x "$HOME/.local/bin/agy" ]]; then
  AGY_BIN="$HOME/.local/bin/agy"
fi

DISPATCH_DIR="${DISPATCH_DIR:-$HOME/.local/share/devin-dispatch}"
AUTH_MODE="${AGY_AUTH_MODE:-api_key}"
DEFAULT_MODEL="${AGY_MODEL:-gemini-4-hydrogen-low}"
PERMISSION_MODE="${AGY_PERMISSION_MODE:-bypassPermissions}"
AGY_SANDBOX="${AGY_SANDBOX:-0}"
AGY_TIMEOUT="${AGY_TIMEOUT:-30m}"
AGY_GEMINI_BASE_URL="${AGY_GEMINI_BASE_URL:-}"

# Validate auth mode early.
case "$AUTH_MODE" in
  api_key|account) ;;
  *) echo "error: invalid AGY_AUTH_MODE='$AUTH_MODE' (expected api_key|account)" >&2; exit 2 ;;
esac

# Validate permission mode early.
case "$PERMISSION_MODE" in
  bypassPermissions|auto|accept-edits) ;;
  *) echo "error: invalid AGY_PERMISSION_MODE='$PERMISSION_MODE' (expected bypassPermissions|auto|accept-edits)" >&2; exit 2 ;;
esac

# Validate/resolve model against the active auth mode.
MODEL="$DEFAULT_MODEL"
_model_valid_for_mode() {
  local m="$1"
  [[ -z $m || $m == */* ]] && return 1
  if [[ $AUTH_MODE == "api_key" ]]; then
    [[ $m == gemini-* ]]
  else
    [[ $m == gemini-* || $m == claude-* ]]
  fi
}

if [[ -n ${DISPATCH_MODEL:-} ]]; then
  if _model_valid_for_mode "$DISPATCH_MODEL"; then
    MODEL="$DISPATCH_MODEL"
  else
    echo "warn: DISPATCH_MODEL='$DISPATCH_MODEL' is not valid for agy auth_mode=$AUTH_MODE — using $MODEL" >&2
  fi
fi

# Validate effort and skip when the selected model already encodes an effort suffix
# (agy rejects e.g. `--model gemini-4-hydrogen-high --effort low`).
EFFORT=""
if [[ -n ${DISPATCH_EFFORT:-} ]]; then
  case "$DISPATCH_EFFORT" in
    low|medium|high|xhigh|max)
      if [[ $MODEL =~ -(low|medium|high|xhigh|max)$ ]]; then
        echo "warn: DISPATCH_EFFORT='$DISPATCH_EFFORT' skipped — model '$MODEL' already encodes effort suffix" >&2
      else
        EFFORT="$DISPATCH_EFFORT"
      fi
      ;;
    *)
      echo "warn: DISPATCH_EFFORT='$DISPATCH_EFFORT' invalid for agy (expected low|medium|high|xhigh|max) — ignoring" >&2
      ;;
  esac
fi

# Resolve key file path (never prints secret values).
_resolve_key_file() {
  if [[ -n ${AGY_API_KEY_FILE:-} ]]; then
    printf '%s' "$AGY_API_KEY_FILE"
    return 0
  fi
  local c
  for c in "$HOME/.config/secrets/agy-gemini.env" \
           "$HOME/.config/secrets/ada-pi-pwa.env"; do
    if [[ -r $c ]]; then
      printf '%s' "$c"
      return 0
    fi
  done
  return 1
}

_key_file_has_gemini_key() { # path
  local f="$1"
  [[ -r $f ]] || return 1
  python3 - "$f" <<'PY'
import sys
path = sys.argv[1]
try:
    for raw in open(path, encoding="utf-8", errors="replace"):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if line.startswith("GEMINI_API_KEY="):
            val = line.split("=", 1)[1].strip().strip('"').strip("'")
            sys.exit(0 if (val and not val.startswith("sk-")) else 1)
except OSError:
    sys.exit(1)
sys.exit(1)
PY
}

_build_settings_json() {
  AUTH_MODE="$AUTH_MODE" HOME="$HOME" python3 - <<'PY'
import json, os
home = os.environ["HOME"]
cfg = {
    "disableSlashCommands": True,
    "permissions": {
        "deny": [
            f"write_file({home}/CascadeProjects/chaba/**)",
            f"write_file({home}/CascadeProjects/chaba-tony-dell/**)",
            "write_file(**/docs/ssot/kanban/cards/**)",
        ]
    },
}
if os.environ.get("AUTH_MODE") == "api_key":
    cfg["modelProvider"] = "gemini"
print(json.dumps(cfg, separators=(",", ":")))
PY
}

_require_agy_bin() {
  [[ -n $AGY_BIN && -x $AGY_BIN ]] || {
    echo "agy binary not found (set AGY_BIN)" >&2
    exit 1
  }
}

# Fallback whitelist — canonical table is $DISPATCH_DIR/repos.conf
# (name path default_branch). Keep in sync with devin-dispatch/claude-dispatch.
declare -A REPOS REPO_DEFAULT_BRANCH
_load_repos() {
  local conf="$DISPATCH_DIR/repos.conf"
  if [[ -f $conf ]]; then
    local name path branch
    while read -r name path branch _; do
      [[ -n ${name:-} && $name != \#* && -n ${path:-} ]] || continue
      [[ ${branch:-} == \#* ]] && branch=""
      REPOS[$name]="$path"
      REPO_DEFAULT_BRANCH[$name]="${branch:-master}"
    done < "$conf"
  else
    REPOS=(
      [chaba]="$HOME/CascadeProjects/chaba"
      [ada-voice]="$HOME/CascadeProjects/ada-voice"
      [sunsynk-card]="$HOME/CascadeProjects/sunsynk-power-flow-card"
      [mddb-fork]="$HOME/CascadeProjects/mddb-fork"
    )
    REPO_DEFAULT_BRANCH=(
      [chaba]="master" [ada-voice]="main"
      [sunsynk-card]="main" [mddb-fork]="main"
    )
  fi
}

_slug() { tr '[:upper:]' '[:lower:]' <<<"$1" | tr -cs 'a-z0-9' '-' | sed 's/^-//;s/-$//' | cut -c1-30; }

# job/<id> doc in the devin-handoff bank via board-api /memory write door.
mddb_job() { # id status summary question
  local id="$1" st="$2" summ="${3:-}" q="${4:-}"
  ID="$id" ST="$st" SUMM="$summ" Q="$q" HOSTN="$(hostname)" python3 - <<'PY' \
    | curl -sf -m 15 -X POST -H "Content-Type: application/json" -d @- \
      "${BOARD_API:-https://idc03.taila0626a.ts.net:10000}/memory" >/dev/null 2>&1
import json, os
from datetime import datetime, timezone
meta = {"kind": ["job"], "status": [os.environ["ST"]],
        "job_id": [os.environ["ID"]], "host": [os.environ["HOSTN"]],
        "ts": [datetime.now(timezone.utc).isoformat()],
        "subject": ["job-" + os.environ["ID"]],
        "source": ["agy-dispatch"], "written_by": ["agy-dispatch"],
        "executor": ["antigravity"], "scope": ["tony"], "bank": ["devin-handoff"]}
if os.environ.get("Q"):
    meta["question"] = [os.environ["Q"]]
body = f"Job {os.environ['ID']} on {os.environ['HOSTN']} (antigravity): {os.environ['ST']}."
if os.environ.get("Q"):
    body += f"\n\nNeeds input: {os.environ['Q']}"
if os.environ.get("SUMM"):
    body += f"\n\n{os.environ['SUMM']}"
print(json.dumps({"op": "put", "bank": "devin-handoff",
                  "key": "job/" + os.environ["ID"], "lang": "en",
                  "contentMd": body, "meta": meta,
                  "confirmed": True, "tool": "agy-dispatch",
                  "from": "chaba"}))
PY
  return 0
}

_meta_get() { python3 -c "import json,sys;print(json.load(open('$1')).get('$2') or '')"; }

_meta_write() { # dir repo worktree branch unit default_branch
  python3 - "$1" "$2" "$3" "$4" "$5" "$6" <<'PY'
import json, os, sys
from datetime import datetime, timezone
d, repo, wt, branch, unit, dbranch = sys.argv[1:7]
meta = {
    "repo": repo,
    "worktree": wt,
    "branch": branch,
    "unit": unit,
    "default_branch": dbranch,
    "base": f"origin/{dbranch}" if dbranch else "",
    "executor": "antigravity",
    "agent": "antigravity-cli",
    "auth_mode": os.environ.get("AGY_AUTH_MODE_EFFECTIVE", "api_key"),
    "model": os.environ.get("AGY_MODEL_EFFECTIVE", ""),
    "permission_mode": os.environ.get("AGY_PERMISSION_MODE_EFFECTIVE", ""),
    "started_at": datetime.now(timezone.utc).isoformat(),
}
json.dump(meta, open(f"{d}/meta.json", "w"), indent=1)
PY
}

# Prepare a key file path without passing secret values through systemd argv.
# Sets _RESOLVED_KEY_FILE and _EPHEMERAL_KEY_FILE.
_prepare_auth_key_file() { # task_dir
  local task_dir="$1"
  _RESOLVED_KEY_FILE=""
  _EPHEMERAL_KEY_FILE="0"
  [[ $AUTH_MODE == "api_key" ]] || return 0

  local kf=""
  kf="$(_resolve_key_file || true)"
  if [[ -n $kf ]]; then
    if ! _key_file_has_gemini_key "$kf"; then
      echo "error: AGY key file '$kf' is missing, unreadable, or lacks a non-empty GEMINI_API_KEY=" >&2
      exit 1
    fi
    _RESOLVED_KEY_FILE="$kf"
    return 0
  fi

  if [[ -n ${GEMINI_API_KEY:-} ]]; then
    local tmp="$task_dir/.agy-key.env"
    umask 077
    printf 'GEMINI_API_KEY=%q\n' "$GEMINI_API_KEY" > "$tmp"
    chmod 600 "$tmp"
    _RESOLVED_KEY_FILE="$tmp"
    _EPHEMERAL_KEY_FILE="1"
    return 0
  fi

  echo "error: AGY_AUTH_MODE=api_key but no readable key file (AGY_API_KEY_FILE / ~/.config/secrets/agy-gemini.env / ~/.config/secrets/ada-pi-pwa.env) and GEMINI_API_KEY is unset" >&2
  exit 1
}

_agy_run() { # unit worktree prompt_file [extra-args...]
  local unit="$1" wt="$2" prompt="$3"; shift 3
  local task_dir
  task_dir="$(dirname "$prompt")"
  local settings_json
  settings_json="$(_build_settings_json)"
  _prepare_auth_key_file "$task_dir"

  local -a data_dir_env=()
  local data_dir="${CHABA_DATA_DIR:-$HOME/CascadeProjects/chaba-data}"
  [ -d "$data_dir" ] && data_dir_env=(--setenv=DATA_DIR="$data_dir")

  # shellcheck disable=SC2086
  systemd-run --user --unit="$unit" --working-directory="$wt" --collect \
    ${DISPATCH_UNIT_PROPS:-} \
    --setenv=HOME="$HOME" --setenv=PATH="$PATH" \
    --setenv=AGY_BIN="$AGY_BIN" \
    ${data_dir_env[@]+"${data_dir_env[@]}"} \
    --setenv=AGY_AUTH_MODE_EFFECTIVE="$AUTH_MODE" \
    --setenv=AGY_KEY_FILE="$_RESOLVED_KEY_FILE" \
    --setenv=AGY_EPHEMERAL_KEY_FILE="$_EPHEMERAL_KEY_FILE" \
    --setenv=AGY_GEMINI_BASE_URL_EFFECTIVE="$AGY_GEMINI_BASE_URL" \
    --setenv=AGY_SETTINGS_JSON="$settings_json" \
    --setenv=AGY_PERMISSION_MODE_EFFECTIVE="$PERMISSION_MODE" \
    --setenv=AGY_SANDBOX_EFFECTIVE="$AGY_SANDBOX" \
    --setenv=AGY_TIMEOUT_EFFECTIVE="$AGY_TIMEOUT" \
    --setenv=AGY_MODEL_EFFECTIVE="$MODEL" \
    --setenv=AGY_EFFORT_EFFECTIVE="$EFFORT" \
    --setenv=PROMPT_FILE="$prompt" --setenv=TASK_DIR="$task_dir" \
    /bin/bash -c '
      # systemd expands dollar-vars in the unit command line BEFORE
      # bash sees it — every shell dollar must be written $$ or it
      # resolves against the unit env.
      cleanup() {
        if [ "$$AGY_EPHEMERAL_KEY_FILE" = "1" ] && [ -n "$$AGY_KEY_FILE" ]; then
          rm -f "$$AGY_KEY_FILE"
        fi
      }
      trap cleanup EXIT

      if [ "$$AGY_AUTH_MODE_EFFECTIVE" = "api_key" ]; then
        if [ -z "$$AGY_KEY_FILE" ] || [ ! -r "$$AGY_KEY_FILE" ]; then
          echo "error: AGY_KEY_FILE unreadable inside unit" >&2
          echo 1 > "$$TASK_DIR/exit_code"
          exit 1
        fi
        set -a
        # shellcheck disable=SC1090
        . "$$AGY_KEY_FILE"
        set +a
        if [ -z "$${GEMINI_API_KEY:-}" ]; then
          echo "error: GEMINI_API_KEY empty after sourcing AGY_KEY_FILE" >&2
          echo 1 > "$$TASK_DIR/exit_code"
          exit 1
        fi
        if [ -n "$$AGY_GEMINI_BASE_URL_EFFECTIVE" ]; then
          export GOOGLE_GEMINI_BASE_URL="$$AGY_GEMINI_BASE_URL_EFFECTIVE"
        else
          unset GOOGLE_GEMINI_BASE_URL
        fi
      else
        unset GOOGLE_GEMINI_BASE_URL
      fi

      args=(--no-server --output-format stream-json --settings "$$AGY_SETTINGS_JSON")
      case "$$AGY_PERMISSION_MODE_EFFECTIVE" in
        bypassPermissions) args+=(--dangerously-skip-permissions) ;;
        auto)              args+=(--mode auto --sandbox) ;;
        accept-edits)      args+=(--mode accept-edits) ;;
      esac
      if [ "$$AGY_SANDBOX_EFFECTIVE" = "1" ] && [ "$$AGY_PERMISSION_MODE_EFFECTIVE" != "auto" ]; then
        args+=(--sandbox)
      fi
      [ -n "$$AGY_TIMEOUT_EFFECTIVE" ] && args+=(--print-timeout "$$AGY_TIMEOUT_EFFECTIVE")
      [ -n "$$AGY_MODEL_EFFECTIVE" ] && args+=(--model "$$AGY_MODEL_EFFECTIVE")
      [ -n "$$AGY_EFFORT_EFFECTIVE" ] && args+=(--effort "$$AGY_EFFORT_EFFECTIVE")

      PROMPT="$$(cat "$$PROMPT_FILE")"
      rc=0
      "$$AGY_BIN" -p "$$PROMPT" "$${args[@]}" "$$@" 2>&1 \
        | tee -a "$$TASK_DIR/transcript.jsonl"
      rc=$${PIPESTATUS[0]}

      # agy can exit 0 on a terminal ERROR result envelope; enforce non-zero exit.
      if [ "$$rc" -eq 0 ] && [ -f "$$TASK_DIR/transcript.jsonl" ]; then
        if ! python3 - "$$TASK_DIR/transcript.jsonl" <<'\''PY'\''
import json, sys
last_status = None
try:
    for line in open(sys.argv[1], errors="replace"):
        line = line.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except Exception:
            continue
        if ev.get("event") == "result":
            res = ev.get("result") or {}
            if "status" in res:
                last_status = res.get("status")
        elif ev.get("type") == "result" and "status" in ev:
            last_status = ev.get("status")
except OSError:
    pass
sys.exit(0 if last_status in (None, "SUCCESS") else 1)
PY
        then
          rc=1
        fi
      fi
      echo "$$rc" > "$$TASK_DIR/exit_code"
      exit "$$rc"' _ "$@"
}

cmd_preflight() {
  _require_agy_bin
  if [[ $AUTH_MODE == "api_key" ]]; then
    local kf=""
    kf="$(_resolve_key_file || true)"
    if [[ -n $kf ]]; then
      if ! _key_file_has_gemini_key "$kf"; then
        echo "fail auth_mode=api_key bin=$AGY_BIN key_file=$kf reason=missing_or_empty_GEMINI_API_KEY" >&2
        exit 1
      fi
      echo "ok auth_mode=api_key bin=$AGY_BIN key_file=$kf model=$MODEL"
      return 0
    fi
    if [[ -n ${GEMINI_API_KEY:-} ]]; then
      echo "ok auth_mode=api_key bin=$AGY_BIN key_source=env model=$MODEL"
      return 0
    fi
    echo "fail auth_mode=api_key bin=$AGY_BIN reason=no_key_file_or_env" >&2
    exit 1
  fi
  echo "ok auth_mode=account bin=$AGY_BIN model=$MODEL"
}

cmd_start() {
  _require_agy_bin
  _load_repos
  local repo="${1:?repo required}"; shift
  local task="$*"
  [[ -n $task ]] || { echo "usage: agy-dispatch start <repo> \"<task>\"" >&2; exit 2; }
  local root="${REPOS[$repo]:-}"
  [[ -n $root && -d $root ]] || { echo "unknown repo '$repo' (allowed: ${!REPOS[*]})" >&2; exit 1; }
  # Validate auth before creating a worktree or task dir.
  if [[ $AUTH_MODE == "api_key" ]]; then
    local kf=""
    kf="$(_resolve_key_file || true)"
    if [[ -n $kf ]]; then
      _key_file_has_gemini_key "$kf" || {
        echo "error: AGY key file '$kf' is missing, unreadable, or lacks a non-empty GEMINI_API_KEY=" >&2
        exit 1
      }
    elif [[ -z ${GEMINI_API_KEY:-} ]]; then
      echo "error: AGY_AUTH_MODE=api_key but no readable key file (AGY_API_KEY_FILE / ~/.config/secrets/agy-gemini.env / ~/.config/secrets/ada-pi-pwa.env) and GEMINI_API_KEY is unset" >&2
      exit 1
    fi
  fi

  local dbranch="${REPO_DEFAULT_BRANCH[$repo]:-}"
  if [[ -z $dbranch ]]; then
    dbranch="$(git -C "$root" symbolic-ref --quiet --short \
      refs/remotes/origin/HEAD 2>/dev/null || true)"; dbranch="${dbranch#origin/}"
  fi
  : "${dbranch:=master}"
  git -C "$root" fetch -q origin "$dbranch" >/dev/null 2>&1 \
    || echo "warn: fetch origin/$dbranch failed — using last-fetched ref" >&2
  local base="origin/$dbranch"
  git -C "$root" rev-parse --verify --quiet "$base" >/dev/null || {
    if git -C "$root" rev-parse --verify --quiet "$dbranch" >/dev/null; then
      echo "warn: no $base — basing on local $dbranch" >&2; base="$dbranch"
    else
      echo "no $base in $root — cannot cut worktree from default branch" >&2
      exit 1
    fi
  }
  local id="$(date +%Y%m%d-%H%M%S)-$(_slug "$task")"
  local wt="$HOME/CascadeProjects/dispatch-wt-$id"
  local dir="$DISPATCH_DIR/tasks/$id"
  mkdir -p "$dir"
  git -C "$root" worktree add "$wt" -b "dispatch/$id" "$base" >/dev/null 2>&1 || {
    echo "worktree failed for $root (base $base)" >&2; exit 1; }
  cat > "$dir/prompt.txt" <<EOF
You are running unattended via agy-dispatch (a headless, user-triggered
Antigravity CLI session). Work only inside this worktree. Do not commit to
the default branch, do not push, and do not deploy unless the task
explicitly says so. Do not touch ~/CascadeProjects/chaba,
~/CascadeProjects/chaba-tony-dell, or docs/ssot/kanban/cards/*.yml.
When finished, write your final summary to ./dispatch-outcome-$id.md in
this worktree (what changed or was found, the result, how to verify), then
end with the same one-paragraph summary as your last message. The
per-session name is deliberate — a shared dispatch-outcome.md conflicts on
every merge.
If you are blocked and need a decision from the user, write your question to
\$TASK_DIR/needs-input.txt (first line: one-line question, then context) and
stop — the operator is notified and can resume you with an answer.
If you raised a question and kept working, the reply may arrive while you
run: answers are appended to \$TASK_DIR/answers.jsonl (one JSON object per
line: {at, card, from, kind, request_id, answer}). Check it before finishing.
Lines may also carry kind:"comment" (card comms — Tony's notes, Ada's
[opinion] takes); weigh them as review input — request_id/answer lines
stay the authoritative answer channel.
If the work produces a decision, runbook, or new infra, write it to
docs/ssot/jobs/<domain>/<date>-<slug>.yml or reports/ before ending —
leave a trail.
Session-end durable-pointer contract: before ending, this session MUST
leave a durable pointer (repo commit, card comms via board-api /comment,
or focus-inbox entry via /inbox); MDDB-only writes are index, not store.

Task: $task
EOF
  export AGY_AUTH_MODE_EFFECTIVE="$AUTH_MODE" \
         AGY_MODEL_EFFECTIVE="$MODEL" \
         AGY_PERMISSION_MODE_EFFECTIVE="$PERMISSION_MODE"
  _agy_run "devin-task-$id" "$wt" "$dir/prompt.txt"
  _meta_write "$dir" "$repo" "$wt" "dispatch/$id" "devin-task-$id" "$dbranch"
  mddb_job "$id" "running" "$task" &
  echo "$id"
}

# session/conversation id for followup: last conversation_id in stream transcript
_session_id() { # task_dir
  python3 - "$1/transcript.jsonl" <<'PY' 2>/dev/null || true
import json, sys
sid = ""
try:
    for line in open(sys.argv[1], errors="replace"):
        line = line.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except Exception:
            continue
        cid = ev.get("conversation_id") or (ev.get("result") or {}).get("conversation_id") or ev.get("session_id")
        if cid:
            sid = cid
except OSError:
    pass
print(sid)
PY
}

cmd_status() {
  local only="${1:-}"
  local d id unit state result ts repo
  for d in "$DISPATCH_DIR"/tasks/*/; do
    [[ -d $d ]] || continue
    id=$(basename "$d")
    [[ -n $only && $id != "$only" ]] && continue
    local ex
    ex=$(_meta_get "$d/meta.json" executor 2>/dev/null || true)
    [[ $ex == "antigravity" ]] || continue
    unit="devin-task-$id"
    state=$(systemctl --user show "$unit" -p ActiveState --value 2>/dev/null || true)
    result=$(systemctl --user show "$unit" -p Result --value 2>/dev/null || true)
    repo=$(_meta_get "$d/meta.json" repo 2>/dev/null || true)
    ts=$(stat -c %y "$d/transcript.jsonl" 2>/dev/null | cut -d. -f1 || true)
    printf '%-42s %-8s %-10s repo=%-14s transcript=%s\n' \
      "$id" "${state:-gone}" "${result:--}" "${repo:-?}" "${ts:-never}"
  done
}

cmd_followup() {
  _require_agy_bin
  local id="${1:?id required}"; shift
  local msg="$*"
  [[ -n $msg ]] || { echo "usage: agy-dispatch followup <id> \"<msg>\"" >&2; exit 2; }
  local d="$DISPATCH_DIR/tasks/$id" wt n sid
  [[ -d $d ]] || { echo "no task $id" >&2; exit 1; }
  wt=$(_meta_get "$d/meta.json" worktree)
  sid=$(_session_id "$d")
  rm -f "$d/needs-input.txt"
  n=$(( $(find "$d" -name 'fu-*.txt' | wc -l) + 1 ))
  printf '%s\n' "$msg" > "$d/fu-$n.txt"
  if [[ -n $sid ]]; then
    _agy_run "devin-task-$id-fu$n" "$wt" "$d/fu-$n.txt" -r "$sid"
  else
    _agy_run "devin-task-$id-fu$n" "$wt" "$d/fu-$n.txt" -c
  fi
  echo "followup $n sent to $id"
}

cmd_logs() { journalctl --user -u "devin-task-${1:?id required}*" --no-pager "${@:2}"; }
cmd_tail() { tail -n "${2:-40}" "$DISPATCH_DIR/tasks/${1:?id required}/transcript.jsonl"; }

case "${1:-}" in
  start)        shift; cmd_start "$@" ;;
  status)       shift; cmd_status "$@" ;;
  followup)     shift; cmd_followup "$@" ;;
  logs)         shift; cmd_logs "$@" ;;
  tail)         shift; cmd_tail "$@" ;;
  preflight)    shift; cmd_preflight "$@" ;;
  _session_id)  shift; _session_id "$@" ;;
  _settings)    shift; _build_settings_json ;;
  *) sed -n '2,35p' "$0"; exit 2 ;;
esac
