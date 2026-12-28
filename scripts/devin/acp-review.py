#!/usr/bin/env python3
"""acp-review - drive `devin acp --agent-type review` as a one-shot reviewer.

Unattended ACP review for merge-sweep/QC lanes (card
devin-sandbox-partial-containment-acp-review-blocked, probe 2026-12-28):

The review agent's `session/new` stalls indefinitely (>240 s, never
answers) when the user MCP config is loaded — tony-omen's
~/.config/devin/mcp_config.json carries ~17 servers and warm-up blocks
session creation. A scrubbed HOME with NO mcp_config.json completes
session/new in ~3.7 s and produces a correct review.

This script builds that scrubbed HOME per run:

  $SCRATCH/.config/devin/config.json   copy of the user config
  $SCRATCH/.local -> ~/.local          symlink: credentials.toml, cli
                                     sessions.db, plugins all resolve
                                     to the real ones, so review sessions
                                     stay visible in `devin list`
  (no mcp_config.json anywhere -> zero user-scope MCP servers;
   project-scope .devin/mcp_config*.json in --cwd still applies)

Usage:
  acp-review.py --cwd /path/to/worktree [--model M] [--prompt TEXT]
                [--prompt-file F] [--timeout SEC] [--devin BIN]

Prints the assembled review text to stdout. Exit 0 on end_turn,
2 on timeout, 3 on protocol/transport error.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

DEFAULT_MODEL = os.environ.get("DEVIN_MODEL", "swe-2-1-medium")
DEFAULT_TIMEOUT = 600

DEFAULT_PROMPT = (
    "Review the changes in this repository that are not yet on the default "
    "branch (use git to find the merge base and diff; also note uncommitted "
    "changes). Report correctness bugs, security issues, and spec gaps as a "
    "concise list ordered by severity. Do not modify any files."
)


class AcpError(Exception):
    pass


def scrubbed_home() -> str:
    """Minimal HOME: real .local (auth + session DB + plugins), config
    without mcp_config.json so user-scope MCP warm-up cannot stall
    session/new."""
    home = tempfile.mkdtemp(prefix="devin-acp-review-")
    real = os.path.expanduser("~")
    cfg = os.path.join(home, ".config", "devin")
    os.makedirs(cfg, exist_ok=True)
    src_cfg = os.path.join(real, ".config", "devin", "config.json")
    if os.path.isfile(src_cfg):
        shutil.copy2(src_cfg, os.path.join(cfg, "config.json"))
    os.symlink(os.path.join(real, ".local"), os.path.join(home, ".local"))
    return home


def pick_allow_option(params: dict) -> str | None:
    for opt in params.get("options") or []:
        kind = str(opt.get("kind", ""))
        if "allow" in kind:
            return opt.get("optionId") or opt.get("id")
    opts = params.get("options") or []
    return (opts[0].get("optionId") or opts[0].get("id")) if opts else None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cwd", default=os.getcwd(),
                    help="review target directory (ACP session cwd)")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--prompt", default=None)
    ap.add_argument("--prompt-file", default=None)
    ap.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT,
                    help="overall seconds before giving up (default 600)")
    ap.add_argument("--session-timeout", type=int, default=300,
                    help="seconds to wait for session/new (default 300)")
    ap.add_argument("--devin", default=None,
                    help="devin binary path (default: PATH, then ~/.local/bin)")
    ap.add_argument("--keep-home", action="store_true",
                    help="do not delete the scrubbed HOME afterwards")
    args = ap.parse_args()

    if args.prompt_file:
        with open(args.prompt_file, encoding="utf-8") as fh:
            prompt = fh.read()
    else:
        prompt = args.prompt or DEFAULT_PROMPT

    devin = args.devin or shutil.which("devin") or os.path.expanduser(
        "~/.local/bin/devin")
    if not os.path.isfile(devin) and shutil.which(devin) is None:
        sys.stderr.write("acp-review: devin binary not found: %s\n" % devin)
        return 3

    home = scrubbed_home()
    env = dict(os.environ)
    env["HOME"] = home
    # DEVIN_* env knobs pass through; strip nothing else.

    proc = subprocess.Popen(
        [devin, "acp", "--agent-type", "review", "--model", args.model],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, text=True, env=env, bufsize=1)

    out_lines: list[str] = []
    events: list[dict] = []
    state = {"session_id": None, "done": False, "error": None}
    cond = threading.Condition()

    def send(obj: dict) -> None:
        proc.stdin.write(json.dumps(obj) + "\n")
        proc.stdin.flush()

    def reader() -> None:
        try:
            for line in proc.stdout:
                line = line.strip()
                if not line:
                    continue
                out_lines.append(line)
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                handle(msg)
        except Exception as exc:  # transport closed
            with cond:
                state["error"] = state["error"] or ("transport: %s" % exc)
                cond.notify_all()

    def handle(msg: dict) -> None:
        # Agent -> client requests must be answered or the agent stalls.
        if "id" in msg and "method" in msg:
            method = msg["method"]
            params = msg.get("params") or {}
            if method == "session/request_permission":
                option = pick_allow_option(params)
                if option is None:
                    result = {"outcome": {"outcome": "cancelled"}}
                else:
                    result = {"outcome": {"outcome": "selected",
                                          "optionId": option}}
                send({"jsonrpc": "2.0", "id": msg["id"], "result": result})
                events.append({"permission": option})
                return
            # Unknown agent->client request: answer empty result so the
            # agent is not left waiting.
            send({"jsonrpc": "2.0", "id": msg["id"],
                  "result": {}})
            return
        if msg.get("method") == "session/update":
            upd = (msg.get("params") or {}).get("update") or {}
            kind = upd.get("sessionUpdate")
            if kind == "agent_message_chunk":
                text = (upd.get("content") or {}).get("text") or ""
                sys.stdout.write(text)
                sys.stdout.flush()
            elif kind == "agent_thought_chunk":
                pass  # thoughts are noise for a review artifact
            return
        if "id" in msg:
            with cond:
                if msg.get("error"):
                    state["error"] = "rpc error: %s" % json.dumps(
                        msg["error"])[:400]
                state["done"] = True
                cond.notify_all()

    threading.Thread(target=reader, daemon=True).start()

    deadline = time.time() + args.timeout

    def wait_reply(rid: int, timeout: float) -> dict | None:
        end = time.time() + timeout
        while time.time() < end and time.time() < deadline:
            for line in out_lines:
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if msg.get("id") == rid:
                    return msg
            if proc.poll() is not None:
                return None
            time.sleep(0.1)
        return None

    send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
          "params": {"protocolVersion": 1, "clientCapabilities": {}}})
    init = wait_reply(1, min(30.0, args.timeout))
    if init is None:
        sys.stderr.write("acp-review: initialize timed out or process "
                         "exited\n")
        return 3
    if init.get("error"):
        sys.stderr.write("acp-review: initialize error: %s\n"
                         % json.dumps(init["error"])[:400])
        return 3

    try:
        send({"jsonrpc": "2.0", "id": 2, "method": "session/new",
              "params": {"cwd": os.path.abspath(args.cwd),
                         "mcpServers": []}})
        # Wait for the session/new result specifically.
        new_deadline = time.time() + args.session_timeout
        session_id = None
        while time.time() < new_deadline and time.time() < deadline:
            for line in out_lines:
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if msg.get("id") == 2:
                    if msg.get("error"):
                        sys.stderr.write("acp-review: session/new error: %s\n"
                                         % json.dumps(msg["error"])[:400])
                        return 3
                    session_id = (msg.get("result") or {}).get("sessionId")
            if session_id:
                break
            if proc.poll() is not None:
                sys.stderr.write("acp-review: devin acp exited rc=%s\n"
                                 % proc.returncode)
                return 3
            time.sleep(0.25)
        if not session_id:
            sys.stderr.write(
                "acp-review: session/new timed out after %ds "
                "(MCP warm-up stall? see module docstring)\n"
                % args.session_timeout)
            return 2

        send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
              "params": {"sessionId": session_id,
                         "prompt": [{"type": "text", "text": prompt}]}})

        # Wait for the id=3 reply (stopReason) or overall deadline.
        while time.time() < deadline:
            got = False
            for line in out_lines:
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if msg.get("id") == 3:
                    got = True
                    break
            if got or proc.poll() is not None:
                break
            time.sleep(0.5)
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
        if state["error"]:
            sys.stderr.write("acp-review: %s\n" % state["error"])
            return 3
        return 0
    finally:
        if proc.poll() is None:
            proc.kill()
        if not args.keep_home:
            shutil.rmtree(home, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
