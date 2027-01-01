#!/usr/bin/env python3
"""aihub-cmd.py -- drive the AI Hub page-dump bridge from any session.

Enqueues ONE command on the bridge host's command queue, waits for the
extension's ack (it polls every 60s), and prints the REDACTED result.
No secret value is ever printed: sk-or-v1-* and long token-shaped strings
are replaced with [KEY-REDACTED]/[TOKEN-REDACTED] before output.

The bridge API lives on the host that runs the AI Hub extension (default
tony-dell, 127.0.0.1:9876). Commands are read from / written to
~/.local/ai-hub/commands.json by the bridge; results land in
command-results.json and are served by GET /status.

Examples (run on the controller; it ssh'es to the bridge host):

  # capture a page (text + html + parsed rows) -- no eval, no CSP issues:
  scripts/ops/aihub-cmd.py capture --url https://openrouter.ai/workspaces/default/keys --slug or-keys

  # then parse the newest dump locally with redaction:
  scripts/ops/aihub-cmd.py parse --dump /home/tony/.local/ai-hub/page-dumps/<file>.json --grep 'key|limit|usage|week|\\$'

  # eval_js (needs the extension's "Allow User Scripts" toggle; blocked on CSP-strict pages otherwise):
  scripts/ops/aihub-cmd.py eval --url https://example.com --code '(() => document.title)()'

Exit codes: 0 ok, 1 command error, 2 timeout waiting for the ack.
"""
import argparse
import json
import re
import subprocess
import sys
import time

BRIDGE_HOST = "tony-dell"
BASE = "http://127.0.0.1:9876"
CMD_FILE = "/home/tony/.local/ai-hub/commands.json"

REDACT = [
    (re.compile(r"sk-or-v1-[A-Za-z0-9_-]+"), "[KEY-REDACTED]"),
    (re.compile(r"\b[A-Za-z0-9_-]{32,}\b"), "[TOKEN-REDACTED]"),
]

# chrome.scripting fails with this when the tab's renderer is wedged
# (stuck navigation/crashed page) even though host permissions are
# fine — observed 2026-12-30 ~10:36 ICT on the wma1.settrade.com tab.
# Recovery: re-enqueue the same command with reload:true — the bridge
# runs chrome.tabs.reload + waitForComplete before executing.
WEDGED_TAB = "Cannot access contents of the page"


def redact(s):
    for pat, rep in REDACT:
        s = pat.sub(rep, s)
    return s


def ssh(script):
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", BRIDGE_HOST, "bash -s"],
                       input=script, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout, r.stderr


def enqueue(cmd):
    # cmd is embedded as a JSON *string* then json.loads'ed — interpolating
    # json.dumps(cmd) directly produced Python-invalid `true`/`null` and
    # NameError'd every command carrying a boolean (2026-12-25 close_tabs).
    # The remote side stamps queued_at (queue TTL) and token (bridge auth)
    # from the deployed config.json — card aihub-bridge-hardening.
    script = f'''python3 - <<'PY'
import json, os
from datetime import datetime, timezone
p = "{CMD_FILE}"
d = json.load(open(p))
c = json.loads({json.dumps(json.dumps(cmd))})
c.setdefault("queued_at", datetime.now(timezone.utc).isoformat())
try:
    tok = json.load(open(os.path.expanduser("~/.local/ai-hub/config.json"))).get("auth_token")
except Exception:
    tok = None
if tok:
    c.setdefault("token", tok)
d.setdefault("commands", []).append(c)
tmp = p + ".tmp"
json.dump(d, open(tmp, "w"), indent=1)
os.replace(tmp, p)
print("queued", c.get("id"))
PY'''
    return ssh(script)


def wait_result(cmd_id, timeout):
    deadline = time.time() + timeout
    # cmd_id goes through argv, not an interpolated literal — the old
    # `== "<id>"` form lost its quotes to bash and NameError'd every
    # poll, so acks were never seen (2026-12-23 settrade-aihub run).
    script = f'''TOK=$(python3 -c 'import json,os;print(json.load(open(os.path.expanduser("~/.local/ai-hub/config.json"))).get("auth_token") or "")' 2>/dev/null)
curl -s -m 5 -H "Authorization: Bearer $TOK" {BASE}/status | python3 -c '
import json, sys
d = json.load(sys.stdin)
for x in (d.get("recentResults") or []):
    if x.get("id") == sys.argv[1]:
        print(json.dumps(x)); break
' {cmd_id}'''
    while time.time() < deadline:
        rc, out, err = ssh(script)
        out = out.strip()
        if out:
            return json.loads(out)
        time.sleep(15)
    return None


def cmd_capture(a):
    cid = f"aihub-capture-{int(time.time())}"
    rc, out, err = enqueue({"id": cid, "action": "navigate_capture",
                           "url": a.url, "slug": a.slug,
                           **({"tab_match": a.tab_match} if a.tab_match else {})})
    if rc != 0:
        print(err, file=sys.stderr); return 1
    res = wait_result(cid, a.timeout)
    if not res:
        print(f"timeout: no ack for {cid} within {a.timeout}s", file=sys.stderr); return 2
    print(json.dumps({k: res.get(k) for k in ("id", "status", "ok", "dump_path", "url", "error")}, indent=1))
    return 0 if res.get("ok") else 1


def _send(cmd, timeout):
    """Enqueue one command and wait for its ack. Returns (result, rc)."""
    rc, out, err = enqueue(cmd)
    if rc != 0:
        print(err, file=sys.stderr)
        return None, 1
    res = wait_result(cmd["id"], timeout)
    if not res:
        print(f"timeout: no ack for {cmd['id']} within {timeout}s", file=sys.stderr)
        return None, 2
    return res, 0


def _send_wedged_retry(cmd, timeout):
    """Send once; on the wedged-tab error re-send once with reload:true.

    The retry gets a fresh command id — wait_result matches the FIRST
    result carrying an id, so reusing it would return the stale failure.
    A command that already asked for reload is not retried again.
    """
    res, rc = _send(cmd, timeout)
    if rc or cmd.get("reload") or not (
            res and not res.get("ok")
            and WEDGED_TAB in str(res.get("error") or "")):
        return res, rc
    retry = dict(cmd, id=f"{cmd['id']}-reload", reload=True)
    return _send(retry, timeout)


def cmd_eval(a):
    cid = f"aihub-eval-{int(time.time())}"
    cmd = {"id": cid, "action": "eval_js", "url": a.url,
           "code": a.code,
           **({"world": "MAIN"} if a.main_world else {}),
           **({"tab_match": a.tab_match} if a.tab_match else {})}
    res, rc = _send_wedged_retry(cmd, a.timeout)
    if rc:
        return rc
    data = res.get("data")
    print(redact(json.dumps({k: res.get(k) for k in ("id", "status", "ok", "url", "error")}, indent=1)))
    if data is not None:
        print(redact(data if isinstance(data, str) else json.dumps(data, indent=1)))
    return 0 if res.get("ok") else 1


def cmd_command(a):
    """Generic passthrough for any bridge command action.

    Builds the command JSON from the flags and enqueues it verbatim, so new
    bridge actions don't need a new subcommand here. Known actions:
    navigate {url,new_tab?,active?,tab_match?}, click/fill {url?|tab_id?, selector?|text?, value?},
    eval_js {url?|tab_id?, code, world?, tab_match?},
    list_tabs {match?, limit?},
    close_tabs {match, keep_tab_id?, keep_match?, dry_run?}.
    tab_match = URL substring fallback for tab resolution (reuses tabs
    that drifted off the exact path instead of creating new ones).
    """
    cmd = {"id": f"aihub-cmd-{int(time.time())}", "action": a.action}
    for k in ("url", "tab_id", "selector", "text", "value", "code", "world",
              "new_tab", "active", "slug", "match", "keep_tab_id",
              "keep_match", "dry_run", "tab_match", "limit", "reload"):
        v = getattr(a, k, None)
        if v is not None and v is not False:  # absent/False = bridge default; keep "" values
            cmd[k] = v
    res, rc = _send_wedged_retry(cmd, a.timeout)
    if rc:
        return rc
    print(redact(json.dumps(res, indent=1, default=str)))
    return 0 if res.get("ok") else 1


def cmd_parse(a):
    d = json.load(open(a.dump)) if not a.dump.startswith("/home/") else json.loads(
        subprocess.run(["ssh", "-o", "BatchMode=yes", BRIDGE_HOST, "cat", a.dump],
                       capture_output=True, text=True, timeout=120).stdout)
    want = re.compile(a.grep, re.I) if a.grep else None
    text = d.get("text") or ""
    rows = d.get("rows") or []
    print("title:", d.get("title"), "| url:", d.get("url"), "| captured:", d.get("captured_at"))
    seen = set()
    for r in rows:
        r = redact(str(r))
        if want and not want.search(r):
            continue
        if r not in seen:
            seen.add(r); print(" row:", r[:300])
    for l in text.splitlines():
        l = redact(l.strip())
        if not l or (want and not want.search(l)) or l in seen:
            continue
        seen.add(l); print(" ", l[:200])
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("capture"); sp.add_argument("--url", required=True); sp.add_argument("--slug", default="")
    sp.add_argument("--tab-match", default=""); sp.add_argument("--timeout", type=int, default=180)
    sp = sub.add_parser("eval"); sp.add_argument("--url", required=True); sp.add_argument("--code", required=True)
    sp.add_argument("--tab-match", default="")
    sp.add_argument("--main-world", action="store_true"); sp.add_argument("--timeout", type=int, default=180)
    sp = sub.add_parser("parse"); sp.add_argument("--dump", required=True); sp.add_argument("--grep", default="")
    sp = sub.add_parser("cmd"); sp.add_argument("action", help="bridge action: navigate|click|fill|eval_js|navigate_capture")
    for k in ("url", "tab_id", "selector", "text", "value", "code", "world", "slug",
              "match", "keep-tab-id", "keep-match", "tab-match", "limit"):
        sp.add_argument(f"--{k.replace('_', '-')}")
    for k in ("new-tab", "active", "dry-run", "reload"):
        sp.add_argument(f"--{k}", action="store_true")
    sp.add_argument("--timeout", type=int, default=180)
    a = ap.parse_args()
    return {"capture": cmd_capture, "eval": cmd_eval, "parse": cmd_parse, "cmd": cmd_command}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
