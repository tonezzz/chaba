#!/usr/bin/env python3
"""wp-watch — independent watcher for the boards WP + idc03 heartbeat.

Checks (all cheap, no creds):
  1. WP front page returns 200
  2. ops-event heartbeat-idc03 'modified' is < 10 min old
  3. ops-event heartbeat-usage-pull 'modified' is < 90 min old (OPS-0661:
     Plesk pull worker bumps it every 15m; hourly WP-Cron fallback).
     Absence is NOT an alert until the post has been seen once (marker
     file) — before plugin deploy it simply doesn't exist yet.
On any failure: posts a board-api comment via ssh tony-dell (alert must
not depend on the watched component) and exits non-zero for journal.
"""
import json, os, urllib.parse, urllib.request, subprocess, sys, datetime

WP = "https://boards.surf-thailand.com/wp"
CARD = "line-wp-site-manager"
STALE_MIN = 10
USAGE_STALE_MIN = 90
USAGE_SEEN = os.path.expanduser("~/.local/share/wp-watch/usage-pull-seen")
fails = []

def anon_get(path, qs=""):
    r = urllib.request.Request(WP + "/index.php?rest_route=" + urllib.parse.quote(path, safe="/") + ("&" + qs if qs else ""),
        headers={"User-Agent": "Mozilla/5.0 (wp-watch)"})
    return json.loads(urllib.request.urlopen(r, timeout=20).read())

try:
    r = urllib.request.Request(WP + "/index.php", headers={"User-Agent": "Mozilla/5.0 (wp-watch)"})
    code = urllib.request.urlopen(r, timeout=20).status
    if code != 200:
        fails.append(f"WP front page returned {code}")
except Exception as e:
    fails.append(f"WP front page unreachable: {e}")

try:
    hb = anon_get("/wp/v2/ops-event", "slug=heartbeat-idc03&_fields=modified")
    if not hb:
        fails.append("heartbeat-idc03 post missing")
    else:
        mod = datetime.datetime.fromisoformat(hb[0]["modified"]).replace(
            tzinfo=datetime.timezone.utc)
        age = (datetime.datetime.now(datetime.timezone.utc) - mod).total_seconds() / 60
        if age > STALE_MIN:
            fails.append(f"idc03 heartbeat stale: {age:.0f}min old")
except Exception as e:
    fails.append(f"heartbeat check failed: {e}")

try:
    hb = anon_get("/wp/v2/ops-event", "slug=heartbeat-usage-pull&_fields=modified")
    if not hb:
        if os.path.exists(USAGE_SEEN):
            fails.append("heartbeat-usage-pull post vanished")
        else:
            print("wp-watch: heartbeat-usage-pull absent (pre-deploy) — not gated")
    else:
        os.makedirs(os.path.dirname(USAGE_SEEN), exist_ok=True)
        open(USAGE_SEEN, "w").write("seen\n")
        mod = datetime.datetime.fromisoformat(hb[0]["modified"]).replace(
            tzinfo=datetime.timezone.utc)
        age = (datetime.datetime.now(datetime.timezone.utc) - mod).total_seconds() / 60
        if age > USAGE_STALE_MIN:
            fails.append(f"usage-pull heartbeat stale: {age:.0f}min old")
except Exception as e:
    fails.append(f"usage-pull heartbeat check failed: {e}")

if not fails:
    print("wp-watch: all clear")
    sys.exit(0)

msg = "[watcher idc02] " + "; ".join(fails) + f" (checked {datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')}Z)"
print("wp-watch FAIL:", msg, file=sys.stderr)
payload = json.dumps({"id": CARD, "from": "devin", "text": msg})
subprocess.run(["ssh", "-o", "ConnectTimeout=10", "tony-dell",
    "curl -s -X POST http://127.0.0.1:8787/comment -H 'Content-Type: application/json' -d " + "'" + payload.replace("'", "'\\''") + "'"],
    timeout=30)
sys.exit(1)
