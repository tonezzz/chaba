#!/usr/bin/env python3
"""hotmail-scan — Graph API metadata sweep of Hotmail mailbox -> JSONL.

Standalone replica of hotmail-graph.py auth (that file is under active
development elsewhere — do NOT import it). Reads ~/.config/secrets/
hotmail-graph.env (renamed from hotmail-mail.env 2026-10-2x), refreshes
token, WRITES BACK rotated refresh token (same contract as
hotmail-graph.py so both tools stay valid — shared env file, sibling
tokens tolerated).

Usage:
  hotmail-scan.py stats                      # folder counts
  hotmail-scan.py sweep [--max N] [--out F]  # all messages metadata
  hotmail-scan.py domain example.com [--out F] [--max N]  # endswith sender filter
  hotmail-scan.py search "text" [--out F]    # $search KQL
"""
import argparse, json, os, sys, time, urllib.parse, urllib.request
from pathlib import Path

ENV_FILE = Path(os.path.expanduser("~/.config/secrets/hotmail-graph.env"))
GRAPH = "https://graph.microsoft.com/v1.0"
TOKEN_URL = "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"
SCOPES = ("https://graph.microsoft.com/Mail.Read offline_access")
UA = "chaba-hotmail-scan/1.0"


def load_env():
    env = {}
    for line in open(ENV_FILE):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    return env


def save_refresh_token(rt):
    lines = []
    for line in open(ENV_FILE):
        if line.startswith("HOTMAIL_REFRESH_TOKEN="):
            lines.append(f"HOTMAIL_REFRESH_TOKEN={rt}\n")
        else:
            lines.append(line)
    tmp = ENV_FILE.with_suffix(".tmp")
    tmp.write_text("".join(lines))
    os.chmod(tmp, 0o600)
    os.replace(tmp, ENV_FILE)


def token(env):
    body = urllib.parse.urlencode({
        "grant_type": "refresh_token",
        "client_id": env["HOTMAIL_CLIENT_ID"],
        "refresh_token": env["HOTMAIL_REFRESH_TOKEN"],
        "scope": env.get("HOTMAIL_SCOPES", SCOPES),
    }).encode()
    req = urllib.request.Request(
        TOKEN_URL.format(tenant=env.get("HOTMAIL_TENANT", "consumers")),
        data=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=30) as r:
        resp = json.loads(r.read())
    if resp.get("refresh_token"):
        save_refresh_token(resp["refresh_token"])
    return resp["access_token"]


TOK = None
def gget(path, params=None):
    global TOK
    if TOK is None:
        TOK = token(load_env())
    url = f"{GRAPH}/{path.lstrip('/')}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {TOK}", "User-Agent": UA})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 401 and attempt == 0:
                TOK = token(load_env())
                req = urllib.request.Request(url, headers={
                    "Authorization": f"Bearer {TOK}", "User-Agent": UA})
                continue
            if e.code == 429 and attempt < 3:
                time.sleep(2 ** attempt)
                continue
            detail = e.read().decode(errors="replace")[:300]
            raise SystemExit(f"Graph HTTP {e.code}: {detail}")


def iter_messages(params, maxn):
    """Yield message dicts following @odata.nextLink."""
    path = "me/messages"
    n = 0
    first = True
    while path and n < maxn:
        if first:
            data = gget(path, params)
            first = False
        else:
            # nextLink is absolute — strip to path+query
            data = gget(urllib.parse.urlparse(path).path.split("/v1.0/")[-1],
                        dict(urllib.parse.parse_qsl(urllib.parse.urlparse(path).query)))
        for m in data.get("value", []):
            yield m
            n += 1
            if n >= maxn:
                return
        path = data.get("@odata.nextLink")


def row(m):
    ea = (m.get("from") or {}).get("emailAddress", {})
    return {"id": m.get("id"),
            "from": ea.get("address", ""), "from_name": ea.get("name", ""),
            "subject": m.get("subject", ""),
            "date": m.get("receivedDateTime", ""),
            "isRead": m.get("isRead"),
            "hasAttach": m.get("hasAttachments")}


def cmd_stats(args):
    folders = gget("me/mailFolders", {"$top": "50"})
    for f in folders.get("value", []):
        print(f"{f.get('totalItemCount', '?'):>7}  {f.get('displayName')}")


def cmd_sweep(args):
    params = {"$top": "100",
              "$select": "id,subject,from,receivedDateTime,isRead,hasAttachments"}
    out = open(args.out, "w") if args.out else sys.stdout
    n = 0
    for m in iter_messages(params, args.max):
        out.write(json.dumps(row(m), ensure_ascii=False) + "\n")
        n += 1
        if n % 1000 == 0:
            print(f"  {n}...", file=sys.stderr)
    if args.out:
        out.close()
        print(f"wrote {n} rows -> {args.out}", file=sys.stderr)


def cmd_domain(args):
    params = {"$top": "100",
              "$filter": f"endswith(from/emailAddress/address,'@{args.domain}')",
              "$select": "id,subject,from,receivedDateTime,isRead,hasAttachments"}
    out = open(args.out, "w") if args.out else sys.stdout
    n = 0
    for m in iter_messages(params, args.max):
        out.write(json.dumps(row(m), ensure_ascii=False) + "\n")
        n += 1
    if args.out:
        out.close()
        print(f"wrote {n} rows -> {args.out}", file=sys.stderr)


def cmd_search(args):
    params = {"$top": "100", "$search": f'"{args.query}"',
              "$select": "id,subject,from,receivedDateTime,isRead,hasAttachments"}
    for m in iter_messages(params, args.max):
        print(json.dumps(row(m), ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("stats")
    p = sub.add_parser("sweep"); p.add_argument("--max", type=int, default=100000)
    p.add_argument("--out")
    p = sub.add_parser("domain"); p.add_argument("domain")
    p.add_argument("--max", type=int, default=50000); p.add_argument("--out")
    p = sub.add_parser("search"); p.add_argument("query")
    p.add_argument("--max", type=int, default=100); p.add_argument("--out")
    args = ap.parse_args()
    {"stats": cmd_stats, "sweep": cmd_sweep, "domain": cmd_domain,
     "search": cmd_search}[args.cmd](args)


if __name__ == "__main__":
    main()
