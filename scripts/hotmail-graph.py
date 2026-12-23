#!/usr/bin/env python3
"""hotmail-graph — Tony's Hotmail/Outlook.com account via Microsoft Graph.

Basic-auth IMAP is dead for consumer MSA accounts (Microsoft removed it
2024-09-16); this client uses OAuth2 against
login.microsoftonline.com/{tenant} and calls Graph REST. Stdlib only —
no msal/requests dependency, runs on any managed host.

One Entra app registration (`chaba-hotmail`, public client) + one refresh
token covers every delegated scope consented on it: Mail.*, Calendars,
Tasks (To Do), Contacts, Files (OneDrive), User.Read.

Credentials: ~/.config/secrets/hotmail-graph.env (0600, ansible secrets
slot `hotmail-graph.env` on tony-dell + idc03):
  HOTMAIL_CLIENT_ID     Entra app registration (public client)
  HOTMAIL_TENANT        `common` for this MSA-backed tenant
  HOTMAIL_REFRESH_TOKEN vault-backed refresh token (the durable secret)
  HOTMAIL_USER          account email (informational)
  HOTMAIL_SCOPES        optional scope-string override
  HOTMAIL_GRAPH_BASE    optional Graph base override

Subcommands:
  auth                    one-time device-code flow; writes refresh token
  whoami                  GET /me (proves token works)
  mail-list [--unread] [-n N] [--folder F]   recent messages
  mail-search <text> [-n N]                  Graph $search
  mail-read <message-id> [--full]            headers + body preview
  calendar [--days N]    upcoming events (Asia/Bangkok display)
  tasks                  To Do task lists + open tasks
  contacts [query] [-n N]                     contacts list/search
  files [--path /]       OneDrive folder listing

Refresh tokens rotate on use: a rotated HOTMAIL_REFRESH_TOKEN is written
back to the env file (0600 preserved). Re-vault periodically so the
vault copy doesn't go stale (secrets-vault refresh is a manual step —
tracked on card hotmail-refresh-token-vault-drift).
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ENV_FILE = Path(os.path.expanduser("~/.config/secrets/hotmail-graph.env"))
STATE_DIR = Path(os.path.expanduser("~/.local/state/hotmail-graph"))
TOKEN_CACHE = STATE_DIR / "token.json"

DEFAULT_TENANT = "common"
DEFAULT_SCOPES = (
    "https://graph.microsoft.com/Mail.Read "
    "https://graph.microsoft.com/Mail.ReadWrite "
    "https://graph.microsoft.com/Mail.Send "
    "https://graph.microsoft.com/Calendars.ReadWrite "
    "https://graph.microsoft.com/Tasks.ReadWrite "
    "https://graph.microsoft.com/Contacts.ReadWrite "
    "https://graph.microsoft.com/Files.ReadWrite "
    "https://graph.microsoft.com/User.Read "
    "offline_access"
)
DEVICECODE_URL = "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/devicecode"
TOKEN_URL = "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"
GRAPH_BASE = "https://graph.microsoft.com/v1.0"
BANGKOK = timezone(timedelta(hours=7), "ICT")

UA = "chaba-hotmail-graph/1.0"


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


def _get_json(url, token, headers=None):
    h = {"Authorization": f"Bearer {token}", "User-Agent": UA}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, headers=h)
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
    if "device_code" not in dc:
        raise SystemExit(f"devicecode request failed: {dc}")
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


def _cached_access_token():
    try:
        cache = json.loads(TOKEN_CACHE.read_text())
        if cache.get("access_token") and cache.get("expires_at", 0) > time.time():
            return cache["access_token"]
    except Exception:
        pass
    return None


def get_access_token(env):
    """Return a valid access token, refreshing (and persisting rotation)
    when the cache is cold. The refresh runs under an flock so concurrent
    callers can't redeem the same refresh token twice."""
    tok = _cached_access_token()
    if tok:
        return tok
    client_id = env_get(env, "HOTMAIL_CLIENT_ID")
    refresh = env_get(env, "HOTMAIL_REFRESH_TOKEN")
    if not client_id or not refresh:
        raise SystemExit(
            "missing HOTMAIL_CLIENT_ID/HOTMAIL_REFRESH_TOKEN — "
            "run `hotmail-graph.py auth` first")
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    import fcntl
    with open(STATE_DIR / "refresh.lock", "w") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        tok = _cached_access_token()  # another caller may have refreshed
        if tok:
            return tok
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


def graph(env, path, headers=None):
    base = env_get(env, "HOTMAIL_GRAPH_BASE", GRAPH_BASE).rstrip("/")
    token = get_access_token(env)
    return _get_json(f"{base}/{path.lstrip('/')}", token, headers)


def graph_list(env, path, limit):
    """GET a Graph collection following @odata.nextLink up to `limit` items."""
    base = env_get(env, "HOTMAIL_GRAPH_BASE", GRAPH_BASE).rstrip("/")
    token = get_access_token(env)
    url = f"{base}/{path.lstrip('/')}"
    out = []
    while url and len(out) < limit:
        data = _get_json(url, token)
        out.extend(data.get("value", []))
        url = data.get("@odata.nextLink")
    return out[:limit]


def graph_write(env, method, path, payload=None):
    """PATCH/POST a Graph resource. Returns (status, parsed-body-or-None)."""
    base = env_get(env, "HOTMAIL_GRAPH_BASE", GRAPH_BASE).rstrip("/")
    token = get_access_token(env)
    url = f"{base}/{path.lstrip('/')}"
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token}", "User-Agent": UA,
        "Content-Type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read()
            return r.status, (json.loads(body) if body else None)
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:400]
        raise SystemExit(f"Graph {method} {path} HTTP {e.code}: {detail}")


def _fmt_msg(m):
    frm = (m.get("from") or {}).get("emailAddress", {}).get("address", "?")
    name = (m.get("from") or {}).get("emailAddress", {}).get("name", "")
    sender = f"{name} <{frm}>" if name else frm
    return (f"{m.get('receivedDateTime', '')[:16]}  "
            f"{'UNREAD ' if m.get('isRead') is False else '      '}"
            f"{sender}\n      {m.get('subject', '(no subject)')[:100]}\n"
            f"      id={m.get('id', '')}")


# ---- mail ---------------------------------------------------------------

def cmd_mail_list(args):
    env = load_env()
    params = {
        "$top": str(args.n),
        "$orderby": "receivedDateTime desc",
        "$select": "id,subject,from,receivedDateTime,isRead,hasAttachments",
    }
    filters = []
    if args.unread:
        filters.append("isRead eq false")
    if args.read:
        filters.append("isRead eq true")
    if args.older_than:
        from datetime import datetime, timedelta, timezone
        cutoff = (datetime.now(timezone.utc)
                  - timedelta(days=args.older_than)).strftime(
                      "%Y-%m-%dT%H:%M:%SZ")
        filters.append(f"receivedDateTime lt {cutoff}")
    if args.newer_than:
        from datetime import datetime, timedelta, timezone
        cutoff = (datetime.now(timezone.utc)
                  - timedelta(days=args.newer_than)).strftime(
                      "%Y-%m-%dT%H:%M:%SZ")
        filters.append(f"receivedDateTime ge {cutoff}")
    if filters:
        params["$filter"] = " and ".join(filters)
    path = "me/mailFolders/" + urllib.parse.quote(args.folder) + "/messages?" \
        + urllib.parse.urlencode(params)
    msgs = graph_list(env, path, args.n)
    if args.json:
        print(json.dumps(msgs, indent=2))
        return
    for m in msgs:
        print(_fmt_msg(m))


def cmd_mail_search(args):
    env = load_env()
    q = urllib.parse.quote(f'"{args.query}"')
    path = ("me/messages?$search=" + q +
            "&$top=" + str(args.n) +
            "&$select=id,subject,from,receivedDateTime,isRead")
    msgs = graph_list(env, path, args.n)
    if args.json:
        print(json.dumps(msgs, indent=2))
        return
    for m in msgs:
        print(_fmt_msg(m))


def cmd_mail_read(args):
    env = load_env()
    msg = graph(env, "me/messages/" + urllib.parse.quote(args.message_id) +
                "?$select=id,subject,from,toRecipients,ccRecipients,"
                "receivedDateTime,isRead,bodyPreview,body")
    if args.json:
        print(json.dumps(msg, indent=2))
        return
    body = (msg.get("body") or {}).get("content", "")
    print(f"Subject: {msg.get('subject')}")
    print(f"From:    {(msg.get('from') or {}).get('emailAddress', {})}")
    print(f"To:      {[r.get('emailAddress', {}).get('address') for r in msg.get('toRecipients', [])]}")
    print(f"Date:    {msg.get('receivedDateTime')}")
    print(f"Read:    {msg.get('isRead')}")
    print(f"Id:      {msg.get('id')}")
    print("-" * 60)
    if args.full:
        text = re.sub(r"<[^>]+>", " ", body)
        text = re.sub(r"\s+", " ", text)
        print(text[:args.chars])
    else:
        print(msg.get("bodyPreview", ""))


# ---- mail writes (Mail.ReadWrite / Mail.Send consented) -----------------

def _folder_id(env, name):
    """Resolve a mail folder name to its Graph id (well-known names pass through)."""
    well_known = {"inbox", "drafts", "sentitems", "deleteditems",
                  "junkemail", "outbox", "archive"}
    if name.lower() in well_known or len(name) > 60:
        return name.lower() if name.lower() in well_known else name
    q = urllib.parse.quote(f"displayName eq '{name}'")
    data = graph(env, f"me/mailFolders?$filter={q}&$top=1&$select=id,displayName")
    folders = data.get("value", [])
    if not folders:
        raise SystemExit(f"mail folder not found: {name}")
    return folders[0]["id"]


def cmd_mail_mark_read(args):
    env = load_env()
    is_read = not args.unread
    marked = []
    for mid in args.message_id:
        graph_write(env, "PATCH", "me/messages/" + urllib.parse.quote(mid),
                    {"isRead": is_read})
        marked.append(mid)
        if not args.json:
            print(("marked read: " if is_read else "marked unread: ")
                  + mid[:40] + "...")
    if args.json:
        print(json.dumps(
            {"marked_read" if is_read else "marked_unread": marked}, indent=2))


def cmd_mail_delete(args):
    env = load_env()
    for mid in args.message_id:
        graph_write(env, "DELETE", "me/messages/" + urllib.parse.quote(mid))
        if not args.json:
            print("deleted: " + mid[:40] + "...")
    if args.json:
        print(json.dumps({"deleted": args.message_id}, indent=2))


def cmd_mail_folder_create(args):
    env = load_env()
    if args.parent:
        # childFolders endpoint — parentFolderId on POST /me/mailFolders
        # is ignored (folders always land at root)
        parent = _folder_id(env, args.parent)
        folder = graph_write(
            env, "POST",
            "me/mailFolders/" + urllib.parse.quote(parent) + "/childFolders",
            {"displayName": args.name})
    else:
        folder = graph_write(env, "POST", "me/mailFolders",
                             {"displayName": args.name})
    if args.json and folder[1]:
        print(json.dumps(folder[1], indent=2))
    else:
        print(f"created folder: {args.name}")


def cmd_mail_folder_delete(args):
    env = load_env()
    for name in args.folder:
        fid = _folder_id(env, name)
        graph_write(env, "DELETE", "me/mailFolders/" + urllib.parse.quote(fid))
        if not args.json:
            print(f"deleted folder: {name}")
    if args.json:
        print(json.dumps({"deleted": args.folder}, indent=2))


def cmd_mail_folder_list(args):
    env = load_env()
    base = "me/mailFolders"
    if args.parent:
        base += "/" + urllib.parse.quote(_folder_id(env, args.parent)) \
            + "/childFolders"
    data = graph(env, base + "?$top=200"
                 "&$select=id,displayName,totalItemCount,"
                 "unreadItemCount,childFolderCount")
    folders = data.get("value", [])
    if args.json:
        print(json.dumps(folders, indent=2))
    else:
        for f in folders:
            print(f"{f.get('displayName','?')}  ({f.get('totalItemCount',0)})")


def cmd_mail_move(args):
    env = load_env()
    dest = _folder_id(env, args.folder)
    moved = []
    failed = []
    for mid in args.message_id:
        try:
            graph_write(env, "POST",
                        "me/messages/" + urllib.parse.quote(mid) + "/move",
                        {"destinationId": dest})
            moved.append(mid)
            if not args.json:
                print(f"moved -> {args.folder}: {mid[:40]}...")
        except SystemExit as e:
            # per-id fault tolerance: one poison id (e.g. store-level
            # ErrorItemNotFound on PST-era items) must not strand the
            # rest of the chunk. Exit nonzero at the end if any failed.
            failed.append(mid)
            if not args.json:
                print(f"move FAILED {mid[:40]}...: {str(e)[:160]}")
    if args.json:
        # machine mode: structured result, rc=0 — caller inspects
        # moved[]/failed[] (partial failure is data, not an error).
        print(json.dumps({"moved": moved, "failed": failed,
                          "destination": args.folder}, indent=2))
        return
    if failed:
        raise SystemExit(f"{len(failed)}/{len(args.message_id)} moves failed")


def cmd_mail_send(args):
    env = load_env()
    body = args.body
    if args.body_file:
        body = Path(args.body_file).read_text()
    if not body:
        raise SystemExit("mail-send needs --body or --body-file")
    to = [{"emailAddress": {"address": a.strip()}}
          for a in args.to.split(",") if a.strip()]
    if not to:
        raise SystemExit("mail-send needs --to")
    message = {
        "subject": args.subject or "",
        "body": {"contentType": "Text", "content": body},
        "toRecipients": to,
    }
    if args.cc:
        message["ccRecipients"] = [
            {"emailAddress": {"address": a.strip()}}
            for a in args.cc.split(",") if a.strip()]
    if args.bcc:
        message["bccRecipients"] = [
            {"emailAddress": {"address": a.strip()}}
            for a in args.bcc.split(",") if a.strip()]
    graph_write(env, "POST", "me/sendMail",
                {"message": message, "saveToSentItems": True})
    print(f"sent to {', '.join(a['emailAddress']['address'] for a in to)}")


# ---- shared -------------------------------------------------------------

def cmd_whoami(args):
    me = graph(load_env(), "me?$select=id,displayName,mail,userPrincipalName")
    print(json.dumps(me, indent=2))


def _dt_bkk(node):
    """Graph dateTimeTimeZone node -> 'YYYY-MM-DD HH:MM ICT' (or raw if unparseable)."""
    try:
        dt = datetime.fromisoformat(node["dateTime"].replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(BANGKOK).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return node.get("dateTime", "?")


# ---- calendar -----------------------------------------------------------

def cmd_calendar(args):
    env = load_env()
    now = datetime.now(timezone.utc)
    start = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    end = (now + timedelta(days=args.days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    params = urllib.parse.urlencode({
        "startDateTime": start,
        "endDateTime": end,
        "$orderby": "start/dateTime",
        "$top": str(args.n),
        "$select": "subject,start,end,location,isAllDay,webLink",
    })
    data = graph(env, "me/calendarView?" + params)
    if args.json:
        print(json.dumps(data.get("value", []), indent=2))
        return
    for ev in data.get("value", []):
        s, e = ev.get("start", {}), ev.get("end", {})
        when = (f"{_dt_bkk(s)}" if ev.get("isAllDay")
                else f"{_dt_bkk(s)} -> {_dt_bkk(e)}")
        loc = f"  @ {ev['location']['displayName']}" if ev.get("location", {}).get("displayName") else ""
        print(f"{when}  {ev.get('subject', '(no subject)')}{loc}")


# ---- tasks (To Do) ------------------------------------------------------

def cmd_tasks(args):
    env = load_env()
    lists = graph(env, "me/todo/lists?$top=25").get("value", [])
    if args.json:
        out = []
        for tl in lists:
            tasks = graph(env,
                f"me/todo/lists/{tl['id']}/tasks?$top=100"
            ).get("value", [])
            out.append({"list": tl.get("displayName", "?"), "tasks": tasks})
        print(json.dumps(out, indent=2))
        return
    for tl in lists:
        tasks = graph(env,
            f"me/todo/lists/{tl['id']}/tasks?$top=100"
        ).get("value", [])
        open_tasks = [t for t in tasks if t.get("status") != "completed"]
        print(f"== {tl.get('displayName', '?')} ({len(open_tasks)} open / {len(tasks)})")
        for t in open_tasks:
            due = t.get("dueDateTime")
            due_s = f"  due {_dt_bkk(due)}" if due else ""
            print(f"   [{t.get('status', '?'):<11}] {t.get('title', '?')}{due_s}")


# ---- contacts -----------------------------------------------------------

def cmd_contacts(args):
    env = load_env()
    params = {"$top": str(args.n),
              "$select": "displayName,emailAddresses,mobilePhone,homePhones,businessPhones"}
    if args.query:
        params["$search"] = f'"{args.query}"'
    path = "me/contacts?" + urllib.parse.urlencode(params)
    contacts = graph(env, path).get("value", [])
    if args.json:
        print(json.dumps(contacts, indent=2))
        return
    for c in contacts:
        emails = ", ".join(e.get("address", "") for e in c.get("emailAddresses", []))
        phones = ", ".join(p for p in (c.get("mobilePhone"), c.get("homePhones"), c.get("businessPhones")) if p)
        extra = "  " + "; ".join(x for x in [emails, phones] if x)
        print(f"{c.get('displayName', '?')}{extra}")


# ---- files (OneDrive) ---------------------------------------------------

def cmd_files(args):
    env = load_env()
    path = args.path.strip("/")
    base = "me/drive/root" + (f"/{urllib.parse.quote(path)}" if path else "") + "/children"
    params = urllib.parse.urlencode({
        "$top": str(args.n),
        "$select": "name,size,lastModifiedDateTime,folder,file",
        "$orderby": "name",
    })
    items = graph(env, base + "?" + params).get("value", [])
    if args.json:
        print(json.dumps(items, indent=2))
        return
    for item in items:
        kind = "dir " if "folder" in item else "file"
        size = item.get("size", 0)
        size_s = f"{size/1024:.0f}K" if size < 1024*1024 else f"{size/1024/1024:.1f}M"
        print(f"{kind} {item.get('name', '?'):<50} {size_s:>8}  {item.get('lastModifiedDateTime', '')[:10]}")


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("auth", help="device-code flow; store refresh token")
    a.add_argument("--scopes", help="override scope string")
    a.set_defaults(fn=cmd_auth)

    sub.add_parser("whoami", help="GET /me").set_defaults(fn=cmd_whoami)

    l = sub.add_parser("mail-list", help="list messages")
    l.add_argument("--unread", action="store_true")
    l.add_argument("--read", action="store_true",
                   help="only read messages (isRead eq true)")
    l.add_argument("--older-than", type=int, default=0, metavar="DAYS",
                   help="only messages older than N days")
    l.add_argument("--newer-than", type=int, default=0, metavar="DAYS",
                   help="only messages newer than N days")
    l.add_argument("-n", type=int, default=10)
    l.add_argument("--folder", default="inbox")
    l.add_argument("--json", action="store_true", help="raw JSON output")
    l.set_defaults(fn=cmd_mail_list)

    s = sub.add_parser("mail-search", help="full-text search")
    s.add_argument("query")
    s.add_argument("-n", type=int, default=10)
    s.add_argument("--json", action="store_true", help="raw JSON output")
    s.set_defaults(fn=cmd_mail_search)

    r = sub.add_parser("mail-read", help="read one message")
    r.add_argument("message_id")
    r.add_argument("--full", action="store_true", help="body text, not just preview")
    r.add_argument("--chars", type=int, default=4000)
    r.add_argument("--json", action="store_true", help="raw JSON output")
    r.set_defaults(fn=cmd_mail_read)

    mr = sub.add_parser("mail-mark-read", help="mark messages read/unread")
    mr.add_argument("message_id", nargs="+")
    mr.add_argument("--unread", action="store_true",
                    help="mark unread instead of read")
    mr.add_argument("--json", action="store_true", help="raw JSON output")
    mr.set_defaults(fn=cmd_mail_mark_read)

    md = sub.add_parser("mail-delete", help="delete messages (to Deleted Items)")
    md.add_argument("message_id", nargs="+")
    md.add_argument("--json", action="store_true", help="raw JSON output")
    md.set_defaults(fn=cmd_mail_delete)

    fc = sub.add_parser("mail-folder-create", help="create a mail folder")
    fc.add_argument("name")
    fc.add_argument("--parent", default=None,
                    help="parent folder name or id")
    fc.add_argument("--json", action="store_true", help="raw JSON output")
    fc.set_defaults(fn=cmd_mail_folder_create)

    fd = sub.add_parser("mail-folder-delete",
                        help="delete mail folders by name or id")
    fd.add_argument("folder", nargs="+")
    fd.add_argument("--json", action="store_true", help="raw JSON output")
    fd.set_defaults(fn=cmd_mail_folder_delete)

    fl = sub.add_parser("mail-folder-list",
                        help="list mail folders (optionally children of --parent)")
    fl.add_argument("--parent", default=None,
                    help="parent folder name or id")
    fl.add_argument("--json", action="store_true", help="raw JSON output")
    fl.set_defaults(fn=cmd_mail_folder_list)

    mm = sub.add_parser("mail-move", help="move messages to a folder")
    mm.add_argument("message_id", nargs="+")
    mm.add_argument("--folder", required=True)
    mm.add_argument("--json", action="store_true", help="raw JSON output")
    mm.set_defaults(fn=cmd_mail_move)

    ms = sub.add_parser("mail-send", help="send an email")
    ms.add_argument("--to", required=True, help="comma-separated recipients")
    ms.add_argument("--cc")
    ms.add_argument("--bcc")
    ms.add_argument("--subject", default="")
    ms.add_argument("--body")
    ms.add_argument("--body-file")
    ms.set_defaults(fn=cmd_mail_send)

    c = sub.add_parser("calendar", help="upcoming events")
    c.add_argument("--days", type=int, default=14)
    c.add_argument("-n", type=int, default=25)
    c.add_argument("--json", action="store_true", help="raw JSON output")
    c.set_defaults(fn=cmd_calendar)

    t = sub.add_parser("tasks", help="To Do lists + open tasks")
    t.add_argument("--json", action="store_true", help="raw JSON output")
    t.set_defaults(fn=cmd_tasks)

    ct = sub.add_parser("contacts", help="list/search contacts")
    ct.add_argument("query", nargs="?")
    ct.add_argument("-n", type=int, default=25)
    ct.add_argument("--json", action="store_true", help="raw JSON output")
    ct.set_defaults(fn=cmd_contacts)

    f = sub.add_parser("files", help="OneDrive folder listing")
    f.add_argument("--path", default="/")
    f.add_argument("-n", type=int, default=50)
    f.add_argument("--json", action="store_true", help="raw JSON output")
    f.set_defaults(fn=cmd_files)

    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
