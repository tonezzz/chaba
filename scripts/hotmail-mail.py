#!/usr/bin/env python3
"""hotmail-mail — read Tony's Hotmail/Outlook.com mailbox via Microsoft Graph.

Basic-auth IMAP is dead for consumer MSA accounts (Microsoft removed it
2024-09-16); this client uses OAuth2 against
login.microsoftonline.com/{tenant} and calls Graph REST. Stdlib only —
no msal/requests dependency, runs on any managed host.

Credentials: ~/.config/secrets/hotmail-mail.env (0600, ansible secrets
slot `hotmail-mail.env` on tony-dell + idc03):
  HOTMAIL_CLIENT_ID     Entra app registration (public client)
  HOTMAIL_TENANT        `consumers` for personal MSA
  HOTMAIL_REFRESH_TOKEN vault-backed refresh token (the durable secret)
  HOTMAIL_USER          account email (informational)
  HOTMAIL_TOKEN_URL / HOTMAIL_GRAPH_BASE / HOTMAIL_SCOPES optional overrides

Subcommands:
  auth                    one-time device-code flow; writes refresh token
  whoami                  GET /me (proves token works)
  list [--unread] [-n N]  recent messages (id, from, subject, date)
  search <text>           Graph $search over subject/body/sender
  read <message-id>       headers + body preview of one message

Refresh tokens rotate on use: a rotated HOTMAIL_REFRESH_TOKEN is written
back to the env file (0600 preserved). Re-vault periodically so the
vault copy doesn't go stale (secrets-vault refresh is a manual step).
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ENV_FILE = Path(os.path.expanduser("~/.config/secrets/hotmail-mail.env"))
STATE_DIR = Path(os.path.expanduser("~/.local/state/hotmail-mail"))
TOKEN_CACHE = STATE_DIR / "token.json"

DEFAULT_TENANT = "consumers"
DEFAULT_SCOPES = (
    "https://graph.microsoft.com/Mail.Read "
    "https://graph.microsoft.com/Mail.ReadWrite "
    "https://graph.microsoft.com/Mail.Send "
    "https://graph.microsoft.com/User.Read "
    "offline_access"
)
DEVICECODE_URL = "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/devicecode"
TOKEN_URL = "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"
GRAPH_BASE = "https://graph.microsoft.com/v1.0"
GRAPH_SCOPE_PREFIX = "https://graph.microsoft.com/"

UA = "chaba-hotmail-mail/1.0"


def load_env(path=ENV_FILE):
    env = {}
    try:
        for line in open(path):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    except OSError:
        pass
    return env


def save_env(env, path=ENV_FILE):
    """Rewrite the env file 0600, preserving unrelated keys."""
    existing = load_env(path)
    existing.update({k: v for k, v in env.items() if v is not None})
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w") as f:
        for k in sorted(existing):
            f.write(f"{k}={existing[k]}\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _post(url, data):
    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(
        url, data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": UA},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")
        try:
            # OAuth error bodies are JSON ({"error": "authorization_pending", ...})
            # — return them so callers can branch on `error` (device flow polls).
            return json.loads(detail)
        except Exception:
            raise SystemExit(f"token endpoint HTTP {e.code}: {detail[:400]}")


def _get_json(url, token):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}", "User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:400]
        raise SystemExit(f"Graph HTTP {e.code}: {detail}")


def env_get(env, key, default=None):
    return env.get(key) or default


def cmd_auth(args):
    env = load_env()
    client_id = env_get(env, "HOTMAIL_CLIENT_ID")
    if not client_id:
        raise SystemExit("HOTMAIL_CLIENT_ID missing from " + str(ENV_FILE))
    tenant = env_get(env, "HOTMAIL_TENANT", DEFAULT_TENANT)
    scopes = args.scopes or env_get(env, "HOTMAIL_SCOPES", DEFAULT_SCOPES)

    dc = _post(DEVICECODE_URL.format(tenant=tenant),
               {"client_id": client_id, "scope": scopes})
    print(f"Open {dc['verification_uri']} and enter code: {dc['user_code']}",
          flush=True)
    deadline = time.time() + dc.get("expires_in", 900)
    interval = dc.get("interval", 5)
    while time.time() < deadline:
        time.sleep(interval)
        resp = _post(TOKEN_URL.format(tenant=tenant), {
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
            "client_id": client_id,
            "device_code": dc["device_code"],
        })
        if "access_token" in resp:
            _store_tokens(env, resp, scopes)
            print("authorized — refresh token stored in " + str(ENV_FILE))
            return
        err = resp.get("error", "")
        if err == "authorization_pending":
            continue
        if err == "slow_down":
            interval += 5
            continue
        raise SystemExit(f"device flow failed: {resp}")
    raise SystemExit("device flow timed out")


def _store_tokens(env, resp, scopes):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    TOKEN_CACHE.write_text(json.dumps({
        "access_token": resp["access_token"],
        "expires_at": time.time() + resp.get("expires_in", 3600) - 60,
        "scope": resp.get("scope", scopes),
    }))
    os.chmod(TOKEN_CACHE, 0o600)
    if resp.get("refresh_token"):
        save_env({"HOTMAIL_REFRESH_TOKEN": resp["refresh_token"]})


def get_access_token(env):
    """Return a valid access token, refreshing (and persisting rotation)
    when the cache is cold."""
    try:
        cache = json.loads(TOKEN_CACHE.read_text())
        if cache.get("access_token") and cache.get("expires_at", 0) > time.time():
            return cache["access_token"]
    except Exception:
        pass
    client_id = env_get(env, "HOTMAIL_CLIENT_ID")
    refresh = env_get(env, "HOTMAIL_REFRESH_TOKEN")
    if not client_id or not refresh:
        raise SystemExit(
            "missing HOTMAIL_CLIENT_ID/HOTMAIL_REFRESH_TOKEN — "
            "run `hotmail-mail.py auth` first")
    tenant = env_get(env, "HOTMAIL_TENANT", DEFAULT_TENANT)
    resp = _post(TOKEN_URL.format(tenant=tenant), {
        "grant_type": "refresh_token",
        "client_id": client_id,
        "refresh_token": refresh,
        "scope": env_get(env, "HOTMAIL_SCOPES", DEFAULT_SCOPES),
    })
    if "access_token" not in resp:
        raise SystemExit(f"refresh failed: {resp}")
    _store_tokens(env, resp, env_get(env, "HOTMAIL_SCOPES", DEFAULT_SCOPES))
    return resp["access_token"]


def graph(env, path):
    base = env_get(env, "HOTMAIL_GRAPH_BASE", GRAPH_BASE).rstrip("/")
    token = get_access_token(env)
    return _get_json(f"{base}/{path.lstrip('/')}", token)


def _fmt_msg(m):
    frm = (m.get("from") or {}).get("emailAddress", {}).get("address", "?")
    name = (m.get("from") or {}).get("emailAddress", {}).get("name", "")
    sender = f"{name} <{frm}>" if name else frm
    return (f"{m.get('receivedDateTime', '')[:16]}  "
            f"{'UNREAD ' if m.get('isRead') is False else '      '}"
            f"{sender}\n      {m.get('subject', '(no subject)')[:100]}\n"
            f"      id={m.get('id', '')}")


def cmd_whoami(args):
    me = graph(load_env(), "me?$select=id,displayName,mail,userPrincipalName")
    print(json.dumps(me, indent=2))


def cmd_list(args):
    env = load_env()
    params = {
        "$top": str(args.n),
        "$orderby": "receivedDateTime desc",
        "$select": "id,subject,from,receivedDateTime,isRead",
    }
    if args.unread:
        params["$filter"] = "isRead eq false"
    path = "me/mailFolders/" + urllib.parse.quote(args.folder) + "/messages?" \
        + urllib.parse.urlencode(params)
    data = graph(env, path)
    for m in data.get("value", []):
        print(_fmt_msg(m))


def cmd_search(args):
    env = load_env()
    q = urllib.parse.quote(f'"{args.query}"')
    path = ("me/messages?$search=" + q +
            "&$top=" + str(args.n) +
            "&$select=id,subject,from,receivedDateTime,isRead")
    data = graph(env, path)
    for m in data.get("value", []):
        print(_fmt_msg(m))


def cmd_read(args):
    env = load_env()
    msg = graph(env, "me/messages/" + urllib.parse.quote(args.message_id) +
                "?$select=id,subject,from,toRecipients,ccRecipients,"
                "receivedDateTime,isRead,bodyPreview,body")
    body = (msg.get("body") or {}).get("content", "")
    print(f"Subject: {msg.get('subject')}")
    print(f"From:    {(msg.get('from') or {}).get('emailAddress', {})}")
    print(f"To:      {[r.get('emailAddress', {}).get('address') for r in msg.get('toRecipients', [])]}")
    print(f"Date:    {msg.get('receivedDateTime')}")
    print(f"Read:    {msg.get('isRead')}")
    print(f"Id:      {msg.get('id')}")
    print("-" * 60)
    if args.full:
        # strip tags crudely for text bodies; HTML stays raw-ish
        import re
        text = re.sub(r"<[^>]+>", " ", body)
        text = re.sub(r"\s+", " ", text)
        print(text[:args.chars])
    else:
        print(msg.get("bodyPreview", ""))


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("auth", help="device-code flow; store refresh token")
    a.add_argument("--scopes", help="override scope string")
    a.set_defaults(fn=cmd_auth)

    sub.add_parser("whoami", help="GET /me").set_defaults(fn=cmd_whoami)

    l = sub.add_parser("list", help="list messages")
    l.add_argument("--unread", action="store_true")
    l.add_argument("-n", type=int, default=10)
    l.add_argument("--folder", default="inbox")
    l.set_defaults(fn=cmd_list)

    s = sub.add_parser("search", help="full-text search")
    s.add_argument("query")
    s.add_argument("-n", type=int, default=10)
    s.set_defaults(fn=cmd_search)

    r = sub.add_parser("read", help="read one message")
    r.add_argument("message_id")
    r.add_argument("--full", action="store_true", help="body text, not just preview")
    r.add_argument("--chars", type=int, default=4000)
    r.set_defaults(fn=cmd_read)

    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
