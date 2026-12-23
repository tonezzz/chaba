#!/usr/bin/env python3
"""Shared Telegram outbound for the gold jobs (OPS-2107).

Transport auto-select:
- ~/.config/secrets/gold-tg-bot.env present with GOLD_TG_TOKEN +
  GOLD_TG_CHAT_ID -> direct Bot API (api.telegram.org), the dedicated
  @ChabaGoldBot posting into the 'ChabaGold' group. Optional
  GOLD_TG_THREAD_ID for forum topics.
- otherwise -> legacy relay fallback (ssh idc03 loopback /send), kept so
  the jobs keep working before the bot creds land.

All senders return a normalized dict {"ok": bool, "message_id": int|None}
or None on transport failure — callers decide fallback policy.
"""
import json
import os
import subprocess
import urllib.request
from pathlib import Path

SECRETS = Path.home() / ".config" / "secrets" / "gold-tg-bot.env"


def gold_bot_creds():
    """(token, chat_id, thread_id|None) from the secrets env file, or None."""
    if not SECRETS.exists():
        return None
    env = {}
    try:
        for line in SECRETS.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        return None
    token, chat = env.get("GOLD_TG_TOKEN"), env.get("GOLD_TG_CHAT_ID")
    if not token or not chat:
        return None
    thread = env.get("GOLD_TG_THREAD_ID") or None
    return token, chat, int(thread) if thread else None


def _tg_api(token, method, payload):
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/{method}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=12) as r:
        return json.loads(r.read())


def send_gold_bot(text, edit_message_id=None):
    """Direct @ChabaGoldBot send/edit. None if creds absent or transport
    fails; dict {ok, message_id} otherwise (ok=False on API-level error)."""
    creds = gold_bot_creds()
    if creds is None:
        return None
    token, chat, thread = creds
    try:
        if edit_message_id is not None:
            res = _tg_api(token, "editMessageText", {
                "chat_id": chat, "message_id": int(edit_message_id),
                "text": text[:4000]})
        else:
            payload = {"chat_id": chat, "text": text[:4000]}
            if thread is not None:
                payload["message_thread_id"] = thread
            res = _tg_api(token, "sendMessage", payload)
        if not res.get("ok"):
            return {"ok": False, "message_id": None}
        mid = (res.get("result") or {}).get("message_id")
        return {"ok": True,
                "message_id": int(mid) if mid is not None else None}
    except Exception:
        return None


def send_gold_bot_photo(path, caption=""):
    """Direct @ChabaGoldBot sendPhoto (multipart/form-data). Returns the
    normalized {ok, message_id} dict, or None when creds are absent or
    the transport fails. No relay fallback — :8919 is text-only."""
    creds = gold_bot_creds()
    if creds is None:
        return None
    token, chat, thread = creds
    p = Path(path)
    if not p.exists():
        return {"ok": False, "message_id": None}
    boundary = "----chaba" + os.urandom(8).hex()
    fields = {"chat_id": str(chat), "caption": caption[:1000]}
    if thread is not None:
        fields["message_thread_id"] = str(thread)
    parts = []
    for k, v in fields.items():
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; "
            f'name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; "
        f'name="photo"; filename="{p.name}"\r\n'
        f"Content-Type: image/png\r\n\r\n".encode() + p.read_bytes()
        + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    body = b"".join(parts)
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendPhoto", data=body,
        headers={"Content-Type":
                 f"multipart/form-data; boundary={boundary}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            res = json.loads(r.read())
        if not res.get("ok"):
            return {"ok": False, "message_id": None}
        mid = (res.get("result") or {}).get("message_id")
        return {"ok": True,
                "message_id": int(mid) if mid is not None else None}
    except Exception:
        return None


def send_relay(port, text, thread_id=None, project_id=None,
               edit_message_id=None):
    """Legacy path: ssh idc03 -> curl 127.0.0.1:<port>/send.
    Returns parsed relay JSON or None on transport failure."""
    body = {"text": text[:3500]}
    if thread_id is not None:
        body["message_thread_id"] = int(thread_id)
    if project_id:
        body["project_id"] = project_id
    if edit_message_id is not None:
        body["edit_message_id"] = int(edit_message_id)
    try:
        r = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
             "idc03", f"curl -s -m 8 -X POST http://127.0.0.1:{port}/send "
             "-H 'Content-Type: application/json' --data-binary @-"],
            input=json.dumps(body), text=True, timeout=20,
            capture_output=True)
        try:
            return json.loads(r.stdout or "{}")
        except Exception:
            return {"ok": '"ok": true' in (r.stdout or "")}
    except Exception:
        return None
