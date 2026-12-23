#!/usr/bin/env python3
"""Stdio proxy for the GitHub MCP server.

Works around a handshake race: some MCP clients send initialize +
notifications/initialized + tools/list in one batch. The upstream
GitHub MCP server rejects notifications/initialized before the
initialize response, so we gate the handshake and only forward the
notification (and any queued calls) after the server replies to
initialize.
"""
import json
import os
import queue
import subprocess
import sys
import threading


def _load_token() -> str:
    env_path = os.path.expanduser("~/.config/secrets/github-mcp.env")
    token = ""
    if os.path.isfile(env_path):
        with open(env_path) as f:
            for line in f:
                if line.startswith("GITHUB_ACCESS_TOKEN="):
                    token = line.strip().split("=", 1)[1]
                    break
    token = token or os.environ.get("GITHUB_ACCESS_TOKEN") or os.environ.get("GITHUB_PERSONAL_ACCESS_TOKEN") or os.environ.get("GITHUB_TOKEN")
    return token


def _server_cmd(token: str):
    # Clean up any orphaned github-mcp-server containers from previous runs.
    try:
        subprocess.run(
            ["podman", "rm", "-f"] + _github_containers(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=False,
        )
    except Exception:
        pass
    return [
        "podman", "run", "--rm", "-i",
        "-e", f"GITHUB_TOKEN={token}",
        "-e", f"GITHUB_ACCESS_TOKEN={token}",
        "-e", f"GITHUB_PERSONAL_ACCESS_TOKEN={token}",
        "ghcr.io/github/github-mcp-server:latest",
    ]


def _github_containers() -> list:
    try:
        result = subprocess.run(
            ["podman", "ps", "-aq", "--filter", "ancestor=ghcr.io/github/github-mcp-server:latest"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=10,
            check=False,
        )
        return [c for c in result.stdout.strip().splitlines() if c]
    except Exception:
        return []


def main():
    token = _load_token()
    if not token:
        print("ERROR: GITHUB_ACCESS_TOKEN not set", file=sys.stderr)
        sys.exit(1)

    proc = subprocess.Popen(
        _server_cmd(token),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=None,  # inherit stderr for logs
        text=True,
        bufsize=1,
    )

    handshake_done = threading.Event()
    response_queue = queue.Queue()
    init_id = None

    def stdout_reader():
        try:
            while True:
                line = proc.stdout.readline()
                if not line:
                    break
                if not handshake_done.is_set():
                    try:
                        response_queue.put(line, block=True, timeout=0.5)
                    except queue.Full:
                        # If the queue fills, just forward so we don't deadlock.
                        sys.stdout.write(line)
                        sys.stdout.flush()
                else:
                    sys.stdout.write(line)
                    sys.stdout.flush()
        finally:
            proc.stdout.close()

    reader = threading.Thread(target=stdout_reader, daemon=True)
    reader.start()

    try:
        pre_handshake_buffer = []
        for line in iter(sys.stdin.readline, ""):
            line = line.strip("\r\n")
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                # Forward malformed input as-is after handshake, otherwise drop.
                if handshake_done.is_set():
                    proc.stdin.write(line + "\n")
                    proc.stdin.flush()
                continue

            if not handshake_done.is_set():
                if msg.get("method") == "initialize" and "id" in msg:
                    init_id = msg["id"]
                    proc.stdin.write(line + "\n")
                    proc.stdin.flush()
                    # Wait for the initialize response.
                    while True:
                        resp_line = response_queue.get()
                        try:
                            resp = json.loads(resp_line)
                        except json.JSONDecodeError:
                            sys.stdout.write(resp_line)
                            sys.stdout.flush()
                            continue
                        # Forward the initialize response.
                        sys.stdout.write(resp_line)
                        sys.stdout.flush()
                        if resp.get("id") == init_id:
                            break
                    # Now we can flush buffered messages.
                    handshake_done.set()
                    # Send notifications/initialized first, then everything else in order.
                    buffered = sorted(
                        pre_handshake_buffer,
                        key=lambda m: 0 if m.get("method") == "notifications/initialized" else 1,
                    )
                    for m in buffered:
                        proc.stdin.write(json.dumps(m) + "\n")
                        proc.stdin.flush()
                    pre_handshake_buffer.clear()
                else:
                    pre_handshake_buffer.append(msg)
            else:
                proc.stdin.write(line + "\n")
                proc.stdin.flush()
    finally:
        try:
            proc.stdin.close()
        except Exception:
            pass
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    main()
