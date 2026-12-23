#!/usr/bin/env python3
"""gmail — Gmail API client for tonezzzz@gmail.com (stdlib only).

Token: ~/.config/secrets/ada-gmail-token.json
Scopes needed: gmail.readonly (list/read), gmail.modify (labels/read-state),
gmail.send (send). Token file is shared with scripts/ops/gmail-index.py.

Subcommands:
  whoami
  mail-list [--unread] [--query Q] [--max N] [--json]
  mail-search <query> [--max N] [--json]
  mail-read <message_id> [--full] [--json]
  mail-mark-read <id> [id...] [--json]
  mail-archive <id> [id...]      # remove INBOX label (reversible)
  mail-trash <id> [id...]        # move to Trash (30-day recovery)
  mail-send --to a@b --subject S (--body T | --body-file F) [--cc] [--bcc]
  label-list [--json]

Notes:
- "archive" = remove INBOX label; message stays in All Mail. Reversible.
- Bulk ops use users.messages.batchModify (up to 1000 ids/call).
- Quota: per-user-per-minute is tight; scripts should pace with sleeps.
"""
import argparse
import base64
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from email.utils import parsedate_to_datetime
from pathlib import Path

TOKEN_FILE = Path.home() / ".config/secrets/ada-gmail-token.json"
API = "https://gmail.googleapis.com/gmail/v1/users/me"
TOKEN_URI = "https://oauth2.googleapis.com/token"
PAGE = 500


def load_env():
    if not TOKEN_FILE.exists():
        raise SystemExit(f"missing token file {TOKEN_FILE}")
    return json.loads(TOKEN_FILE.read_text())


def access_token(env):
    req = urllib.request.Request(TOKEN_URI, data=urllib.parse.urlencode({
        "grant_type": "refresh_token", "client_id": env["client_id"],
        "client_secret": env["client_secret"],
        "refresh_token": env["refresh_token"]}).encode())
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())["access_token"]


TOK = None


def api(method, path, params=None, body=None, raw=False):
    global TOK
    env = load_env()
    if TOK is None:
        TOK = access_token(env)
    url = f"{API}/{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)
    data = json.dumps(body).encode() if body is not None else None
    for attempt in range(5):
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {TOK}",
            "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                payload = r.read()
                return payload if raw else json.loads(payload or b"{}")
        except urllib.error.HTTPError as e:
            if e.code == 401 and attempt == 0:
                TOK = access_token(env)
                continue
            if e.code in (403, 429) and attempt < 4:
                # quota/rate-limit: honor Retry-After or exponential backoff
                wait = int(e.headers.get("Retry-After") or 2 ** attempt * 5)
                time.sleep(min(wait, 60))
                continue
            detail = e.read()[:400].decode("utf-8", "replace")
            raise SystemExit(f"gmail api {method} {path} -> {e.code}: {detail}")
        except urllib.error.URLError as e:
            if attempt < 4:
                time.sleep(2 ** attempt)
                continue
            raise SystemExit(f"gmail api {method} {path} -> {e}")


def api_list(path, params=None, max_items=10000):
    """Paginate a list endpoint via pageToken."""
    params = dict(params or {})
    params["maxResults"] = PAGE
    out = []
    while len(out) < max_items:
        resp = api("GET", path, params)
        out.extend(resp.get("messages", []))
        tok = resp.get("nextPageToken")
        if not tok:
            break
        params["pageToken"] = tok
    return out[:max_items]


def headers_of(msg):
    return {h["name"].lower(): h["value"]
            for h in msg.get("payload", {}).get("headers", [])}


def summarize(msg):
    h = headers_of(msg)
    return {
        "id": msg["id"],
        "threadId": msg.get("threadId"),
        "date": h.get("date", ""),
        "from": h.get("from", ""),
        "subject": h.get("subject", ""),
        "snippet": msg.get("snippet", ""),
        "labels": msg.get("labelIds", []),
    }


def body_text(payload):
    """Extract best-effort plain text from a message payload."""
    def walk(part):
        mime = part.get("mimeType", "")
        data = part.get("body", {}).get("data")
        if data and (mime == "text/plain" or mime.startswith("text/plain")):
            return base64.urlsafe_b64decode(data + "==").decode(
                "utf-8", "replace")
        for sub in part.get("parts", []) or []:
            r = walk(sub)
            if r:
                return r
        if data and mime == "text/html":
            import re
            html = base64.urlsafe_b64decode(data + "==").decode(
                "utf-8", "replace")
            return re.sub(r"<[^>]+>", " ", html)
        return None
    return walk(payload) or ""


def cmd_whoami(args):
    print(json.dumps(api("GET", "profile"), indent=2))


def _query(args):
    q = args.query or ""
    if args.unread:
        q = (q + " is:unread").strip()
    return q or None


def cmd_mail_list(args):
    q = _query(args)
    params = {"q": q} if q else {}
    ids = api_list("messages", params, max_items=args.max)
    rows = []
    for m in ids:
        full = api("GET", f"messages/{m['id']}",
                   {"format": "metadata",
                    "metadataHeaders": ["From", "Subject", "Date"]})
        rows.append(summarize(full))
        time.sleep(args.sleep)
    if args.json:
        print(json.dumps(rows, indent=2))
        return
    for r in rows:
        print(f"{r['id']}  {r['date'][:31]:31}  {r['from'][:38]:38}  "
              f"{r['subject'][:70]}")


def cmd_mail_search(args):
    args.unread = False
    args.query = args.query
    cmd_mail_list(args)


def cmd_mail_read(args):
    fmt = "full" if args.full else "metadata"
    params = {"format": fmt}
    if not args.full:
        params["metadataHeaders"] = ["From", "To", "Subject", "Date", "Cc"]
    msg = api("GET", f"messages/{args.message_id}", params)
    if args.json:
        print(json.dumps(msg, indent=2))
        return
    h = headers_of(msg)
    print(f"From:    {h.get('from','')}")
    print(f"To:      {h.get('to','')}")
    print(f"Date:    {h.get('date','')}")
    print(f"Subject: {h.get('subject','')}")
    print(f"Labels:  {', '.join(msg.get('labelIds', []))}")
    print("-" * 60)
    if args.full:
        print(body_text(msg.get("payload", {}))[:8000])
    else:
        print(msg.get("snippet", ""))


def _batch_modify(ids, add=None, remove=None):
    for i in range(0, len(ids), 1000):
        chunk = ids[i:i + 1000]
        body = {"ids": chunk}
        if add:
            body["addLabelIds"] = add
        if remove:
            body["removeLabelIds"] = remove
        api("POST", "messages/batchModify", body=body)
        time.sleep(0.3)


def cmd_mail_mark_read(args):
    _batch_modify(args.ids, remove=["UNREAD"])
    if args.json:
        print(json.dumps({"markedRead": args.ids}))
    else:
        print(f"marked {len(args.ids)} message(s) read")


def cmd_mail_archive(args):
    _batch_modify(args.ids, remove=["INBOX"])
    if args.json:
        print(json.dumps({"archived": args.ids}))
    else:
        print(f"archived {len(args.ids)} message(s) (INBOX label removed)")


def cmd_mail_trash(args):
    for mid in args.ids:
        api("POST", f"messages/{mid}/trash")
        time.sleep(0.2)
    if args.json:
        print(json.dumps({"trashed": args.ids}))
    else:
        print(f"trashed {len(args.ids)} message(s)")


def cmd_mail_send(args):
    body = args.body
    if args.body_file:
        body = Path(args.body_file).read_text()
    if not body:
        raise SystemExit("mail-send needs --body or --body-file")
    to = ",".join(a.strip() for a in args.to.split(",") if a.strip())
    if not to:
        raise SystemExit("mail-send needs --to")
    raw = (f"To: {to}\r\n"
           + (f"Cc: {args.cc}\r\n" if args.cc else "")
           + (f"Bcc: {args.bcc}\r\n" if args.bcc else "")
           + f"Subject: {args.subject or ''}\r\n"
           + "Content-Type: text/plain; charset=utf-8\r\n\r\n"
           + body)
    msg = {"raw": base64.urlsafe_b64encode(raw.encode()).decode()}
    api("POST", "messages/send", body={"raw": msg["raw"]})
    print(f"sent to {to}")


def cmd_label_list(args):
    labels = api("GET", "labels").get("labels", [])
    if args.json:
        print(json.dumps(labels, indent=2))
        return
    for l in labels:
        print(f"{l['id']:22} {l.get('name','')}")


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("whoami").set_defaults(fn=cmd_whoami)

    ml = sub.add_parser("mail-list", help="list messages (metadata)")
    ml.add_argument("--unread", action="store_true")
    ml.add_argument("--query", "-q", default=None, help="Gmail search query")
    ml.add_argument("--max", type=int, default=100)
    ml.add_argument("--sleep", type=float, default=0.2,
                    help="seconds between metadata fetches (quota pacing)")
    ml.add_argument("--json", action="store_true")
    ml.set_defaults(fn=cmd_mail_list)

    ms = sub.add_parser("mail-search", help="alias for mail-list --query")
    ms.add_argument("query")
    ms.add_argument("--max", type=int, default=100)
    ms.add_argument("--sleep", type=float, default=0.2)
    ms.add_argument("--json", action="store_true")
    ms.set_defaults(fn=cmd_mail_search)

    mr = sub.add_parser("mail-read", help="read one message")
    mr.add_argument("message_id")
    mr.add_argument("--full", action="store_true", help="full body text")
    mr.add_argument("--json", action="store_true")
    mr.set_defaults(fn=cmd_mail_read)

    mk = sub.add_parser("mail-mark-read", help="remove UNREAD label")
    mk.add_argument("ids", nargs="+")
    mk.add_argument("--json", action="store_true")
    mk.set_defaults(fn=cmd_mail_mark_read)

    ma = sub.add_parser("mail-archive", help="remove INBOX label (reversible)")
    ma.add_argument("ids", nargs="+")
    ma.add_argument("--json", action="store_true")
    ma.set_defaults(fn=cmd_mail_archive)

    mt = sub.add_parser("mail-trash", help="move to Trash (30-day recovery)")
    mt.add_argument("ids", nargs="+")
    mt.add_argument("--json", action="store_true")
    mt.set_defaults(fn=cmd_mail_trash)

    snd = sub.add_parser("mail-send", help="send an email")
    snd.add_argument("--to", required=True)
    snd.add_argument("--subject", default="")
    snd.add_argument("--body", default=None)
    snd.add_argument("--body-file", default=None)
    snd.add_argument("--cc", default=None)
    snd.add_argument("--bcc", default=None)
    snd.set_defaults(fn=cmd_mail_send)

    ll = sub.add_parser("label-list", help="list labels")
    ll.add_argument("--json", action="store_true")
    ll.set_defaults(fn=cmd_label_list)

    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
