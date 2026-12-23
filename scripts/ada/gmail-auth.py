#!/usr/bin/env python3
"""Re-consent flow for Ada's Gmail OAuth token (tonezzzz@gmail.com).

Same Desktop-app OAuth client as google-calendar-auth.py
(~/.config/secrets/google_credentials.json, project 517766007004) but with
Gmail scopes. Writes:

    ~/.config/secrets/ada-gmail-token.json          (chmod 600)

Consumed by scripts/gmail.py, scripts/ops/gmail-index.py,
gmail-statement-index.py, gmail-bank-fetch.py on tony-dell and idc03.

WARNING: if the OAuth consent screen is still in "Testing" status, refresh
tokens expire after 7 days (the 2026-12-13 outage was exactly this — token
minted 12-05/06 died 12-13). Publish the app in the GCP console to make the
token durable; until then this script must be re-run weekly.

Usage:
  gmail-auth.py                          # loopback consent on this host
  gmail-auth.py --manual                 # print URL, paste dead-localhost redirect back
  gmail-auth.py --code '<redirect-url-or-code>'   # exchange a pasted code non-interactively
  gmail-auth.py --host tony-dell --host idc03     # scp token file to hosts
  gmail-auth.py --check                  # verify the stored token refreshes + whoami
"""

from __future__ import annotations

import argparse
import json
import stat
import subprocess
import sys
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

CLIENT_FILE = Path.home() / ".config/secrets/google_credentials.json"
SECRETS_DIR = Path.home() / ".config/secrets"
TOKEN_FILE = SECRETS_DIR / "ada-gmail-token.json"
TOKEN_URI = "https://oauth2.googleapis.com/token"
AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.send",
]
GMAIL_API = "https://gmail.googleapis.com/gmail/v1/users/me"
MANUAL_REDIRECT_URI = "http://localhost"


def _post_form(url: str, form: dict) -> dict:
    req = urllib.request.Request(
        url,
        data=urllib.parse.urlencode(form).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise SystemExit(f"token endpoint {e.code}: {e.read().decode()[:400]}")


def _get_json(url: str, token: str) -> dict:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def _load_client(path: Path) -> dict:
    data = json.loads(path.read_text())
    client = data.get("installed") or data.get("web")
    if not isinstance(client, dict) or "client_id" not in client:
        raise SystemExit(f"{path}: expected an OAuth client JSON ('installed' or 'web' key)")
    return client


def _auth_url(client: dict, redirect_uri: str) -> str:
    return AUTH_URI + "?" + urllib.parse.urlencode({
        "client_id": client["client_id"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",
    })


def _consent(client: dict) -> dict:
    """Loopback consent flow; returns the token response."""
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    redirect_uri = f"http://127.0.0.1:{port}/"
    url = _auth_url(client, redirect_uri)
    print("Open this URL in the browser signed into tonezzzz@gmail.com:\n")
    print(f"  {url}\n")
    webbrowser.open(url)
    print(f"Waiting for the redirect on {redirect_uri} ...")
    server.handle_request()
    code = getattr(server, "auth_code", None)
    if not code:
        raise SystemExit("no authorization code received — consent was denied or timed out")
    return _exchange(client, code, redirect_uri)


def _consent_manual(client: dict) -> dict:
    """Print the auth URL with a dead-localhost redirect; member pastes the
    address-bar URL (or just code=) back. Works from any device."""
    url = _auth_url(client, MANUAL_REDIRECT_URI)
    print("Open this URL in a browser signed into tonezzzz@gmail.com, approve the scopes:\n")
    print(f"  {url}\n")
    print("The browser will land on a 'can't reach localhost' page — expected.")
    print("Copy the full URL from the address bar (or just the code= value).\n")
    pasted = input("Paste the redirect URL or code here: ").strip()
    if not pasted:
        raise SystemExit("nothing pasted — re-run and paste the redirect URL")
    return _exchange(client, _code_from_pasted(pasted), MANUAL_REDIRECT_URI)


def _exchange(client: dict, code: str, redirect_uri: str) -> dict:
    return _post_form(TOKEN_URI, {
        "grant_type": "authorization_code",
        "code": code,
        "client_id": client["client_id"],
        "client_secret": client["client_secret"],
        "redirect_uri": redirect_uri,
    })


def _code_from_pasted(pasted: str) -> str:
    if "://" not in pasted and "=" not in pasted:
        return urllib.parse.unquote(pasted.strip())
    parsed = urllib.parse.urlparse(pasted.strip())
    params = urllib.parse.parse_qs(parsed.query or parsed.fragment)
    if "error" in params:
        raise SystemExit(f"consent denied: {params['error'][0]}")
    code = (params.get("code") or [None])[0]
    if not code:
        raise SystemExit("no code= in the pasted URL — copy the full address-bar URL")
    return urllib.parse.unquote(code)


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        code = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("code", [None])[0]
        self.server.auth_code = code
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Gmail auth received - you can close this tab.")

    def log_message(self, *args):
        pass


def _write_token(client: dict, tokens: dict, out: Path) -> None:
    if "refresh_token" not in tokens:
        raise SystemExit(
            "no refresh_token in the response — the account likely already "
            "consented without access_type=offline; revoke ada at "
            "myaccount.google.com/permissions and re-run."
        )
    payload = {
        "client_id": client["client_id"],
        "client_secret": client["client_secret"],
        "refresh_token": tokens["refresh_token"],
        "token_uri": TOKEN_URI,
        "scopes": SCOPES,
        # mint timestamp — gmail-token-watch anchors the 7-day
        # Testing-mode fuse to this (file mtime is the fallback and is
        # unreliable: secrets-converge rewrites can reset it)
        "consented_at": datetime.now(timezone.utc).isoformat(
            timespec="seconds"),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n")
    out.chmod(stat.S_IRUSR | stat.S_IWUSR)
    print(f"wrote {out} (chmod 600)")


def _check(token_file: Path) -> int:
    data = json.loads(token_file.read_text())
    tokens = _post_form(data.get("token_uri") or TOKEN_URI, {
        "grant_type": "refresh_token",
        "client_id": data["client_id"],
        "client_secret": data["client_secret"],
        "refresh_token": data["refresh_token"],
    })
    if "access_token" not in tokens:
        print(f"FAIL: refresh rejected: {tokens}")
        return 1
    profile = _get_json(f"{GMAIL_API}/profile", tokens["access_token"])
    print(f"OK: token refreshes; mailbox={profile.get('emailAddress')} messages={profile.get('messagesTotal')}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--client", type=Path, default=CLIENT_FILE, help="OAuth client JSON")
    ap.add_argument("--output", type=Path, default=TOKEN_FILE, help="token file to write")
    ap.add_argument("--manual", action="store_true",
                    help="print the auth URL, paste the dead-localhost redirect back")
    ap.add_argument("--code", metavar="REDIRECT_URL_OR_CODE",
                    help="exchange a pasted redirect URL/code non-interactively")
    ap.add_argument("--host", action="append", default=[],
                    help="scp the token file to this SSH host (repeatable)")
    ap.add_argument("--check", action="store_true", help="verify the stored token refreshes + whoami")
    args = ap.parse_args()

    if args.check:
        return _check(args.output)

    client = _load_client(args.client)
    if args.code:
        tokens = _exchange(client, _code_from_pasted(args.code), MANUAL_REDIRECT_URI)
    else:
        tokens = _consent_manual(client) if args.manual else _consent(client)
    _write_token(client, tokens, args.output)

    for host in args.host:
        remote = f"~/.config/secrets/{args.output.name}"
        subprocess.run(["ssh", host, "mkdir -p ~/.config/secrets"], check=True)
        subprocess.run(["scp", "-q", str(args.output), f"{host}:{remote}"], check=True)
        subprocess.run(["ssh", host, f"chmod 600 {remote}"], check=True)
        print(f"copied -> {host}:{remote}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
