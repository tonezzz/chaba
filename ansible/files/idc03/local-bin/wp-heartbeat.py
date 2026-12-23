#!/usr/bin/env python3
"""wp-heartbeat — update the ops-event heartbeat post for this host.

Watchers read the post's `modified` field (anon-REST-readable) and alert
when it goes stale. The post id lives in ~/.config/ada/ops-heartbeat-id.
"""
import json, urllib.parse, base64, urllib.request, socket, datetime, os, sys

ENV_FILE = os.path.expanduser("~/.config/secrets/wp-boards.env")
ID_FILE = os.path.expanduser("~/.config/ada/ops-heartbeat-id")
HOST = socket.gethostname().split(".")[0]

env = {}
for ln in open(ENV_FILE):
    ln = ln.strip()
    if "=" in ln and not ln.startswith("#"):
        k, _, v = ln.partition("="); env[k.strip()] = v.strip()
base = env["WP_SITE_URL"].rstrip("/")
auth = base64.b64encode((env["WP_APP_USER"] + ":" + env["WP_APP_PASSWORD"]).encode()).decode()

def req(path, method="GET", payload=None, qs=""):
    r = urllib.request.Request(base + "/index.php?rest_route=" + urllib.parse.quote(path, safe="/") + ("&" + qs if qs else ""),
        data=json.dumps(payload).encode() if payload is not None else None, method=method)
    r.add_header("Authorization", "Basic " + auth)
    r.add_header("User-Agent", "Mozilla/5.0")
    r.add_header("Content-Type", "application/json")
    return json.loads(urllib.request.urlopen(r, timeout=30).read())

slug = f"heartbeat-{HOST}"
ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
try:
    post_id = int(open(ID_FILE).read().strip())
except Exception:
    post_id = None
if post_id:
    try:
        req(f"/wp/v2/ops-event/{post_id}", method="POST", payload={"content": ts})
        print(f"heartbeat ok id={post_id} {ts}")
        sys.exit(0)
    except Exception as e:
        print(f"existing post update failed ({e}); recreating", file=sys.stderr)
found = req("/wp/v2/ops-event", qs=f"slug={slug}&_fields=id")
if found:
    post_id = found[0]["id"]
    req(f"/wp/v2/ops-event/{post_id}", method="POST", payload={"content": ts})
else:
    res = req("/wp/v2/ops-event", method="POST", payload={
        "title": slug, "slug": slug, "content": ts, "status": "publish"})
    post_id = res["id"]
os.makedirs(os.path.dirname(ID_FILE), exist_ok=True)
open(ID_FILE, "w").write(str(post_id))
print(f"heartbeat ok id={post_id} {ts}")
