#!/usr/bin/env python3
"""Chaba tony-dell health agent: collect quick health checks and save a JSON snapshot."""
import json
import subprocess
import datetime
from pathlib import Path

MCP_DEBUG = Path.home() / ".local" / "bin" / "mcp-debug"
OUT_DIR = Path.home() / "var" / "chaba" / "health"
OUT_DIR.mkdir(parents=True, exist_ok=True)
SNAPSHOT = OUT_DIR / "tony-dell-snapshot.json"

CHECKS = {
    "systemctl": "systemctl list-units",
    "top_cpu": "ps -eo pid,ppid,cmd,%cpu --sort=-%cpu",
    "top_mem": "ps -eo pid,ppid,cmd,%mem --sort=-%mem",
    "free": "free -h",
}


def run_mcp_debug(command):
    try:
        proc = subprocess.run(
            [str(MCP_DEBUG), *command.split()],
            capture_output=True,
            text=True,
            timeout=120,
        )
        data = json.loads(proc.stdout or "{}")
        return data
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def main():
    results = {key: run_mcp_debug(cmd) for key, cmd in CHECKS.items()}
    snapshot = {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "host": "tony_dell",
        "ok": all(r.get("ok", False) for r in results.values()),
        "checks": results,
    }
    SNAPSHOT.write_text(json.dumps(snapshot, indent=2) + "\n")


if __name__ == "__main__":
    main()
