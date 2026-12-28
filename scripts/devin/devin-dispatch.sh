#!/usr/bin/env bash
# devin-dispatch — launch/track headless Devin CLI sessions on this host.
#
# Ada calls this over ssh (devin_dispatch tool). Each task gets a dedicated
# git worktree (AGENTS.md parallel-session rule) and a systemd --user unit
# so it survives ssh disconnects and is inspectable via systemctl/journalctl.
#
# Usage:
#   devin-dispatch start <repo> "<task>"     launch session, prints task id
#   devin-dispatch status [id]               list tasks / show one
#   devin-dispatch followup <id> "<msg>"     resume the session with a message
#   devin-dispatch resume <sid> ["<msg>"]    continue a STALE session (any
#                                          desktop/CLI session in sessions.db)
#                                          headlessly in its recorded cwd —
#                                          no worktree, wrap-up/research only
#   devin-dispatch logs <id>                 journal for the task's unit(s)
#   devin-dispatch tail <id>                 tail the exported transcript
#
# Repos are whitelisted in $DISPATCH_DIR/repos.conf (name path
# default_branch per line; scripts/devin/dispatch-repos.conf is the
# versioned copy). The built-in table below is the fallback when no
# repos.conf exists. Worktrees are always cut from origin/<default_branch>
# — never the checkout's current branch (a checkout parked on a stale
# branch used to poison every dispatch on that repo).
# Env: DISPATCH_PERMISSION_MODE (default smart), DISPATCH_DIR, DEVIN_BIN,
# DISPATCH_SANDBOX=1 (opt-in `devin --sandbox`; see _sandbox_scopes_write).
#
# Permission modes (devin --help): auto = read-only only, accept-edits =
# +workspace edits, smart = +model-judged actions, dangerous = all tools.
# For real build tasks use DISPATCH_PERMISSION_MODE=dangerous — 'smart'
# auto-rejects anything the fast model deems risky (curl/pytest/systemctl)
# and an unattended session just quits on rejection (seen 2026-09-23:
# doc-archive task died after two rejections). Worktree isolation +
# the no-push/no-deploy prompt rails are the real guardrails.
#
# Guardrail hook (DEV-1709 follow-up): cmd_start merges a PreToolUse hook
# into <worktree>/.devin/hooks.v1.json (never clobbering an existing hooks
# file) that runs scripts/devin/dispatch-guard-hook.py on exec calls and
# blocks push/deploy/tailscale/board-api-write/card-write/system-systemctl/
# unchecked-ansible commands. Off switch: DISPATCH_GUARD=off. Escape hatch:
# DISPATCH_GUARD_ALLOW=1 plus an approved-push marker file in the task dir.
# Full deny list, marker name and log location: the hook's docstring.
#
# Gotcha: worktrees are cut from origin/<default_branch> as last fetched —
# files committed on another host won't exist in the worktree until
# tony-dell pulls/fetches (cmd_start does a best-effort fetch first).
# Copy spec inputs into the worktree explicitly if they're unpushed.

set -euo pipefail

# Resolution order: env -> PATH -> ~/.local/bin -> bundled desktop binary.
# Non-login shells (systemd-run, ssh one-shots) don't carry ~/.local/bin in
# PATH, so command -v misses it and lands on the STALE bundled binary
# (mn01: 3000.2.17 — predates 'smart' mode and rejected dispatch jobs).
DEVIN_BIN="${DEVIN_BIN:-$(command -v devin 2>/dev/null \
  || { [ -x "$HOME/.local/bin/devin" ] && echo "$HOME/.local/bin/devin"; } \
  || echo /usr/share/devin-desktop/resources/app/extensions/windsurf/devin/bin/devin)}"
DISPATCH_DIR="${DISPATCH_DIR:-$HOME/.local/share/devin-dispatch}"
PERMISSION_MODE="${DISPATCH_PERMISSION_MODE:-smart}"
# Optional model override — kanban action.model / $DISPATCH_MODEL ->
# `devin -p --model <id>` (e.g. swe-2-medium; see `devin models list`).
MODEL="${DISPATCH_MODEL:-}"

# Executor/model contract (devin-executor-model-routing, DEV-0958): the
# devin CLI accepts only ids listed by `devin models list` — a litellm/*
# alias or stale pin dies inside the unit at launch ('Unknown model'),
# burning a claim and minutes of wall clock (the 2026-10-28 tony-macbook
# Cline/Nest dispatch died on litellm/or-claude-fable-5.1 pre-inference).
# _model_preflight validates BEFORE systemd-run so an unsupported string
# fails the claim fast, with the reason. DEVIN_MODEL_PREFLIGHT=0 is the
# ops escape hatch. Memoized per process (_MODEL_OK).
_MODEL_OK=""
_model_preflight() { # $1 = model id; rc 0 accept / 2 reject / 3 unverifiable
  local model="$1"
  [[ -z $model || $_MODEL_OK == "$model" ]] && return 0
  MODEL="$model" DEVIN_BIN="$DEVIN_BIN" python3 - <<'PY'
import json, os, re, subprocess, sys
model = os.environ.get("MODEL", "").strip()
binpath = os.environ.get("DEVIN_BIN") or "devin"

def _run(args):
    try:
        return subprocess.run([binpath] + args, capture_output=True,
                              text=True, timeout=90)
    except Exception:
        return None

def _accepted_from_json(text):
    """`devin models list --format json` -> (accepted ids, uid->tier)."""
    try:
        d = json.loads(text)
    except Exception:
        return None
    fams = d.get("families") if isinstance(d, dict) else None
    if not isinstance(fams, list):
        return None
    ok, tiers = set(), {}
    for f in fams:
        if not isinstance(f, dict):
            continue
        slug = str(f.get("slug") or "").strip()
        if slug:
            ok.add(slug)
        for al in f.get("aliases") or []:
            al = str(al).strip()
            if al:
                ok.add(al)
        for v in f.get("variants") or []:
            if not isinstance(v, dict):
                continue
            uid = str(v.get("model_uid") or "").strip()
            if uid:
                ok.add(uid)
                tiers[uid] = str(v.get("cost_tier") or "")
    return ok, tiers

def _accepted_from_text(text):
    """Text-table fallback for CLIs without --format json: family
    slugs from 'Name (slug)' headers, 'aliases:' lines, and the uid
    column of variant rows."""
    ok = set()
    for line in text.splitlines():
        m = re.match(r"^\S.*\(([^)\s]+)\)\s*$", line)
        if m:
            ok.add(m.group(1))
            continue
        m = re.match(r"^\s+aliases?:\s*(.+?)\s*$", line)
        if m:
            ok.update(x.strip() for x in m.group(1).split(",")
                      if x.strip())
            continue
        m = re.match(r"^\s{2,}([A-Za-z0-9][A-Za-z0-9._-]*)\s{2,}\S", line)
        if m:
            ok.add(m.group(1))
    return ok, {}

parsed = None
r = _run(["models", "list", "--format", "json"])
if r is not None and r.returncode == 0 and r.stdout.strip():
    parsed = _accepted_from_json(r.stdout)
if parsed is None:
    r = _run(["models", "list"])
    if r is None or r.returncode != 0 or not r.stdout.strip():
        sys.stderr.write(
            "devin-dispatch: cannot verify model %r — `%s models list` "
            "failed; refusing before systemd-run (DEVIN_MODEL_PREFLIGHT=0 "
            "overrides)\n" % (model, binpath))
        sys.exit(3)
    accepted, tiers = _accepted_from_text(r.stdout)
else:
    accepted, tiers = parsed
if model in accepted:
    tier = tiers.get(model, "")
    if tier and tier != "Free":
        sys.stderr.write(
            "devin-dispatch: note — %s is a billable devin model "
            "(cost_tier=%s); lane routing never auto-maps paid routes, "
            "so an explicit pin is the budget-approval path\n"
            % (model, tier))
    sys.exit(0)
sys.stderr.write(
    "devin-dispatch: model %r is not accepted by the devin CLI — "
    "`devin models list` has no such id (litellm/* aliases belong to "
    "the opencode/proxy executor). Refusing before systemd-run; fix "
    "action.model or the lane table.\n" % model)
sys.exit(2)
PY
  local rc=$?
  [[ $rc -eq 0 ]] && _MODEL_OK="$model"
  return "$rc"
}

# Fallback whitelist — canonical table is $DISPATCH_DIR/repos.conf
# (name path default_branch). Keep both in sync.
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
      [ada-pi]="$HOME/CascadeProjects/ada-voice"
      [sunsynk-card]="$HOME/CascadeProjects/sunsynk-power-flow-card"
      [mddb-fork]="$HOME/CascadeProjects/mddb-fork"
      [gods-eye-view]="$HOME/gods-eye-view"
    )
    REPO_DEFAULT_BRANCH=(
      [chaba]="master" [ada-voice]="main" [ada-pi]="main"
      [sunsynk-card]="main" [mddb-fork]="main" [gods-eye-view]="main"
    )
  fi
}
_load_repos

_slug() { tr '[:upper:]' '[:lower:]' <<<"$1" | tr -cs 'a-z0-9' '-' | sed 's/^-//;s/-$//' | cut -c1-30; }

# job/<id> doc in the devin-handoff bank — the shared job ledger Ada's
# devin_pending and the Report tab's dispatch layer read. Posted through
# the board-api /memory write door (SEC-2236): ada-ha-bank-devin-handoff
# is registry-governed write_policy=confirmed, so the service writer
# asserts confirmed. Best-effort.
mddb_job() { # id status summary question
  local id="$1" st="$2" summ="${3:-}" q="${4:-}"
  ID="$id" ST="$st" SUMM="$summ" Q="$q" HOSTN="$(hostname)" python3 - <<'PY' \
    | curl -sf -m 30 --retry 2 --retry-delay 2 -X POST \
      -H "Content-Type: application/json" -d @- \
      "${BOARD_API:-https://idc03.taila0626a.ts.net:10000}/memory" >/dev/null 2>&1
import json, os
from datetime import datetime, timezone
meta = {"kind": ["job"], "status": [os.environ["ST"]],
        "job_id": [os.environ["ID"]], "host": [os.environ["HOSTN"]],
        "ts": [datetime.now(timezone.utc).isoformat()],
        "subject": ["job-" + os.environ["ID"]],
        "source": ["devin-dispatch"], "written_by": ["devin-dispatch"],
        "scope": ["tony"], "bank": ["devin-handoff"]}
if os.environ.get("Q"):
    meta["question"] = [os.environ["Q"]]
body = f"Job {os.environ['ID']} on {os.environ['HOSTN']}: {os.environ['ST']}."
if os.environ.get("Q"):
    body += f"\n\nNeeds input: {os.environ['Q']}"
if os.environ.get("SUMM"):
    body += f"\n\n{os.environ['SUMM']}"
print(json.dumps({"op": "put", "bank": "devin-handoff",
                  "key": "job/" + os.environ["ID"], "lang": "en",
                  "contentMd": body, "meta": meta,
                  "confirmed": True, "tool": "devin-dispatch",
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
now = datetime.now(timezone.utc).isoformat()
meta = {"repo": repo, "worktree": wt, "branch": branch, "unit": unit,
        "default_branch": dbranch,
        "base": f"origin/{dbranch}" if dbranch else "",
        "permission_mode": "see prompt", "started_at": now}
# Executor contract (opencode-explicit-executor-routing): record who
# actually ran the work so dispatch_repos.session() and the close-out
# can prove it. Callers (kanban-dispatch, runner-agent) pass the card's
# declared contract via DISPATCH_* env; defaults are the plain devin
# executor. The devin CLI's default model is still a devin model, so
# provider is "devin" even when no model id is set.
model = os.environ.get("DISPATCH_MODEL", "")
executor = os.environ.get("DISPATCH_EXECUTOR", "") or "devin"
provider = os.environ.get("DISPATCH_PROVIDER") or \
    (model.split("/", 1)[0] if "/" in model else "devin")
meta["executor"] = executor
meta["card"] = os.environ.get("DISPATCH_CARD", "")
meta["provider"] = provider
meta["model"] = model
meta["profile"] = os.environ.get("DISPATCH_PROFILE", "")
if os.environ.get("DISPATCH_TARGET_HOST"):
    meta["target_host"] = os.environ["DISPATCH_TARGET_HOST"]
json.dump(meta, open(f"{d}/meta.json", "w"), indent=1)
# usage.json — the durable accounting surface. It exists even when the
# provider reports no usage (the contract fields ARE the evidence).
tid = d.rstrip("/").rsplit("/", 1)[-1]
usage = {"task_id": tid, "card": meta["card"], "unit": unit,
         "executor": executor, "provider": provider, "model": model,
         "profile": meta["profile"], "started_at": now}
json.dump(usage, open(f"{d}/usage.json", "w"), indent=1)
PY
}

# SEC-2125 (card nesttools-devin-mcp-tighten-allowlists): unattended
# dispatch sessions get the tightened MCP surface via a project-scope
# shadow. Devin merges .devin/mcp_config*.json mcpServers BY NAME over
# ~/.config/devin/mcp_config.json (project > user), so pointing a key at
# mcp-allowlist.py + a tightened allowfile replaces that server for this
# worktree only — interactive sessions keep the full surface.
#
# Shadow map: server key -> allowlist file in ~/.config/devin/mcp-scripts/.
# A key is shadowed only when (a) it exists in the user mcp_config and
# (b) the allowlist file is deployed on this host — hosts without the
# files (mn01 has no devin mcp_config at all) are untouched.
#
# .devin/mcp_config.local.json is covered by .git/info/exclude and the
# dispatch session itself is permission-blocked from writing it (verified
# 2026-12-09), so the shadow cannot be self-removed mid-run. Never fatal:
# a shadow failure must not block a dispatch.
_mcp_shadow_write() { # worktree
  local wt="$1"
  [ -d "$wt" ] || return 0
  python3 - "$wt" <<'PY' || echo "warn: mcp shadow write failed for $wt" >&2
import json, os, sys
wt = sys.argv[1]
home = os.path.expanduser("~")
msdir = os.path.join(home, ".config/devin/mcp-scripts")
usercfg_path = os.path.join(home, ".config/devin/mcp_config.json")
SHADOW = {
    # RCE-grade full mcp-debug -> audited OPS-0902 8-tool read-only set
    "mcp-debug": "allowlist.mcp-debug-readonly.json",
    # playlive minus playlive_eval (arbitrary JS in logged-in profiles)
    "playlive": "allowlist.playlive-unattended.json",
    # doc-archive door: unattended dispatches get reads only —
    # drive_update + gmail_send stay interactive/owner-tier
    # (card nesttools-gmail-gdrive-door-for-non-ada-bb4c2c)
    "doc-archive": "allowlist.doc-archive-readonly.json",
}
try:
    user_keys = set(json.load(open(usercfg_path)).get("mcpServers", {}))
except Exception:
    user_keys = set()
servers = {}
for key, allowfile in SHADOW.items():
    af = os.path.join(msdir, allowfile)
    if key in user_keys and os.path.isfile(af) and \
            os.path.isfile(os.path.join(msdir, "mcp-allowlist.py")):
        servers[key] = {
            "command": "/usr/bin/python3",
            "args": [os.path.join(msdir, "mcp-allowlist.py"),
                     "--allowfile", af],
        }
if not servers:
    sys.exit(0)
devin_dir = os.path.join(wt, ".devin")
os.makedirs(devin_dir, exist_ok=True)
out = os.path.join(devin_dir, "mcp_config.local.json")
with open(out, "w") as f:
    json.dump({"mcpServers": servers}, f, indent=2)
    f.write("\n")
print(f"mcp shadow: {sorted(servers)} -> {out}")
PY
}

# --- Dispatch guardrail (DEV-1709 follow-up) ------------------------------
# Devin hooks are config-only (probe 2026-12-19): .devin/hooks.v1.json in the
# worktree, PreToolUse exit 2 blocks the tool call. The guard script lives in
# the chaba checkout; the installed ~/.local/bin/devin-dispatch copy has no
# sibling script, so the canonical-checkout fallbacks below cover it.
_guard_hook_path() {
  local self_dir c
  self_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  for c in "$self_dir/dispatch-guard-hook.py" \
           "$HOME/.local/bin/dispatch-guard-hook" \
           "$HOME/CascadeProjects/chaba/scripts/devin/dispatch-guard-hook.py" \
           "$HOME/CascadeProjects/chaba-tony-dell/scripts/devin/dispatch-guard-hook.py"; do
    [ -f "$c" ] && { printf '%s\n' "$c"; return 0; }
  done
  return 1
}

# Keep the harness-written hooks file out of the dispatch branch. The exclude
# file is shared by every worktree of the repo, so the append is idempotent.
_git_exclude_add() { # worktree pattern
  local wt="$1" pat="$2" excl
  excl="$(git -C "$wt" rev-parse --path-format=absolute --git-path info/exclude 2>/dev/null \
          || git -C "$wt" rev-parse --git-path info/exclude 2>/dev/null || true)"
  [ -n "$excl" ] || return 0
  case "$excl" in /*) ;; *) excl="$wt/$excl" ;; esac
  grep -qxF "$pat" "$excl" 2>/dev/null || echo "$pat" >> "$excl"
}

_dispatch_guard_write() { # worktree
  local wt="$1" guard
  [ -d "$wt" ] || return 0
  if [ "${DISPATCH_GUARD:-on}" = off ]; then
    echo "dispatch-guard: disabled via DISPATCH_GUARD=off" >&2
    return 0
  fi
  guard="$(_guard_hook_path)" || {
    echo "warn: dispatch-guard hook script not found — dispatch continues unguarded" >&2
    return 0
  }
  python3 "$guard" --install "$wt" \
    || echo "warn: dispatch-guard wiring failed for $wt" >&2
  _git_exclude_add "$wt" '.devin/hooks.v1.json'
}

# --- Optional OS sandbox (DISPATCH_SANDBOX=1) ------------------------------
# `devin --sandbox` runs exec tool calls inside a bwrap+seccomp sandbox
# (fail-closed when bwrap/socat are missing). Verified 2026-12-28 (card
# devin-sandbox-partial-containment-acp-review-blocked, probes on
# tony-dell 3000.18.13):
#   * sandbox sessions offer ONLY permission-mode autonomous — the script
#     overrides PERMISSION_MODE when the flag is on;
#   * writable paths = workspace + granted Write() scopes, so we pre-grant
#     the worktree, the task dir and the git dirs via
#     .devin/config.local.json (gitignored, project-local);
#   * /tmp inside the sandbox is the HOST /tmp (shared) — and systemd
#     namespace properties (PrivateTmp, TemporaryFileSystem,
#     PrivateDevices, PrivateNetwork) ALL break bwrap's userns creation on
#     Ubuntu (apparmor_restrict_unprivileged_userns=1), so sandboxed units
#     must NOT get *Private* props via DISPATCH_UNIT_PROPS;
#   * hosts without bwrap+socat (con01, idc02, idc03 as of 2026-12-28)
#     hard-fail — the preflight below refuses the launch instead.
# Extra write scopes: DISPATCH_SANDBOX_EXTRA_SCOPES="Write(/a/**) Write(/b)".
_sandbox_scopes_write() { # worktree taskdir
  local wt="$1" taskdir="$2"
  [ -d "$wt" ] || return 0
  # Never write .devin/config.local.json into $HOME, /, or a non-repo dir —
  # a `resume` session's cwd can be anything and a stray config there would
  # leak Write() scopes into unrelated future sessions.
  local wt_real home_real
  wt_real="$(cd "$wt" && pwd -P)"
  home_real="$(cd "$HOME" && pwd -P)"
  if [ "$wt_real" = "$home_real" ] || [ "$wt_real" = "/" ]; then
    return 0
  fi
  [ -e "$wt_real/.git" ] || return 0
  DISPATCH_SANDBOX_EXTRA_SCOPES="${DISPATCH_SANDBOX_EXTRA_SCOPES:-}" \
    python3 - "$wt" "$taskdir" <<'PY' || \
    echo "warn: sandbox scope write failed for $wt" >&2
import json, os, subprocess, sys
wt, taskdir = sys.argv[1], sys.argv[2]

def _git(*args):
    try:
        r = subprocess.run(["git", "-C", wt] + list(args),
                           capture_output=True, text=True, timeout=15)
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""

paths = [wt, taskdir]
for args in (["rev-parse", "--absolute-git-dir"],
             ["rev-parse", "--path-format=absolute", "--git-common-dir"]):
    p = _git(*args)
    if p:
        paths.append(os.path.realpath(p))
scopes = ["Write(%s/**)" % p for p in dict.fromkeys(paths)]
extra = os.environ.get("DISPATCH_SANDBOX_EXTRA_SCOPES", "")
scopes += [s for s in extra.split() if s.startswith("Write(")]
if not scopes:
    sys.exit(0)

cfg_path = os.path.join(wt, ".devin", "config.local.json")
data = {}
if os.path.exists(cfg_path):
    try:
        data = json.load(open(cfg_path))
    except Exception:
        data = {}
if not isinstance(data, dict):
    data = {}
perms = data.setdefault("permissions", {})
if not isinstance(perms, dict):
    perms = data["permissions"] = {}
allow = perms.setdefault("allow", [])
if not isinstance(allow, list):
    allow = perms["allow"] = []
added = [s for s in scopes if s not in allow]
allow.extend(added)
os.makedirs(os.path.dirname(cfg_path), exist_ok=True)
tmp = cfg_path + ".tmp"
with open(tmp, "w") as f:
    json.dump(data, f, indent=2)
    f.write("\n")
os.replace(tmp, cfg_path)
if added:
    print("sandbox scopes: +%s -> %s" % (added, cfg_path))
PY
  # Keep the harness-written local config out of the dispatch branch
  # (same .git/info/exclude mechanism as hooks.v1.json).
  _git_exclude_add "$wt" '.devin/config.local.json'
}

_devin_run() { # unit worktree prompt_file extra-args...
  local unit="$1" wt="$2" prompt="$3"; shift 3
  # Model preflight BEFORE systemd-run (devin-executor-model-routing):
  # an id `devin models list` doesn't know dies inside the unit at
  # launch — refuse the claim fast instead. DEVIN_MODEL_PREFLIGHT=0
  # is the ops escape hatch.
  if [[ -n ${MODEL:-} && ${DEVIN_MODEL_PREFLIGHT:-1} != 0 ]]; then
    _model_preflight "$MODEL" || exit $?
  fi
  # No positional PATH arg: --print mode rejects it; --working-directory
  # already sets the session workspace.
  # The unit runs under --collect: when it finishes, systemd unloads it and
  # the Result field is gone (user journal doesn't retain Succeeded/Failed
  # lines here). Wrap the run so the real exit code lands in the task dir —
  # devin-dispatch-watch reads it to report the true outcome.
  # DISPATCH_UNIT_PROPS: extra systemd-run properties, e.g.
  #   "--property=CPUWeight=30 --property=IOWeight=30" to deprioritize
  #   sessions on an interactive host (keeps the desktop responsive).
  # systemd expands ${VAR} in ExecStart itself — ${PIPESTATUS[0]} was
  # swallowed here ("Invalid environment variable name ... PIPESTATUS[0]")
  # so the real pipeline status was lost. Use pipefail + $? instead
  # (probe-verified on idc02 2026-11-21: a failing pipeline yields rc=7).
  # Shared data tier (card ops-shared-data-tier): when this host's
  # ~/CascadeProjects/chaba-data exists (populated nightly by
  # chaba-data-sync), export DATA_DIR so the session consumes the
  # read-only mirror of gitignored lab datasets instead of re-staging
  # them. Hosts without the tier export nothing — the DATA_TIER prompt
  # block (dispatch_task.py) tells sessions to pull live instead.
  local -a data_dir_env=()
  local data_dir="${CHABA_DATA_DIR:-$HOME/CascadeProjects/chaba-data}"
  [ -d "$data_dir" ] && data_dir_env=(--setenv=DATA_DIR="$data_dir")
  # DISPATCH_SANDBOX=1 -> `devin --sandbox` (bwrap+seccomp). See the
  # _sandbox_scopes_write comment for the verified contract. TMPDIR and
  # XDG_CACHE_HOME are redirected into the task dir so package/build
  # caches stay inside the granted Write() scopes instead of hitting
  # read-only $HOME inside the sandbox.
  local -a sandbox_env=()
  if [ "${DISPATCH_SANDBOX:-0}" = "1" ]; then
    command -v bwrap >/dev/null 2>&1 && command -v socat >/dev/null 2>&1 || {
      echo "devin-dispatch: DISPATCH_SANDBOX=1 but bwrap/socat missing on this host — refusing (sandbox fails closed)" >&2
      exit 1
    }
    local task_dir; task_dir="$(dirname "$prompt")"
    mkdir -p "$task_dir/tmp" "$task_dir/xdg-cache"
    _sandbox_scopes_write "$wt" "$task_dir"
    # Sandbox sessions only offer permission-mode autonomous.
    PERMISSION_MODE="autonomous"
    sandbox_env=(--setenv=DEVIN_SANDBOX=1 \
                 --setenv=TMPDIR="$task_dir/tmp" \
                 --setenv=XDG_CACHE_HOME="$task_dir/xdg-cache")
  fi
  # shellcheck disable=SC2086
  systemd-run --user --unit="$unit" --working-directory="$wt" --collect \
    ${DISPATCH_UNIT_PROPS:-} \
    --setenv=HOME="$HOME" --setenv=PATH="$PATH" \
    --setenv=DEVIN_BIN="$DEVIN_BIN" --setenv=PERMISSION_MODE="$PERMISSION_MODE" \
    ${sandbox_env[@]+"${sandbox_env[@]}"} \
    ${DISPATCH_GUARD:+--setenv=DISPATCH_GUARD="$DISPATCH_GUARD"} \
    ${DISPATCH_GUARD_ALLOW:+--setenv=DISPATCH_GUARD_ALLOW="$DISPATCH_GUARD_ALLOW"} \
    ${MODEL:+--setenv=DEVIN_MODEL="$MODEL"} \
    ${data_dir_env[@]+"${data_dir_env[@]}"} \
    --setenv=PROMPT="$prompt" --setenv=TASK_DIR="$(dirname "$prompt")" \
    ${DISPATCH_RETRY_MAX:+--setenv=DISPATCH_RETRY_MAX="$DISPATCH_RETRY_MAX"} \
    ${DISPATCH_RETRY_SLEEP:+--setenv=DISPATCH_RETRY_SLEEP="$DISPATCH_RETRY_SLEEP"} \
    /bin/bash -c 'set -o pipefail; attempt=1; max="${DISPATCH_RETRY_MAX:-3}"; \
      while :; do \
        rc=0; \
        "$DEVIN_BIN" -p --permission-mode "$PERMISSION_MODE" \
          ${DEVIN_SANDBOX:+--sandbox} \
          ${DEVIN_MODEL:+--model "$DEVIN_MODEL"} \
          --respect-workspace-trust false --prompt-file "$PROMPT" "$@" \
          2>&1 | tee "$TASK_DIR/run.$attempt.log"; \
        rc=$?; \
        [ "$rc" -eq 0 ] && break; \
        if [ "$attempt" -ge "$max" ] || \
           ! grep -qiE "rate.?limit|retryable\" *: *true|errorKind\" *: *\"unavailable\"" \
             "$TASK_DIR/run.$attempt.log" 2>/dev/null; then break; fi; \
        attempt=$((attempt+1)); \
        echo "devin-dispatch: transient provider error — retry $attempt/$max in ${DISPATCH_RETRY_SLEEP:-45}s" >&2; \
        sleep "${DISPATCH_RETRY_SLEEP:-45}"; \
      done; \
      echo "$rc" > "$TASK_DIR/exit_code"; exit "$rc"' _ "$@"
}

cmd_start() {
  local repo="${1:?repo required}"; shift
  local task="$*"
  [[ -n $task ]] || { echo "usage: devin-dispatch start <repo> \"<task>\"" >&2; exit 2; }
  # Preflight before the worktree exists — a rejected model must not
  # leave a stray dispatch-wt-*/dispatch/* pair behind.
  if [[ -n ${MODEL:-} && ${DEVIN_MODEL_PREFLIGHT:-1} != 0 ]]; then
    _model_preflight "$MODEL" || exit $?
  fi
  # Same fail-fast for DISPATCH_SANDBOX before the worktree exists —
  # _devin_run re-checks, but a refusal there would strand the worktree.
  if [ "${DISPATCH_SANDBOX:-0}" = "1" ]; then
    command -v bwrap >/dev/null 2>&1 && command -v socat >/dev/null 2>&1 || {
      echo "devin-dispatch: DISPATCH_SANDBOX=1 but bwrap/socat missing on this host — refusing (sandbox fails closed)" >&2
      exit 1
    }
  fi
  local root="${REPOS[$repo]:-}"
  [[ -n $root && -d $root ]] || { echo "unknown repo '$repo' (allowed: ${!REPOS[*]})" >&2; exit 1; }
  # Canonical base: origin/<default_branch>, never the checkout's current
  # branch. Fall back to origin/HEAD symref, then local <default>.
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
  _mcp_shadow_write "$wt"
  _dispatch_guard_write "$wt"
  cat > "$dir/prompt.txt" <<EOF
You are running unattended via devin-dispatch (a headless, user-triggered
session). Work only inside this worktree. Do not commit to the default
branch, do not push, and do not deploy unless the task explicitly says so.
Access outside this worktree may be rejected, and in this mode a rejected
tool call ends the session — keep everything inside the worktree.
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

Task: $task
EOF
  _devin_run "devin-task-$id" "$wt" "$dir/prompt.txt" \
    --export "$dir/transcript.json"
  _meta_write "$dir" "$repo" "$wt" "dispatch/$id" "devin-task-$id" "$dbranch"
  mddb_job "$id" "running" "$task" &
  echo "$id"
}

cmd_status() {
  local only="${1:-}"
  local d id unit state result ts repo
  for d in "$DISPATCH_DIR"/tasks/*/; do
    [[ -d $d ]] || continue
    id=$(basename "$d")
    [[ -n $only && $id != "$only" ]] && continue
    unit="devin-task-$id"
    state=$(systemctl --user show "$unit" -p ActiveState --value 2>/dev/null || true)
    result=$(systemctl --user show "$unit" -p Result --value 2>/dev/null || true)
    repo=$(_meta_get "$d/meta.json" repo 2>/dev/null || true)
    ts=$(stat -c %y "$d/transcript.json" 2>/dev/null | cut -d. -f1 || true)
    printf '%-42s %-8s %-10s repo=%-14s transcript=%s\n' \
      "$id" "${state:-gone}" "${result:--}" "${repo:-?}" "${ts:-never}"
  done
}

cmd_followup() {
  local id="${1:?id required}"; shift
  local msg="$*"
  [[ -n $msg ]] || { echo "usage: devin-dispatch followup <id> \"<msg>\"" >&2; exit 2; }
  local d="$DISPATCH_DIR/tasks/$id" wt n
  [[ -d $d ]] || { echo "no task $id" >&2; exit 1; }
  wt=$(_meta_get "$d/meta.json" worktree)
  # A follow-up answers the pending question — clear the marker so the watch
  # reports the next completion on its own terms.
  rm -f "$d/needs-input.txt"
  n=$(( $(find "$d" -name 'fu-*.txt' | wc -l) + 1 ))
  printf '%s\n' "$msg" > "$d/fu-$n.txt"
  _devin_run "devin-task-$id-fu$n" "$wt" "$d/fu-$n.txt" \
    -c --export "$d/transcript.json"
  echo "followup $n sent to $id"
}

# resume <session-id> ["<message>"] — continue an EXISTING (e.g. stale
# desktop) session headlessly in its recorded working dir. No worktree —
# for wrap-up/research sessions only; code work should be redispatched
# with `start`. Same unit/transcript/registry pipeline as start, so the
# watch timer + job/<id> ledger pick it up automatically.
cmd_resume() {
    local sid="${1:?session-id}" msg="${2:-Continue where you left off and finish any pending work. Summarize what was completed.}"
    local db="${DEVIN_SESSIONS_DB:-$HOME/.local/share/devin/cli/sessions.db}"
    local cwd title
    read -r cwd title < <(SESSION="$sid" DB="$db" python3 - <<'PY'
import sqlite3, os
c = sqlite3.connect("file:%s?mode=ro" % os.environ["DB"], uri=True)
row = c.execute("select working_directory, title from sessions where id=?",
                (os.environ["SESSION"],)).fetchone()
if row:
    print((row[0] or os.path.expanduser("~")), (row[1] or "session")[:80])
PY
)
    [[ -d ${cwd:-/nonexistent} ]] || { echo "no session/cwd for $sid" >&2; exit 1; }
    local id
    id="resume-$(date +%Y%m%d-%H%M%S)-$(_slug "$title")"
    local dir="$DISPATCH_DIR/tasks/$id"
    mkdir -p "$dir"
    cat > "$dir/prompt.txt" <<EOF
You are resuming a session via devin-dispatch (headless, user-triggered).
Do not commit to the default branch, do not push, and do not deploy unless
the task explicitly says so.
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

$msg
EOF
    _devin_run "devin-task-$id" "$cwd" "$dir/prompt.txt" \
        --export "$dir/transcript.json" -r "$sid"
    _meta_write "$dir" "resume" "$cwd" "resume/$sid" "devin-task-$id" ""
    mddb_job "$id" "running" "resume: $title" &
    echo "$id"
}

cmd_logs() { journalctl --user -u "devin-task-${1:?id required}*" --no-pager "${@:2}"; }
cmd_tail() { tail -n "${2:-40}" "$DISPATCH_DIR/tasks/${1:?id required}/transcript.json"; }

case "${1:-}" in
  start)    shift; cmd_start "$@" ;;
  status)   shift; cmd_status "$@" ;;
  followup) shift; cmd_followup "$@" ;;
  resume)   shift; cmd_resume "$@" ;;
  logs)     shift; cmd_logs "$@" ;;
  tail)     shift; cmd_tail "$@" ;;
  *) sed -n '2,16p' "$0"; exit 2 ;;
esac
