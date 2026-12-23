#!/usr/bin/env bash
set -uo pipefail

REPO=/home/tony/CascadeProjects/chaba-h3-tony-dell
DATA=$REPO/public/apps/docs/mcp_debug/data
STATUS=$REPO/public/status/data/fleet-status.json
NEW=/tmp/mcp-savings-new.json

cd "$REPO"
git pull --ff-only origin chaba.h3 || true

# --- fleet status snapshot (independent of the savings source) ---
python3 - <<PY
import json, subprocess, time
hosts = ["tony-dell","tony-omen","idc02","idc03","mn01"]
out = {"generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "hosts": {}}
for name in hosts:
    try:
        r = subprocess.run(
            ["ssh","-o","ConnectTimeout=5","-o","BatchMode=yes",name,
             "cat /proc/loadavg; free -g; df -BG --output=avail /; uptime -p"],
            capture_output=True, text=True, timeout=12)
        L = r.stdout.splitlines()
        out["hosts"][name] = {"ok": r.returncode == 0,
            "load1": L[0].split()[0] if L else "?",
            "mem": (lambda f: f"{f[2]}/{f[1]}G")(
                next(l.split() for l in L if l.startswith("Mem:"))),
            "disk_free_gb": (L[-2].strip().rstrip("G") if len(L) >= 2 else "?"),
            "uptime": L[-1].replace("up ", "") if L else ""}
    except Exception as e:
        out["hosts"][name] = {"ok": False, "error": str(e)[:80]}
json.dump(out, open("$STATUS","w"), indent=2)
PY

# --- mcp-savings refresh (skips quietly when the local source is down) ---
curl -sS -o "$NEW" http://localhost:9100/mcp-savings.json || {
    echo "failed to fetch from mcp-debug-cors"
}

python3 - <<PY
import json, os, shutil, sys

def strip_meta(report):
    clone = json.loads(json.dumps(report))
    clone.pop("generated", None)
    clone.pop("timeframe", None)
    clone.pop("freshness", None)
    return clone

new_path = "$NEW"
old_path = "$DATA/mcp-savings.json"
prev_path = "$DATA/mcp-savings-previous.json"

try:
    new = json.load(open(new_path))
except Exception:
    print("no fresh savings payload")
    sys.exit(0)
if not new.get("ok"):
    print("report not ok, skipping")
    sys.exit(0)
if os.path.exists(old_path):
    with open(old_path) as f:
        old = json.load(f)
    if strip_meta(old) == strip_meta(new):
        print("no content change")
        sys.exit(0)
    shutil.copy2(old_path, prev_path)
shutil.move(new_path, old_path)
PY

if git diff --cached --quiet -- "$DATA" "$STATUS" 2>/dev/null && git diff --quiet -- "$DATA" "$STATUS" 2>/dev/null; then
  echo "no git change"
  exit 0
fi

git add "$DATA" "$STATUS"
git commit -m "auto: refresh live data from tony-dell" -m "Generated with Devin"
# Retry-safe push: chaba.h3 is multi-writer; fetch->rebase->push x5 (2026-10-25)
for i in 1 2 3 4 5; do
  if git push origin chaba.h3 2>/dev/null; then exit 0; fi
  sleep 3
  git fetch -q origin || true
  git rebase origin/chaba.h3 2>/dev/null || git pull --rebase -q origin chaba.h3 2>/dev/null || true
done
echo "mcp-debug-h3-sync: push failed after 5 retries" >&2
exit 1
