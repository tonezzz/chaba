#!/usr/bin/env python3
"""Queue a navigate_capture command to the AI Hub bridge on a remote host, then wait for a fresh dump.

This script WRITES commands.json on the target host via SSH (required to trigger capture).
It does not change any other host state.

Flow:
  1) Snapshot time t0 (UTC).
  2) Write ~/.local/ai-hub/commands.json on --host with a single navigate_capture command.
  3) Poll for a new dump whose receivedAt is >= t0 (or best effort) and matches --url-contains/--url.
     Default match is substring of dump.url equals/contains --url.

Examples:
  python3 scripts/devin/capture_aihub_dump.py \\
    --host tony-dell \\
    --url "https://app.devin.ai/org/your-organization-d57d938b/settings/usage" \\
    --slug devin_usage --id cap-usage-manual

  python3 scripts/devin/capture_aihub_dump.py \\
    --host tony-dell \\
    --url "https://app.devin.ai/org/your-organization-d57d938b/settings/usage?tab=history" \\
    --slug devin_usage_history

Notes:
- Bridge is expected at 127.0.0.1:9876 on the host; this script can optionally check
  commands drained via SSH+curl, but it is not required.
- Timezones: receivedAt is parsed as ISO8601; comparisons use UTC.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

DUMPS_DIR = "~/.local/ai-hub/page-dumps"
COMMANDS_PATH = "~/.local/ai-hub/commands.json"


def ssh(host: str, cmd: str, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", host, cmd],
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _parse_iso(s: Optional[str]) -> Optional[datetime]:
    if not s or not isinstance(s, str):
        return None
    try:
        ss = s.replace("Z", "+00:00")
        dt = datetime.fromisoformat(ss)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def _list_json_files(host: str) -> List[str]:
    cp = ssh(host, f"ls -1 {DUMPS_DIR}/*.json 2>/dev/null")
    if cp.returncode not in (0,):
        pass
    paths = [ln.strip() for ln in (cp.stdout or "").splitlines() if ln.strip()]
    return paths


def _load_json(host: str, path: str) -> Optional[Dict[str, Any]]:
    cp = ssh(host, f"cat {path}")
    if cp.returncode != 0 or not (cp.stdout or "").strip():
        return None
    try:
        return json.loads(cp.stdout)
    except Exception:
        return None


def _queue_command(host: str, cmd_obj: Dict[str, Any]) -> Tuple[bool, str]:
    # Merge into the existing queue on the target (never clobber sibling
    # commands), stamp queued_at (bridge queue TTL) and token (bridge auth)
    # from the deployed config.json — card aihub-bridge-hardening.
    import base64
    program = (
        "import json,os,sys\n"
        "from datetime import datetime,timezone\n"
        "cmd=json.loads(sys.stdin.read())\n"
        "cmd.setdefault('queued_at',datetime.now(timezone.utc).isoformat())\n"
        "try:\n"
        "    tok=json.load(open(os.path.expanduser('~/.local/ai-hub/config.json'))).get('auth_token')\n"
        "except Exception:\n"
        "    tok=None\n"
        "if tok: cmd.setdefault('token',tok)\n"
        "path=os.path.expanduser('" + COMMANDS_PATH + "')\n"
        "try: d=json.load(open(path))\n"
        "except Exception: d={'commands':[]}\n"
        "d.setdefault('commands',[]).append(cmd)\n"
        "tmp=path+'.tmp'\n"
        "json.dump(d,open(tmp,'w'),indent=2)\n"
        "os.replace(tmp,path)\n"
        "print('queued',cmd.get('id'))\n"
    )
    b64 = base64.b64encode(program.encode()).decode()
    try:
        cp = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", host,
             "python3 -c \"import base64,sys;"
             "exec(base64.b64decode(sys.argv[1]).decode())\" " + b64],
            input=json.dumps(cmd_obj),
            capture_output=True,
            text=True,
            timeout=30,
        )
    except Exception as e:
        return False, str(e)
    if cp.returncode != 0:
        return False, (cp.stderr or cp.stdout or f"ssh exit {cp.returncode}").strip()
    return True, ""


def _check_commands_drained(host: str) -> Optional[str]:
    # Optional: ask bridge on localhost (Bearer token when configured)
    cp = ssh(host, "TOK=$(python3 -c 'import json,os;"
                  "print(json.load(open(os.path.expanduser("
                  "\"~/.local/ai-hub/config.json\"))).get(\"auth_token\") or \"\")' "
                  "2>/dev/null); "
                  "curl -s --max-time 3 -H \"Authorization: Bearer $TOK\" "
                  "http://127.0.0.1:9876/commands 2>/dev/null")
    if cp.returncode != 0:
        return None
    try:
        j = json.loads(cp.stdout or "{}")
        return json.dumps(j)
    except Exception:
        return cp.stdout.strip()[:200]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="tony-dell", help="host running ai-hub-page-dump bridge (default: tony-dell)")
    ap.add_argument("--url", required=True, help="URL to navigate_capture")
    ap.add_argument("--slug", required=True, help="slug for the dump filename")
    ap.add_argument("--id", default=None, help="command id (auto-generated if omitted)")
    ap.add_argument("--url-contains", default=None, help="match dumps by this substring in url (default: use --url)")
    ap.add_argument("--timeout", type=int, default=120, help="seconds to wait for dump (default: 120)")
    ap.add_argument("--poll-interval", type=int, default=7, help="seconds between polls (default: 7)")
    ap.add_argument("--no-check-drained", action="store_true", help="do not query bridge /commands after queue")
    ap.add_argument("--tab-match", default=None,
                    help="URL substring fallback for tab resolution "
                         "(reuses drifted/redirected tabs)")
    args = ap.parse_args()

    cmd_id = args.id or f"cap-{args.slug}-{int(time.time())}"
    cmd_obj = {"id": cmd_id, "action": "navigate_capture", "url": args.url, "slug": args.slug}
    if args.tab_match:
        cmd_obj["tab_match"] = args.tab_match

    t0 = datetime.now(timezone.utc)
    ok, err = _queue_command(args.host, cmd_obj)
    if not ok:
        print(json.dumps({"ok": False, "stage": "queue", "error": err, "host": args.host, "command": cmd_obj}, indent=2))
        return 2

    drained_info = None
    if not args.no_check_drained:
        drained_info = _check_commands_drained(args.host)

    match_substr = args.url_contains if args.url_contains is not None else args.url
    deadline = time.time() + max(5, args.timeout)
    last_seen = 0

    while time.time() < deadline:
        files = _list_json_files(args.host)
        last_seen = len(files)
        best: Optional[Tuple[str, Dict[str, Any], datetime]] = None
        for p in files:
            data = _load_json(args.host, p)
            if not data:
                continue
            url = str(data.get("url") or "")
            if match_substr not in url:
                continue
            rat = _parse_iso(data.get("receivedAt"))
            # Accept if receivedAt is >= t0 (with small clock skew tolerance) or if missing, accept if very new? be strictish
            if rat is not None:
                if rat < (t0.replace(microsecond=0)) and (t0 - rat).total_seconds() > 10:
                    continue
            # candidate
            ts = rat or datetime.fromtimestamp(0, tz=timezone.utc)
            if best is None or ts > best[2]:
                best = (p, data, ts)
        if best is not None:
            p, data, _ts = best
            out = {
                "ok": True,
                "host": args.host,
                "queued_command": cmd_obj,
                "queued_at_utc": t0.isoformat(),
                "commands_drained_probe": drained_info,
                "matched_file": p,
                "receivedAt": data.get("receivedAt"),
                "url": data.get("url"),
                "title": data.get("title"),
            }
            print(json.dumps(out, indent=2))
            return 0
        time.sleep(max(2, args.poll_interval))

    print(
        json.dumps(
            {
                "ok": False,
                "stage": "timeout",
                "host": args.host,
                "queued_command": cmd_obj,
                "queued_at_utc": t0.isoformat(),
                "timeout_sec": args.timeout,
                "poll_interval_sec": args.poll_interval,
                "dumps_seen": last_seen,
                "match_substr": match_substr,
                "hint": "Bridge may be offline, page not loaded, or dump not written yet. Check ai-hub-page-dump.service on host.",
            },
            indent=2,
        )
    )
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
