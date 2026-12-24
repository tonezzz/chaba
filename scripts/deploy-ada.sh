#!/usr/bin/env bash
# Deploy ada-voice to a runtime host. Runtime checkouts are read-only consumers
# of origin/main — this fails fast instead of merging or hiding divergence.
#
#   - branch must be main, tracking origin/main, tree clean
#   - origin must be the canonical github.com/tonezzz/ada-voice repo —
#     a peer/mirror origin makes `pull --ff-only` a silent no-op while
#     the deploy still exits 0 (the 2026-12-14 incident)
#   - pull is --ff-only; a diverged checkout stops with instructions
#   - services restart only when Python code or requirements changed
#     (pwa/ + frontend/ are served from disk; no restart needed)
#   - every restarted service is verified post-restart: its main process
#     must run from the ada-voice checkout at the deployed HEAD —
#     mismatch fails the deploy ("deployed <want>, running <have>")
#   - a deploy that changed nothing exits NON-ZERO (rc=3) after printing
#     "already at <sha>" — deploy-ada only runs when there is code to
#     land, so a no-op means the operator's intent was not met
#   - inactive services are reported, never started silently
#   - flock prevents concurrent deploys to the same host
#   - `all` continues past a failed/no-op host and exits non-zero at
#     the end (one stale host must not block the others)
#
# Usage: deploy-ada.sh <mn01|tony-dell|idc03|all> [--restart]
set -euo pipefail

target="${1:-}"; force_restart="${2:-}"

case "$target" in
  mn01)      hosts=(mn01) ;;
  tony-dell) hosts=(tony-dell) ;;
  idc03)     hosts=(idc03) ;;
  all)       hosts=(mn01 tony-dell idc03) ;;
  *) echo "usage: $0 <mn01|tony-dell|idc03|all> [--restart]" >&2; exit 2 ;;
esac

host_config() {
  # Comma-separated — ssh joins remote args with spaces, so space-separated
  # lists would arrive as multiple args and silently drop every service but
  # the first (the ada-ha-michael-never-restarts bug).
  case "$1" in
    mn01)      echo "ada-ha-tony.service,ada-ha-michael.service|8002,8003" ;;
    # idc03 = post-migration Ada home (idc01 retired 2026-10-05). Relays have
    # no HTTP port — their auth/status probe prints 000, which is expected.
    # ada-kk added 2026-10-11 (persona-tool-profiles): it was never in the
    # restart list, so code pulls never reached the kk instance.
    # 2026-10-15 (ha-ada-isolation): restart order is the documented canary
    # ladder — dev lanes first, relays, member lanes, tony lanes last — and
    # ada-kk-dev/ada-tg-relay-kk joined the set (same fresh-code rationale;
    # every unit left out drifts on old code silently).
    # 2026-11-27 (MEM-1511 idc03-swap-workload-placement): ada-dev/ada-kk-dev
    # removed — the dev twins live on tony-omen (:8005/:8009) since 2026-11-25
    # and every scenario unit targets ws://100.75.102.88; the idc03 copies
    # were localhost-only dead weight (~750MB) that `restart` resurrected on
    # every deploy. Re-add only if the bench lane moves back.
    # 2026-12-14: ada-ha-michael.service does not exist on idc03 (dangling
    # wants-symlink only); real :8003 backend is ada-ai-kraut.service.
    # ada-ha-ada.service (:8006, lab) was live but omitted — added.
    # Verified 2026-12-14 via systemctl --user list-units/cat + ss -ltnp.
    # 2026-12-14 (follow-up): ada-tg-relay-mn.service (relay, no HTTP port,
    # mn-ha/KrautMNBot, same ada-voice checkout) and ada-chaba.service
    # (:8008, pwa_server, house/ops-brain LINE persona, same ada-voice
    # checkout) were enabled+active but unmapped — added. Verified read-only
    # on idc03 (systemctl cat/is-enabled/show + ss -ltnp).
    # 2026-12-24 (card ada-guest-lane-provision): ada-guest.service (:8011,
    # pwa_server CHABA_MEMORY=1 guest lane for chaba-phone Guest persona,
    # docs/kb/chaba-guest-service.md) — same fresh-code rationale; sits
    # before the owner lanes in restart order.
    idc03)     echo "ada-line-relay.service,ada-tg-relay.service,ada-tg-relay-kk.service,ada-tg-relay-mn.service,ada-kk.service,ada-ai-kraut.service,ada-ha-ada.service,ada-chaba.service,ada-guest.service,ada-ha-tony.service,ada-relay-fwd.service,ada-scenario-full.service,ada-scenario-smoke.service,ada-stt.service|,,,,8007,8003,8006,8008,8011,8002,,,," ;;
  esac
}

EVENT_LOG=/home/tony/.config/home-assistant/scripts/chaba-event-log.py

emit_event() {  # best-effort chaba-admin Events feed entry; never fails the deploy
  local host="$1" out="$2" status="${3:-ok}"
  local line title payload
  line=$(grep -m1 -E '^(updated|already at)' <<< "$out" || true)
  if [[ "$status" == ok ]]; then
    title="ada deploy $host: ${line:-done}"
  else
    title="ada deploy $host FAILED"
  fi
  payload=$(OUT="${out: -2000}" TITLE="$title" STATUS="$status" python3 -c '
import json, os
print(json.dumps({"title": os.environ["TITLE"], "category": "deploy",
                  "source": "deploy-ada.sh",
                  "severity": "info" if os.environ["STATUS"] == "ok" else "fail",
                  "requires_response": os.environ["STATUS"] != "ok",
                  "body": os.environ["OUT"]}))')
  printf '%s' "$payload" | ssh -o ConnectTimeout=8 -o BatchMode=yes tony-dell "python3 $EVENT_LOG add -" >/dev/null 2>&1 || true
}

# Render the memory-bank registry once; per-host we compare and ship it.
# Services read it at startup, so a drifted file forces a restart.
script_dir="$(cd "$(dirname "$0")" && pwd)"
python3 "$script_dir/ada/render-memory-banks.py" >/dev/null
local_banks_sum=$(md5sum ~/.config/ada/memory-banks.json | cut -d' ' -f1)

overall_rc=0
for host in "${hosts[@]}"; do
  cfg="$(host_config "$host")"
  services="${cfg%%|*}"; ports="${cfg##*|}"
  echo "=== $host ==="
  remote_banks_sum=$(ssh "$host" 'md5sum ~/.config/ada/memory-banks.json 2>/dev/null | cut -d" " -f1' || true)
  if [[ "$remote_banks_sum" != "$local_banks_sum" ]]; then
    python3 "$script_dir/ada/render-memory-banks.py" --host "$host"
    force_restart="--restart"   # banks file changed — restart regardless of code drift
  fi
  # Per-persona tool profiles (card persona-tool-profiles): merge the
  # managed ADA_INCLUDED/EXCLUDED_TOOLS block into each profiled
  # instance's env file; drift forces a restart like a banks change.
  if tp_out="$(python3 "$script_dir/ada/render-tool-profiles.py" --host "$host" --apply 2>&1)"; then
    echo "$tp_out"
    grep -q "UPDATED" <<< "$tp_out" && force_restart="--restart"
  else
    echo "warn: render-tool-profiles failed:" >&2; echo "$tp_out" >&2
  fi
  (
    flock -n 9 || { echo "FAIL: another deploy to $host holds the lock"; exit 1; }
    if out="$(ssh "$host" bash -s -- "$services" "$ports" "$force_restart" <<'REMOTE'
set -euo pipefail
# Args arrive comma-joined (ssh arg joining makes space-separated lists unsafe).
IFS=',' read -ra svcs <<< "$1"; IFS=',' read -ra prts <<< "$2"; force="${3:-}"
cd "$HOME/CascadeProjects/ada-voice"

branch=$(git branch --show-current)
[[ "$branch" == main ]] || { echo "FAIL: on branch $branch (expected main)"; exit 1; }
upstream=$(git rev-parse --abbrev-ref '@{u}' 2>/dev/null || true)
[[ "$upstream" == "origin/main" ]] || {
  echo "FAIL: main tracks ${upstream:-nothing} (expected origin/main)."
  echo "  fix: git branch --set-upstream-to=origin/main main"
  exit 1
}
origin_url=$(git remote get-url origin 2>/dev/null || true)
if [[ ! "$origin_url" =~ github\.com[:/]tonezzz/ada-voice(\.git)?/?$ ]]; then
  echo "FAIL: origin is '${origin_url:-<none>}' — expected canonical github.com/tonezzz/ada-voice."
  echo "  A peer/mirror/stale origin makes 'git pull --ff-only' a silent no-op"
  echo "  while the deploy still exits 0 (the 2026-12-14 idc03 incident)."
  echo "  fix: git remote set-url origin https://github.com/tonezzz/ada-voice.git"
  exit 1
fi
[[ -z "$(git status --porcelain)" ]] || { echo "FAIL: dirty tree:"; git status --short; exit 1; }

before=$(git rev-parse HEAD)
git fetch -q origin
git pull --ff-only -q || {
  echo "FAIL: cannot fast-forward — local commits diverged from origin/main."
  echo "  inspect: ssh <host> 'cd ~/CascadeProjects/ada-voice && git log --oneline origin/main..HEAD'"
  exit 1
}
after=$(git rev-parse HEAD)

if [[ "$before" == "$after" && "$force" != "--restart" ]]; then
  echo "already at $after — nothing to pull"
else
  echo "updated ${before} -> ${after}"
fi

changed=""
[[ "$before" != "$after" ]] && changed=$(git diff --name-only "$before" "$after")
[[ -n "$changed" ]] && { echo "changed files:"; echo "$changed" | sed 's/^/  /'; }

needs_restart=0
[[ "$force" == "--restart" ]] && needs_restart=1
grep -qE '\.py$|requirements\.txt' <<< "$changed" && needs_restart=1

restarted=()
i=0
for svc in "${svcs[@]}"; do
  i=$((i+1)); port="${prts[$((i-1))]:-}"
  load_state=$(systemctl --user show -p LoadState --value "$svc" 2>/dev/null || true)
  if [[ "$load_state" == "not-found" ]]; then
    echo "FAIL: $svc: MISSING — unit not found on host (stale/wrong deploy map?)"
    exit 1
  fi
  if [[ $needs_restart == 1 ]]; then
    if systemctl --user is-active --quiet "$svc"; then
      systemctl --user restart "$svc"
      restarted+=("$svc")
      echo "  $svc: restarted"
    else
      echo "  $svc: inactive — left stopped"
      continue
    fi
  fi
  sleep 1
  state=$(systemctl --user is-active "$svc" 2>/dev/null || true)
  http=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://127.0.0.1:$port/api/auth/status" 2>/dev/null || echo 000)
  echo "  $svc: $state (auth/status http $http)"
done

# Post-deploy code-identity assertion: every service we restarted must be
# running the tree we just deployed. The main process's cwd resolves to the
# checkout it loaded code from; compare its HEAD to the deployed sha.
verify_fail=0
for svc in ${restarted[@]+"${restarted[@]}"}; do
  pid=$(systemctl --user show -p MainPID --value "$svc" 2>/dev/null || echo 0)
  if [[ -z "$pid" || "$pid" == "0" ]]; then
    sleep 3  # one retry for slow-starting units
    pid=$(systemctl --user show -p MainPID --value "$svc" 2>/dev/null || echo 0)
  fi
  if [[ -z "$pid" || "$pid" == "0" ]]; then
    echo "FAIL: deployed ${after}, but $svc has no running process"
    verify_fail=1; continue
  fi
  cwd=$(readlink "/proc/$pid/cwd" 2>/dev/null || true)
  top=$(git -C "$cwd" rev-parse --show-toplevel 2>/dev/null || true)
  if [[ "$top" != "$HOME/CascadeProjects/ada-voice" ]]; then
    echo "FAIL: deployed ${after}, but $svc (pid $pid) runs from '${cwd:-<unknown>}' — not the ada-voice checkout"
    verify_fail=1; continue
  fi
  have=$(git -C "$top" rev-parse HEAD 2>/dev/null || true)
  if [[ "$have" != "$after" ]]; then
    echo "FAIL: deployed ${after}, running ${have:-<unknown>} on $svc"
    verify_fail=1; continue
  fi
  echo "  $svc: code-identity verified at ${have:0:7}"
done

if [[ $verify_fail == 1 ]]; then exit 1; fi

# A deploy that pulled nothing and restarted nothing did not deploy.
# Say so loudly — deploy-ada only runs when there is code to land.
if [[ "$before" == "$after" && "$force" != "--restart" && ${#restarted[@]} -eq 0 ]]; then
  echo "no-op deploy: nothing pulled, nothing restarted — exiting non-zero"
  exit 3
fi
REMOTE
    )"; then rc=0; else rc=$?; fi
    echo "$out"
    emit_event "$host" "$out" "$( [[ $rc == 0 ]] && echo ok || echo fail)"
    [[ $rc == 0 ]] || exit "$rc"
  ) 9>"/tmp/ada-deploy-$host.lock" || {
    host_rc=$?
    echo "=== $host: deploy failed (rc=$host_rc) ===" >&2
    [[ $overall_rc == 0 ]] && overall_rc=$host_rc
  }
done
exit "${overall_rc:-0}"
