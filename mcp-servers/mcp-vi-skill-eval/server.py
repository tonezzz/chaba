#!/usr/bin/env python3
"""mcp-vi-skill-eval — FastMCP stdio proxy for the vi-skill-eval door.

Exposes the trading skill-gym eval door (DEV-2430) to agent lanes —
clawbot (OpenClaw), hermes-driven loops, opencode-serve lanes, devin.
The door itself is a tailnet-only HTTP service on tony-dell
(scripts/trading/vi/vi-skill-eval-door.py, systemd vi-skill-eval-door.service,
100.68.142.13:8791) that runs vi-skill-eval.py stages 1-2 only —
it structurally cannot see or emit sealed-OOS verdicts, so this
proxy inherits that safety boundary for free. No API key: tailnet
bind is the auth.

Tools:
  vi_skill_health  -> GET /health   (ok, host, busy)
  vi_skill_list    -> GET /skills   (registered skills/*.yml ids)
  vi_skill_eval    -> POST /eval    (skill_id | skill_yml | skill_path)

Config (env):
  VI_SKILL_EVAL_URL   default http://100.68.142.13:8791

Eval latency: a real eval runs the metrics-contract harness — expect
~5-60s depending on panel cache warmth on tony-dell; the door is
single-flight (409 while busy). Set the lane's MCP requestTimeoutMs
generously (>= 120000) or pass timeout_s in the eval args.
"""
import json
import os
import urllib.error
import urllib.request
from typing import Any

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("vi-skill-eval")

BASE = os.environ.get(
    "VI_SKILL_EVAL_URL", "http://100.68.142.13:8791").rstrip("/")


def _call(method: str, path: str, payload: dict | None = None,
          timeout: int = 1900) -> dict[str, Any]:
    req = urllib.request.Request(
        BASE + path,
        method=method,
        data=(json.dumps(payload).encode() if payload is not None else None),
        headers={"Content-Type": "application/json"} if payload else {},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read())
        except Exception:  # noqa: BLE001
            return {"ok": False, "error": f"HTTP {e.code}"}
    except Exception as e:  # noqa: BLE001 — surface, don't crash the lane
        return {"ok": False, "error": f"door unreachable: {e}"}


@mcp.tool()
def vi_skill_health() -> dict:
    """Health of the vi skill eval door (tony-dell :8791).
    Returns ok/host/busy — check before eval; busy=true means another
    eval is in flight (the door is single-flight)."""
    return _call("GET", "/health", timeout=15)


@mcp.tool()
def vi_skill_list() -> dict:
    """List registered trading skills (skills/*.yml) the door can eval:
    id, version, author_agent, file, desc."""
    return _call("GET", "/skills", timeout=15)


@mcp.tool()
def vi_skill_eval(skill_id: str = "", skill_yml: str = "",
                  skill_path: str = "", screen_dates: str = "",
                  limit: int = 0, timeout_s: int = 0) -> dict:
    """Evaluate a trading skill through the metrics-contract harness
    (stages 1-2: screen + walk-forward on tuning dates — sealed OOS is
    unreachable by design). Give EXACTLY ONE of:
      skill_id    — slug of a registered skills/<id>.yml
      skill_yml   — raw YAML text of a skill file
      skill_path  — repo-relative path on the door's checkout
    Optional: screen_dates (comma list), limit (smoke-test row cap —
    changes ranks, never compare to reports), timeout_s (60-7200).
    Returns the verdict JSON: accepted | sealed-fail | oos-pending |
    rejected | insufficient-data | screen-fail."""
    payload: dict[str, Any] = {}
    for k, v in (("skill_id", skill_id), ("skill_yml", skill_yml),
                 ("skill_path", skill_path)):
        if v:
            payload[k] = v
    if screen_dates:
        payload["screen_dates"] = [
            d.strip() for d in screen_dates.split(",") if d.strip()]
    if limit:
        payload["limit"] = int(limit)
    if timeout_s:
        payload["timeout_s"] = int(timeout_s)
    if not payload:
        return {"ok": False,
                "error": "give exactly one of skill_id|skill_yml|skill_path"}
    return _call("POST", "/eval", payload,
                 timeout=max(70, int(timeout_s) + 30 if timeout_s else 1900))


if __name__ == "__main__":
    mcp.run()
