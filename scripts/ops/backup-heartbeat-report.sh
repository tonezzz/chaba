#!/usr/bin/env bash
# backup-heartbeat-report.sh — push one backup run's outcome to board-api
# /backup-heartbeat (card backup-freshness-heartbeat).
#
# Wired as ExecStartPost (success leg, --ok) and an ExecStopPost failure
# leg (--fail, gated on $SERVICE_RESULT != success) by
# ansible/playbooks/backup-heartbeat-converge.yml drop-ins
# (<unit>.service.d/zz-backup-heartbeat.conf). Also runnable by hand:
#
#   backup-heartbeat-report.sh --repo mddb-backup-idc03 --ok \
#       --glob "$HOME/mddb-backups/*.db.gz"
#
# Options:
#   --repo ID        heartbeat repo id (required; ssot.backup-repos.yml)
#   --ok | --fail    outcome (default --ok)
#   --age-h H        explicit snapshot/artifact age in hours
#   --glob GLOB      age = hours since newest file matching GLOB
#   --restic         age = hours since newest snapshot (sources
#                    ~/.config/secrets/restic-fleet.env, best-effort)
#   --unit NAME      systemd unit that produced the run (default $UNIT)
#   --src TAG        free-form producer tag (default "exec")
#
# BOARD_API env overrides the board-api base (default the idc03 tailnet
# endpoint). Best-effort by contract: always exits 0 — a heartbeat POST
# must never fail the backup unit it rides on.
set -uo pipefail

REPO_ID="" OUTCOME="ok" AGE_H="" GLOB="" RESTIC=0 UNIT="${UNIT:-}" SRC="exec"
BOARD_API="${BOARD_API:-https://idc03.taila0626a.ts.net:10000}"

while [ $# -gt 0 ]; do
  case "$1" in
    --repo)  REPO_ID="$2"; shift 2;;
    --ok)    OUTCOME="ok"; shift;;
    --fail)  OUTCOME="fail"; shift;;
    --age-h) AGE_H="$2"; shift 2;;
    --glob)  GLOB="$2"; shift 2;;
    --restic) RESTIC=1; shift;;
    --unit)  UNIT="$2"; shift 2;;
    --src)   SRC="$2"; shift 2;;
    *) echo "backup-heartbeat-report: unknown arg $1" >&2; exit 0;;
  esac
done

[ -n "$REPO_ID" ] || { echo "backup-heartbeat-report: --repo required" >&2; exit 0; }

age_hours() {
  # $1 = explicit hours | glob pattern | "" (unknown -> prints nothing)
  local spec="$1" newest
  [ -n "$spec" ] || return 0
  if [ -n "$AGE_H" ]; then echo "$AGE_H"; return; fi
  case "$spec" in
    glob:*)
      pat="${spec#glob:}"
      pat="${pat/#\~/$HOME}"   # tilde never expands inside a variable
      # shellcheck disable=SC2086
      newest=$(ls -t $pat 2>/dev/null | head -1)
      [ -n "$newest" ] || return 0
      python3 - "$newest" <<'PY'
import os, sys, time
try:
    print(round((time.time() - os.path.getmtime(sys.argv[1])) / 3600.0, 2))
except OSError:
    pass
PY
      ;;
    restic)
      # best-effort: source the fleet env and ask restic for the newest
      # snapshot time. Any failure -> no age_h (watcher uses `at`).
      [ -f "$HOME/.config/secrets/restic-fleet.env" ] || return 0
      set -a; . "$HOME/.config/secrets/restic-fleet.env"; set +a
      local rbin="${FLEET_RESTIC_BIN:-$(command -v restic 2>/dev/null || true)}"
      [ -n "$rbin" ] || rbin="$HOME/.local/bin/restic"
      [ -x "$rbin" ] || rbin="$(command -v restic 2>/dev/null || true)"
      [ -n "$rbin" ] || return 0
      timeout 60 "$rbin" snapshots --latest 1 --json 2>/dev/null \
        | python3 -c 'import json,sys,datetime
try:
    snaps = json.load(sys.stdin)
    t = max(s.get("time","") for s in snaps) if snaps else ""
    if t:
        ts = datetime.datetime.fromisoformat(t.replace("Z","+00:00")).timestamp()
        print(round((datetime.datetime.now(datetime.timezone.utc).timestamp()-ts)/3600.0, 2))
except Exception:
    pass' 2>/dev/null
      ;;
  esac
}

AGE=""
if [ -n "$AGE_H" ]; then
  AGE="$AGE_H"
elif [ "$RESTIC" = "1" ]; then
  AGE=$(age_hours restic)
elif [ -n "$GLOB" ]; then
  AGE=$(age_hours "glob:$GLOB")
fi

OK_JSON="true"; [ "$OUTCOME" = "fail" ] && OK_JSON="false"

python3 - "$REPO_ID" "$OK_JSON" "$AGE" "$UNIT" "$SRC" <<'PY'
import json, os, sys, time, urllib.request
repo, ok, age, unit, src = sys.argv[1:6]
body = {"repo": repo, "ok": ok == "true",
        "host": os.uname().nodename.split(".")[0],
        "src": src}
if unit:
    body["unit"] = unit
try:
    if age:
        body["age_h"] = float(age)
except ValueError:
    pass
api = os.environ.get("BOARD_API",
                     "https://idc03.taila0626a.ts.net:10000").rstrip("/")
try:
    req = urllib.request.Request(
        api + "/backup-heartbeat",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 "User-Agent": "backup-heartbeat-report/1.0"})
    urllib.request.urlopen(req, timeout=15).read()
except Exception as e:
    # heartbeat is best-effort — log to stderr for the unit journal but
    # never fail the producer.
    sys.stderr.write(f"backup-heartbeat-report: POST failed: {e}\n")
PY
exit 0
