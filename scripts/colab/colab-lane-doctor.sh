#!/usr/bin/env bash
# colab-lane-doctor.sh — prereq health check for the Colab T4 pack lane.
#
# Automates the checklist in docs/kb/colab-t4-connect-lane.md so a lane
# revive doesn't require reading the runbook first. Read-only: every
# check is a status probe, nothing is started/stopped/clicked.
#
# Checks (each prints PASS/WARN/FAIL):
#   1. gnome-keyring login collection unlocked (busctl; WARN if n/a)
#   2. playlive-chrome.service active + CDP endpoint answers
#   3. CDP targets: a colab.research.google.com tab exists and no
#      accounts.google.com sign-in tab is parked
#   4. playlived service port answers (agent-facing surface)
#   5. colab-t4-connect.service state + last state-jsonl event
#   6. Drive auto-queue marker (rclone, only if gdrive: configured)
#   7. OAuth grant watch — queue/oauth-consent/ event count (item 4)
#   8. quota-status.json freshness — runner ledger liveness (items 2/3)
#
# Usage: colab-lane-doctor.sh [--json] [--deep]
#   --deep   also probe https://colab.research.google.com reachability
# Env overrides: CDP_PORT=9228 PLAYLIVED_PORT=9231 CONNECT_STATE=...
set -u

# systemd --user services get a minimal PATH without ~/.local/bin —
# rclone lives there. Prepend so the Drive checks work under the timer
# (same fallback the arbiter's RCLONE_CANDIDATES uses).
export PATH="$HOME/.local/bin:$PATH"

CDP_PORT="${CDP_PORT:-9228}"
PLAYLIVED_PORT="${PLAYLIVED_PORT:-9231}"
CONNECT_STATE="${CONNECT_STATE:-$HOME/.local/state/colab-t4-connect.jsonl}"
AUTO_QUEUE="${AUTO_QUEUE:-gdrive:ada-nest/queue/auto-queue.enabled}"
JSON=0; DEEP=0
for a in "$@"; do
  case "$a" in
    --json) JSON=1 ;;
    --deep) DEEP=1 ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
  esac
done

PASS=0; WARN=0; FAIL=0
RESULTS=()
emit() { # level name detail
  local lvl="$1" name="$2" detail="${3:-}"
  case "$lvl" in PASS) PASS=$((PASS+1));; WARN) WARN=$((WARN+1));; *) FAIL=$((FAIL+1));; esac
  RESULTS+=("{\"check\":\"$name\",\"level\":\"$lvl\",\"detail\":\"$detail\"}")
  printf '%-4s %-28s %s\n' "$lvl" "$name" "$detail"
}

have() { command -v "$1" >/dev/null 2>&1; }

# 1. keyring -----------------------------------------------------------------
if have busctl; then
  locked=$(busctl --user call org.freedesktop.secrets \
    /org/freedesktop/secrets/collection/login \
    org.freedesktop.DBus.Properties Get ss \
    org.freedesktop.Secret.Collection Locked 2>/dev/null \
    | grep -o 'b [a-z]*' | awk '{print $2}')
  if [ "$locked" = "false" ]; then
    emit PASS keyring-unlocked "login collection unlocked"
  elif [ "$locked" = "true" ]; then
    emit FAIL keyring-unlocked "login collection LOCKED — cookies will die (runbook prereq 1)"
  else
    emit WARN keyring-unlocked "busctl returned '$locked' (no session bus?)"
  fi
else
  emit WARN keyring-unlocked "busctl not found — check manually"
fi

# 2. playlive-chrome unit + CDP ----------------------------------------------
if have systemctl; then
  st=$(systemctl --user is-active playlive-chrome.service 2>/dev/null | head -1)
  st=${st:-unknown}
  [ "$st" = "active" ] && emit PASS playlive-chrome "unit active" \
                      || emit FAIL playlive-chrome "unit $st"
else
  emit WARN playlive-chrome "no systemctl --user"
fi
ver=$(curl -sf --max-time 5 "http://127.0.0.1:${CDP_PORT}/json/version" 2>/dev/null)
if [ -n "$ver" ]; then
  emit PASS cdp-endpoint "chrome devtools on :${CDP_PORT}"
else
  emit FAIL cdp-endpoint "nothing on :${CDP_PORT} — is Chrome up?"
fi

# 3. CDP targets --------------------------------------------------------------
targets=$(curl -sf --max-time 5 "http://127.0.0.1:${CDP_PORT}/json" 2>/dev/null)
if [ -n "$targets" ]; then
  colab=$(printf '%s' "$targets" | grep -c 'colab.research.google.com' || true)
  # accounts.google.com/RotateCookiesPage is Google's routine cookie
  # rotation spawned BY a live colab session — not a sign-in redirect.
  # Only count other accounts.google.com pages as session-expired.
  signin=$(printf '%s' "$targets" | grep 'accounts.google.com' | grep -vc 'RotateCookiesPage' || true)
  if [ "$colab" -gt 0 ] && [ "$signin" -eq 0 ]; then
    emit PASS google-session "colab tab present, no sign-in redirect"
  elif [ "$signin" -gt 0 ]; then
    emit FAIL google-session "accounts.google.com tab parked — session expired, re-login needed"
  elif [ "$colab" -gt 0 ]; then
    emit WARN google-session "colab tab + sign-in tab both present — verify manually"
  else
    emit WARN google-session "no colab tab open yet (connect loop will open one)"
  fi
else
  emit WARN google-session "could not list CDP targets"
fi

# 4. playlived ---------------------------------------------------------------
pv=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://127.0.0.1:${PLAYLIVED_PORT}/" 2>/dev/null)
pv=${pv:-000}
if [ -n "$pv" ] && [ "$pv" != "000" ]; then
  emit PASS playlived "agent surface answers on :${PLAYLIVED_PORT} (HTTP $pv)"
else
  emit WARN playlived "nothing on :${PLAYLIVED_PORT} (may be idle — check unit if needed)"
fi

# 5. connect service + last state --------------------------------------------
if have systemctl; then
  st=$(systemctl --user is-active colab-t4-connect.service 2>/dev/null | head -1)
  st=${st:-unknown}
  [ "$st" = "active" ] && emit PASS colab-t4-connect "retry loop active" \
                      || emit WARN colab-t4-connect "unit $st (lane down or between runs)"
fi
if [ -f "$CONNECT_STATE" ]; then
  last=$(tail -n 1 "$CONNECT_STATE" 2>/dev/null | head -c 200)
  emit PASS connect-state "last event: ${last:-<empty>}"
else
  emit WARN connect-state "no state file at $CONNECT_STATE"
fi

# 6. Drive auto-queue marker ---------------------------------------------------
if have rclone && rclone listremotes 2>/dev/null | grep -q '^gdrive:'; then
  if rclone lsf "$AUTO_QUEUE" >/dev/null 2>&1; then
    emit PASS auto-queue "armed: $AUTO_QUEUE exists"
  else
    emit WARN auto-queue "marker absent — queue start needs manual mcp-colab call"
  fi
else
  emit WARN auto-queue "rclone/gdrive: not configured here — check on lane host"
fi

# 7. OAuth grant watch (card colab-lane-hardening item 4) ----------------------
# colab-t4-connect.mjs mirrors every Drive-consent click to
# queue/oauth-consent/<ms>.json. Count = re-prompts observed; a growing
# count means Google is re-asking for the Drive grant periodically.
if have rclone && rclone listremotes 2>/dev/null | grep -q '^gdrive:'; then
  oc=$(rclone lsf "${AUTO_QUEUE%/*}/oauth-consent/" 2>/dev/null | wc -l)
  if [ "${oc:-0}" -gt 0 ]; then
    newest=$(rclone lsf "${AUTO_QUEUE%/*}/oauth-consent/" 2>/dev/null | sort | tail -1)
    emit WARN oauth-consent "${oc} consent event(s) on Drive, newest ${newest:-?} — watch for re-prompt cadence"
  else
    emit PASS oauth-consent "no Drive-consent events recorded (grant sticky)"
  fi
else
  emit WARN oauth-consent "rclone/gdrive: not configured here"
fi

# 8. quota-status freshness (items 2/3) ----------------------------------------
# The live runner rewrites queue/quota-status.json after every recorded
# event. Absent = runner never ran the new code (or queue idle long).
if have rclone && rclone listremotes 2>/dev/null | grep -q '^gdrive:'; then
  qs=$(rclone cat "${AUTO_QUEUE%/*}/quota-status.json" 2>/dev/null)
  if [ -n "$qs" ]; then
    qts=$(printf '%s' "$qs" | python3 -c 'import json,sys,time
try: print(int(time.time()-float(json.load(sys.stdin).get("ts") or 0)))
except Exception: print(-1)' 2>/dev/null)
    qts=${qts:--1}
    if [ "$qts" -ge 0 ] && [ "$qts" -lt 7200 ]; then
      emit PASS quota-status "fresh (${qts}s old): $(printf '%s' "$qs" | python3 -c 'import json,sys; d=json.load(sys.stdin); ccu=d.get("est_ccu_actual"); m=d.get("monthly_ccu"); print(f"{d.get(\"gpu_min_actual\",0)} GPU-min actual" + (f", ~{ccu} CCU est" if ccu is not None else "") + (f" of {m}/mo" if m else "") + f", {d.get(\"pending_units\",0)} pending")' 2>/dev/null)"
    else
      emit WARN quota-status "stale/absent ts (${qts}s) — runner may predate quota ledger"
    fi
  else
    emit WARN quota-status "absent — deploy updated queue-runner.py to the Drive queue/"
  fi
else
  emit WARN quota-status "rclone/gdrive: not configured here"
fi

# 9. lane-health ledger (OPS-3181) ----------------------------------------------
# Lane scripts write queue/lane-health/{batch,serve}.json each run:
# {ts, lane, result, consecutive_failures}. auth-expired = Google session
# dead (re-login needed); >=3 consecutive fails = lane broken.
if have rclone && rclone listremotes 2>/dev/null | grep -q '^gdrive:'; then
  for lane in batch serve; do
    lh=$(rclone cat "${AUTO_QUEUE%/*}/lane-health/${lane}.json" 2>/dev/null)
    if [ -z "$lh" ]; then
      emit WARN "lane-health-${lane}" "no record — lane never reported via arbiter"
      continue
    fi
    read -r lres lfails lage <<<"$(printf '%s' "$lh" | python3 -c 'import json,sys,time,datetime
try:
    d=json.load(sys.stdin)
    ts=datetime.datetime.fromisoformat(d["ts"].replace("Z","+00:00")).timestamp()
    print(d.get("result","?"), d.get("consecutive_failures",0), int(time.time()-ts))
except Exception:
    print("parse-error",0,-1)' 2>/dev/null)"
    lres=${lres:-parse-error}; lfails=${lfails:-0}; lage=${lage:--1}
    if [ "$lres" = "auth-expired" ]; then
      emit FAIL "lane-health-${lane}" "auth-expired ${lage}s ago — Google session dead, re-login needed"
    elif [ "$lfails" -ge 3 ] 2>/dev/null; then
      emit FAIL "lane-health-${lane}" "${lfails} consecutive failures, last ${lage}s ago"
    elif [ "$lres" = "ok" ] && [ "$lage" -ge 0 ] && [ "$lage" -lt 21600 ]; then
      emit PASS "lane-health-${lane}" "ok, last report ${lage}s ago"
    else
      emit WARN "lane-health-${lane}" "result=${lres} fails=${lfails} age=${lage}s"
    fi
  done
else
  emit WARN lane-health "rclone/gdrive: not configured here"
fi

# --deep: external reachability ------------------------------------------------
if [ "$DEEP" = "1" ]; then
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 \
         https://colab.research.google.com/ 2>/dev/null || echo 000)
  case "$code" in
    200|301|302) emit PASS colab-reachable "colab.research.google.com HTTP $code" ;;
    *) emit WARN colab-reachable "HTTP $code (network/proxy?)" ;;
  esac
fi

if [ "$JSON" = "1" ]; then
  printf '{"pass":%d,"warn":%d,"fail":%d,"results":[%s]}\n' \
    "$PASS" "$WARN" "$FAIL" "$(IFS=,; echo "${RESULTS[*]}")"
fi
echo "---"
echo "colab-lane-doctor: $PASS pass, $WARN warn, $FAIL fail"
[ "$FAIL" -eq 0 ]
