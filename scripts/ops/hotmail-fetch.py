#!/usr/bin/env python3
"""hotmail-fetch — download attachments from a Graph message -> files.

Standalone (same auth contract as hotmail-scan.py; writes back rotated
refresh token). Usage:
  hotmail-fetch.py <message-id> [outdir]
Prints per-attachment name/type/size and saves files.
"""
import base64, json, os, sys, urllib.parse, urllib.request
from pathlib import Path

ENV_FILE = Path(os.path.expanduser("~/.config/secrets/hotmail-mail.env"))
GRAPH = "https://graph.microsoft.com/v1.0"
TOKEN_URL = "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"
SCOPES = "https://graph.microsoft.com/Mail.Read offline_access"
UA = "chaba-hotmail-fetch/1.0"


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
        "scope": env.get("HOTMAIL_SCOPES", SCOPES)}).encode()
    req = urllib.request.Request(
        TOKEN_URL.format(tenant=env.get("HOTMAIL_TENANT", "consumers")),
        data=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=30) as r:
        resp = json.loads(r.read())
    if resp.get("refresh_token"):
        save_refresh_token(resp["refresh_token"])
    return resp["access_token"]


def gget(path, tok):
    url = f"{GRAPH}/{path.lstrip('/')}"
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {tok}", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def main():
    mid = sys.argv[1]
    outdir = Path(sys.argv[2] if len(sys.argv) > 2 else "/tmp/hotmail-att")
    outdir.mkdir(parents=True, exist_ok=True)
    tok = token(load_env())
    atts = gget(f"me/messages/{urllib.parse.quote(mid)}/attachments", tok)
    for a in atts.get("value", []):
        name = a.get("name", "att")
        ctype = a.get("contentType", "?")
        otype = a.get("@odata.type", "?").split(".")[-1]
        size = a.get("size", 0)
        print(f"{name}  {ctype}  {otype}  {size}B")
        if otype == "fileAttachment" and a.get("contentBytes"):
            data = base64.b64decode(a["contentBytes"])
            safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in name)
            fp = outdir / safe
            fp.write_bytes(data)
            magic = data[:5]
            kind = "PDF" if magic == b"%PDF-" else \
                   "ZIP" if magic[:2] == b"PK" else \
                   "PNG" if magic[:4] == b"\x89PNG" else repr(magic[:8])
            print(f"   -> {fp} ({len(data)}B, magic={kind})")


if __name__ == "__main__":
    main()
