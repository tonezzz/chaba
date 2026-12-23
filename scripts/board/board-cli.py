#!/usr/bin/env python3
"""board-cli — one-call Kanban mutations via board-api (KNB-1104).

Replaces `ssh idc03 'curl -X POST 127.0.0.1:8787/...'` heredocs with a
typed CLI. Read ops and write ops both supported; board-api remains the
single write door.

Usage:
  board-cli.py get CARDS_ID [--column COL] [--limit N]
  board-cli.py card --id X --title T [--column backlog] [--priority high]
             [--brief B] [--spec S] [--program P] [--tag a,b] [--set k=v ...]
  board-cli.py comment CARD_ID "text" [--from devin]
  board-cli.py action CARD_ID move COLUMN [--from devin]
  board-cli.py action CARD_ID queue|retry [--from devin]
  board-cli.py action CARD_ID retire --reason "why this work is suspended"
  board-cli.py request CARD_ID "text" [--options a|b|c] [--option id|label|action ...] [--from devin]
  board-cli.py respond CARD_ID REQUEST_ID "answer" [--from devin]
  board-cli.py card-set CARD_ID --reason "why" [--lane L|''] [--executor E|'']
              [--spec-verified YYYY-MM-DD|''] [--priority high|medium|low|clear]
              [--ref CAT-NNNN|'next']
             [--tags a,b | --tag-add a,b --tag-remove c]

Transport: BOARD_API env (default http://127.0.0.1:8787) or --ssh HOST
which pipes the same HTTP call through `ssh HOST curl` (board-api binds
localhost on idc03). The implicit loopback default is only a hint —
board-api only listens on idc03 loopback, so bare board-cli fails on
every other host, and a stale shadow on :8787 (a stray board-api.py
spawn serving an old checkout) answers with real HTTP errors that are
indistinguishable from genuine 4xx at the client. ANY failure against
the loopback default — connect error or HTTPError — retries once
against the tailnet endpoint https://idc03.taila0626a.ts.net:10000,
the canonical door, before raising. A non-loopback BOARD_API/--api is
used as-is with no fallback.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

LOOPBACK_API = "http://127.0.0.1:8787"
TAILNET_API = "https://idc03.taila0626a.ts.net:10000"
API = os.environ.get("BOARD_API", LOOPBACK_API)

# board-api can spend >60s on a large-card write (render + scoped commit);
# the server-side write still lands after the client gave up, so a retry
# used to duplicate comments (board-cli-post-timeout-vs-big-card-writes).
# One bound for both the direct and __api paths, with headroom over the
# server's bounded LOCK_WAIT_S=25s and the render/commit tail.
HTTP_TIMEOUT_S = int(os.environ.get("BOARD_CLI_TIMEOUT_S", "180"))


REMOTE_SCRIPT = "~/CascadeProjects/chaba/scripts/board/board-cli.py"


def call(method: str, path: str, payload: dict | None,
         ssh_host: str | None) -> dict:
    body = json.dumps(payload).encode() if payload is not None else None
    if ssh_host:
        # board-api binds localhost on the remote host; the same script
        # exists there via chaba-repo-sync. JSON envelope on stdin avoids
        # shell mangling of '&' in query strings. ssh_run tries the
        # direct tailnet route first so a stale ProxyJump in the local
        # ssh config cannot wedge the call (ssh_route.py).
        env = json.dumps({"method": method, "path": path,
                          "payload": payload}).encode()
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]
                               / "scripts" / "lib"))
        from ssh_route import ssh_run
        r = ssh_run(
            ssh_host, ["python3", REMOTE_SCRIPT, "__api"],
            opts=["-o", "BatchMode=yes", "-o", "ConnectTimeout=15"],
            input=env, timeout=HTTP_TIMEOUT_S + 30)
        if r.returncode:
            raise RuntimeError(
                (r.stderr or r.stdout or b"ssh failed").decode()[:300])
        return json.loads(r.stdout or "{}")
    try:
        return _http(method, path, body, API)
    except urllib.error.HTTPError as exc:
        if API != LOOPBACK_API:
            raise
        # A stale loopback shadow returns a real HTTPError that is
        # indistinguishable from a genuine 4xx — retry once on the
        # canonical tailnet door before surfacing it (OPS-2054).
        print(f"board-cli: {method} {path} -> HTTP {exc.code} via "
              f"loopback; retrying tailnet", file=sys.stderr)
        return _http(method, path, body, TAILNET_API)
    except Exception:
        if API != LOOPBACK_API:
            raise
        return _http(method, path, body, TAILNET_API)


def _http(method: str, path: str, body: bytes | None, api: str) -> dict:
    req = urllib.request.Request(
        api + path, data=body, method=method,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_S) as r:
        return json.loads(r.read() or "{}")


def api_mode() -> int:
    """__api — raw board-api call on localhost. stdin carries a JSON
    envelope {method, path, payload}; response JSON on stdout. Used by
    the --ssh transport (keeps '&' in query strings intact)."""
    try:
        env = json.loads(sys.stdin.buffer.read() or b"{}")
    except json.JSONDecodeError:
        env = {}
    method = env.get("method") or "GET"
    path = env.get("path") or "/cards"
    payload = env.get("payload")
    body = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        "http://127.0.0.1:8787" + path, data=body, method=method,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_S) as r:
            sys.stdout.write(r.read().decode() or "{}")
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)[:300]}))
        return 2


def main() -> int:
    # hidden raw-API mode used by --ssh transport
    if len(sys.argv) >= 2 and sys.argv[1] == "__api":
        return api_mode()
    ap = argparse.ArgumentParser()
    ap.add_argument("--ssh", default=None,
                    help="run the API call on this host (e.g. idc03)")
    ap.add_argument("--api", default=None, help="override BOARD_API")
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("get")
    g.add_argument("id", nargs="?")
    g.add_argument("--column")
    g.add_argument("--limit", type=int, default=50)

    c = sub.add_parser("card")
    c.add_argument("--id", required=True)
    c.add_argument("--title", required=True)
    c.add_argument("--column", default="backlog")
    c.add_argument("--priority", default="medium",
                   choices=["high", "medium", "low"],
                   help="card priority — must match board-api PRIORITIES")
    c.add_argument("--brief", default="")
    c.add_argument("--spec", default="")
    c.add_argument("--program", default="")
    c.add_argument("--tag", action="append", default=[])
    c.add_argument("--set", action="append", default=[],
                   metavar="K=V", help="extra card fields")

    cm = sub.add_parser("comment")
    cm.add_argument("id")
    cm.add_argument("text")
    cm.add_argument("--from", dest="frm", default="devin")

    ac = sub.add_parser("action")
    ac.add_argument("id")
    ac.add_argument("do", choices=["move", "claim", "release", "close",
                                   "retire", "queue", "retry"])
    ac.add_argument("column", nargs="?")
    ac.add_argument("--reason", default="",
                    help="required retirement reason for do=retire")
    ac.add_argument("--from", dest="frm", default="devin")

    rq = sub.add_parser("request")
    rq.add_argument("id")
    rq.add_argument("text")
    rq.add_argument("--options", default="",
                    help="pipe-separated plain-string options")
    rq.add_argument("--option", action="append", default=[],
                    metavar="ID|LABEL|ACTION",
                    help="dict option {id,label,action}; action one of "
                         "queue|retry|close|hold|none (optional); a bare "
                         "word stays a plain string option")
    rq.add_argument("--suggested", default="",
                    help="recommended option (must match an option); "
                         "auto-derived when exactly one option carries "
                         "recommended:true or ★ — the ssot-optimize "
                         "gate flags open requests without it")
    rq.add_argument("--from", dest="frm", default="devin")

    rs = sub.add_parser("respond")
    rs.add_argument("id")
    rs.add_argument("request_id")
    rs.add_argument("text")
    rs.add_argument("--from", dest="frm", default="devin")

    cs = sub.add_parser(
        "card-set",
        help="edit routing fields (lane/executor/model/tags) or stamp "
             "card-level fields (spec_verified/priority/ansible) on an "
             "existing card via POST /card-set")
    cs.add_argument("id")
    cs.add_argument("--lane", default=None,
                    help="new action.lane; '' clears it")
    cs.add_argument("--executor", default=None,
                    help="new action.executor; '' clears it")
    cs.add_argument("--model", default=None,
                    help="new action.model; '' clears it")
    cs.add_argument("--tags", default=None,
                    help="comma list — replaces card tags wholesale")
    cs.add_argument("--tag-add", default=None,
                    help="comma list — added to existing tags")
    cs.add_argument("--tag-remove", default=None,
                    help="comma list — removed from existing tags")
    cs.add_argument("--spec-verified", default=None,
                    help="stamp spec_verified=YYYY-MM-DD (re-verified "
                         "spec's infra refs); '' clears it")
    cs.add_argument("--ref", default=None,
                    help="renumber the card's ref — CAT-NNNN literal or "
                         "'next' (alloc_ref sequence); refused when "
                         "another card already carries it")
    cs.add_argument("--priority", default=None,
                    choices=["high", "medium", "low", "clear"],
                    help="card priority — must match board-api "
                         "PRIORITIES ('clear' removes the field); "
                         "bumps/lowerings are audited in comms "
                         "(card-level field, works on any card)")
    cs.add_argument("--ansible", default=None,
                    help="ansible-first disposition (OPS-3150): a "
                         "playbook path or 'na: <reason>'; '' clears it")
    cs.add_argument("--reason", required=True,
                    help="why the routing changed (audited in comms)")
    cs.add_argument("--from", dest="frm", default="devin")

    args = ap.parse_args()
    if args.api:
        global API
        API = args.api
    ssh = args.ssh

    try:
        if args.cmd == "get":
            qs = f"?limit={args.limit}"
            if args.id:
                qs += f"&id={args.id}"
            if args.column:
                qs += f"&column={args.column}"
            out = call("GET", f"/cards{qs}", None, ssh)
        elif args.cmd == "card":
            payload = {"id": args.id, "title": args.title,
                       "column": args.column, "priority": args.priority,
                       "brief": args.brief, "spec": args.spec,
                       "program": args.program,
                       "tags": args.tag}
            for kv in args.set:
                k, _, v = kv.partition("=")
                payload[k] = v
            out = call("POST", "/card", payload, ssh)
        elif args.cmd == "comment":
            out = call("POST", "/comment",
                       {"id": args.id, "from": args.frm,
                        "text": args.text}, ssh)
        elif args.cmd == "action":
            if args.do == "retire" and not args.reason.strip():
                raise ValueError("action retire needs --reason")
            out = call("POST", "/action",
                       {"id": args.id, "from": args.frm, "do": args.do,
                        "column": args.column,
                        **({"reason": args.reason} if args.do == "retire"
                           else {})}, ssh)
        elif args.cmd == "request":
            options = args.options.split("|") if args.options else []
            for spec in args.option:
                parts = [p.strip() for p in spec.split("|")]
                if len(parts) == 1:
                    options.append(parts[0])
                    continue
                if len(parts) > 3 or not parts[0] or not parts[1]:
                    raise ValueError(
                        "--option needs 'id|label' or 'id|label|action'")
                opt = {"id": parts[0], "label": parts[1]}
                if len(parts) == 3:
                    act = parts[2].lower()
                    if act not in ("queue", "retry", "close", "hold",
                                   "none"):
                        raise ValueError(
                            "option action must be queue|retry|close|"
                            "hold|none")
                    opt["action"] = act
                options.append(opt)
            body = {"id": args.id, "from": args.frm,
                    "ask": args.text}
            if options:
                body["options"] = options
            if args.suggested:
                body["suggested"] = args.suggested
            out = call("POST", "/request", body, ssh)
        elif args.cmd == "card-set":
            s = {}
            if args.lane is not None:
                s["lane"] = args.lane
            if args.executor is not None:
                s["executor"] = args.executor
            if args.model is not None:
                s["model"] = args.model
            if args.tags is not None:
                s["tags"] = [t.strip() for t in args.tags.split(",")
                             if t.strip()]
            if args.tag_add is not None or args.tag_remove is not None:
                s["tags"] = {
                    "add": [t.strip() for t in
                            (args.tag_add or "").split(",") if t.strip()],
                    "remove": [t.strip() for t in
                               (args.tag_remove or "").split(",")
                               if t.strip()]}
            if args.spec_verified is not None:
                s["spec_verified"] = args.spec_verified
            if args.ref is not None:
                s["ref"] = args.ref
            if args.priority is not None:
                s["priority"] = ("" if args.priority == "clear"
                                 else args.priority)
            if args.ansible is not None:
                s["ansible"] = args.ansible
            if not s:
                raise ValueError(
                    "nothing to set — pass --lane/--executor/--model/"
                    "--tags/--tag-add/--tag-remove/--spec-verified/"
                    "--ref/--priority/--ansible")
            out = call("POST", "/card-set",
                       {"id": args.id, "from": args.frm,
                        "set": s, "reason": args.reason}, ssh)
        else:
            out = call("POST", "/respond",
                       {"id": args.id, "request_id": args.request_id,
                        "from": args.frm, "answer": args.text}, ssh)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)[:300]}))
        return 2
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
