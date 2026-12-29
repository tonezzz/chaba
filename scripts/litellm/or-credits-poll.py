#!/usr/bin/env python3
"""or-credits-poll.py — hourly OpenRouter /auth/key credits snapshot (idc03).

Appends {ts, limit, usage, remaining, limit_remaining, is_free_tier,
rate_limit} to ~/.local/state/litellm-spend/or-credits.jsonl. The delta
between consecutive `usage` values minus LiteLLM gateway OR spend is the
bypass-leak signal (consumers calling OR direct, outside the gateway).

Env: OPENROUTER_API_KEY (unit env_file: ~/.config/secrets/litellm.env)
"""
import json, os, time, urllib.request
from pathlib import Path

STATE = Path(os.environ.get("SPEND_HOOK_STATE",
    "~/.local/state/litellm-spend")).expanduser()
STATE.mkdir(parents=True, exist_ok=True)
OUT = STATE / "or-credits.jsonl"
KEY = os.environ.get("OPENROUTER_API_KEY", "")
if not KEY:
    raise SystemExit("OPENROUTER_API_KEY unset")

req = urllib.request.Request("https://openrouter.ai/api/v1/auth/key",
    headers={"Authorization": f"Bearer {KEY}"})
with urllib.request.urlopen(req, timeout=30) as r:
    d = json.loads(r.read()).get("data", {})

rec = {"ts": time.time(),
       "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
       "label": d.get("label"),
       "usage": d.get("usage"),
       "usage_daily": d.get("usage_daily"),
       "limit": d.get("limit"),
       "limit_remaining": d.get("limit_remaining"),
       "is_free_tier": d.get("is_free_tier"),
       "rate_limit": d.get("rate_limit")}
with OUT.open("a") as f:
    f.write(json.dumps(rec) + "\n")
print(json.dumps(rec))
