#!/usr/bin/env python3
"""Shared Telegram outbound for the gold jobs (OPS-2107).

Transport auto-select:
- ~/.config/secrets/gold-tg-bot.env present with GOLD_TG_TOKEN +
  GOLD_TG_CHAT_ID -> direct Bot API (api.telegram.org), the dedicated
  @ChabaGoldBot posting into the 'ChabaGold' group. Optional
  GOLD_TG_THREAD_ID for forum topics; GOLD_TG_MARKET_THREAD_ID pins the
  consolidated market topic (card tg-market-brief-consolidation).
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
# Durable market-topic binding — written by ensure_market_topic() after
# createForumTopic succeeds (ChabaGold must have Topics enabled first;
# until then market_thread_id() is None and callers reply-chain instead).
MARKET_TOPIC_STATE = Path.home() / ".local" / "state" / \
    "chaba-gold-market-topic.json"
MARKET_TOPIC_NAME = "market"


def _gold_bot_env():
    """Full parsed gold-tg-bot.env dict, or {} when absent/unreadable."""
    if not SECRETS.exists():
        return {}
    env = {}
    try:
        for line in SECRETS.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        return {}
    return env


def gold_bot_creds():
    """(token, chat_id, thread_id|None) from the secrets env file, or None."""
    env = _gold_bot_env()
    token, chat = env.get("GOLD_TG_TOKEN"), env.get("GOLD_TG_CHAT_ID")
    if not token or not chat:
        return None
    thread = env.get("GOLD_TG_THREAD_ID") or None
    return token, chat, int(thread) if thread else None


def market_thread_id():
    """ChabaGold 'market' forum topic id, or None when the group has no
    Topics enabled / the topic was never created. Resolution order:
    GOLD_TG_MARKET_THREAD_ID env -> persisted state file."""
    env = _gold_bot_env()
    raw = env.get("GOLD_TG_MARKET_THREAD_ID")
    if raw:
        try:
            return int(raw)
        except (TypeError, ValueError):
            pass
    try:
        st = json.loads(MARKET_TOPIC_STATE.read_text())
        tid = int(st.get("thread_id") or 0)
        return tid or None
    except Exception:
        return None


def _is_forum(token, chat):
    try:
        res = _tg_api(token, "getChat", {"chat_id": chat})
        return bool((res.get("result") or {}).get("is_forum"))
    except Exception:
        return False


def ensure_market_topic(state_path=None):
    """Idempotent: return the ChabaGold 'market' topic thread_id, creating
    it via createForumTopic when the group is a forum and no binding
    exists yet. None when creds are absent or Topics aren't enabled —
    callers then reply-chain under the day's anchor message instead."""
    creds = gold_bot_creds()
    if creds is None:
        return None
    token, chat, _thread = creds
    existing = market_thread_id()
    if existing is not None:
        return existing
    if not _is_forum(token, chat):
        return None
    try:
        res = _tg_api(token, "createForumTopic",
                      {"chat_id": chat, "name": MARKET_TOPIC_NAME})
        tid = int((res.get("result") or {}).get("message_thread_id") or 0)
    except Exception:
        return None
    if not tid:
        return None
    path = Path(state_path) if state_path else MARKET_TOPIC_STATE
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(
            {"thread_id": tid, "name": MARKET_TOPIC_NAME,
             "chat_id": chat, "created_at": _now_iso()}))
    except OSError:
        pass
    return tid


def _now_iso():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _tg_api(token, method, payload):
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/{method}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=12) as r:
        return json.loads(r.read())


def send_gold_bot(text, edit_message_id=None, thread_id=None,
                  reply_to=None):
    """Direct @ChabaGoldBot send/edit. None if creds absent or transport
    fails; dict {ok, message_id} otherwise (ok=False on API-level error).
    thread_id overrides GOLD_TG_MARKET_THREAD_ID/GOLD_TG_THREAD_ID for
    this call; reply_to sets reply_parameters (thread replies under a
    previous message — the market-brief consolidation anchor)."""
    creds = gold_bot_creds()
    if creds is None:
        return None
    token, chat, env_thread = creds
    try:
        if edit_message_id is not None:
            res = _tg_api(token, "editMessageText", {
                "chat_id": chat, "message_id": int(edit_message_id),
                "text": text[:4000]})
        else:
            payload = {"chat_id": chat, "text": text[:4000]}
            tid = thread_id if thread_id is not None else env_thread
            if tid is not None:
                payload["message_thread_id"] = int(tid)
            if reply_to is not None:
                payload["reply_parameters"] = {
                    "message_id": int(reply_to)}
            res = _tg_api(token, "sendMessage", payload)
        if not res.get("ok"):
            return {"ok": False, "message_id": None}
        mid = (res.get("result") or {}).get("message_id")
        return {"ok": True,
                "message_id": int(mid) if mid is not None else None}
    except Exception:
        return None


def send_gold_bot_photo(path, caption="", thread_id=None, reply_to=None):
    """Direct @ChabaGoldBot sendPhoto (multipart/form-data). Returns the
    normalized {ok, message_id} dict, or None when creds are absent or
    the transport fails. No relay fallback — :8919 is text-only.
    thread_id/reply_to mirror send_gold_bot (market topic + thread
    replies under the day's brief anchor)."""
    creds = gold_bot_creds()
    if creds is None:
        return None
    token, chat, env_thread = creds
    p = Path(path)
    if not p.exists():
        return {"ok": False, "message_id": None}
    boundary = "----chaba" + os.urandom(8).hex()
    fields = {"chat_id": str(chat), "caption": caption[:1000]}
    tid = thread_id if thread_id is not None else env_thread
    if tid is not None:
        fields["message_thread_id"] = str(int(tid))
    if reply_to is not None:
        fields["reply_parameters"] = json.dumps(
            {"message_id": int(reply_to)})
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


def delete_gold_bot_message(message_id):
    """Best-effort deleteMessage for a card this bot posted (topic
    migration cleanup — a card re-posted into the 'market' topic must
    not leave a frozen duplicate in the main chat). True on API ok."""
    creds = gold_bot_creds()
    if creds is None or message_id is None:
        return False
    token, chat, _thread = creds
    try:
        res = _tg_api(token, "deleteMessage",
                      {"chat_id": chat, "message_id": int(message_id)})
        return bool(res.get("ok"))
    except Exception:
        return False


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
