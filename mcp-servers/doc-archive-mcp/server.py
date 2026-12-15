#!/usr/bin/env python3
"""doc-archive-mcp — FastMCP stdio proxy for the doc-archive door.

Exposes Google Drive browse/edit + Gmail read/search/send to agent
lanes through the single credential boundary at doc-archive on idc03
(tailnet :11025, X-API-Key). Agents never hold Google OAuth tokens —
the service owns rclone [gdrive] + ada-gmail-token.json.

Config (env):
  DOC_ARCHIVE_URL      default http://100.102.134.91:11025
  DOC_ARCHIVE_API_KEY  required — the shared door key (same posture as
                       board-api; provisioned via ~/.config/secrets/
                       doc-archive-door.env, expanded by mcp-allowlist)

Policy (enforced at the lane, not here): drive/gmail reads are `read`;
drive_update + gmail_send are `confirmed` + owner-tier. Dispatch shadow
profiles get the allowlist.doc-archive-readonly.json variant.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("doc-archive")

BASE = os.environ.get(
    "DOC_ARCHIVE_URL", "http://100.102.134.91:11025").rstrip("/")


def _key() -> str:
    key = os.environ.get("DOC_ARCHIVE_API_KEY", "")
    if not key:
        # Same secrets-file fallback mcp-allowlist uses: last wins per key.
        sec = os.path.expanduser("~/.config/secrets")
        for name in sorted(os.listdir(sec)) if os.path.isdir(sec) else []:
            if not name.endswith(".env"):
                continue
            try:
                for line in open(os.path.join(sec, name)):
                    line = line.strip()
                    if line.startswith("DOC_ARCHIVE_API_KEY="):
                        key = line.split("=", 1)[1].strip().strip('"').strip("'")
            except OSError:
                continue
    if not key:
        raise RuntimeError(
            "DOC_ARCHIVE_API_KEY not set and not found in "
            "~/.config/secrets/*.env — provision doc-archive-door.env")
    return key


def _req(method: str, path: str, params: dict | None = None,
         body: dict | None = None, timeout: float = 60) -> Any:
    url = f"{BASE}{path}"
    if params:
        url += "?" + urllib.parse.urlencode(
            {k: v for k, v in params.items() if v is not None})
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url, data=data, method=method,
        headers={"X-API-Key": _key(), "Content-Type": "application/json",
                 "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:500]
        return {"error": f"doc-archive HTTP {e.code}", "detail": detail}
    except Exception as e:
        return {"error": str(e), "base": BASE}


def _out(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str)


# ---------------- Drive ----------------

@mcp.tool()
def drive_search(query: str, mime: str = "", limit: int = 20) -> str:
    """Search Google Drive through the doc-archive door.

    Args:
        query: free-text name query (Drive `q` contains match).
        mime: optional mimeType substring filter (e.g. "image/", "text/").
        limit: max results (default 20).

    Returns JSON {files: [{id, name, mimeType, size, modifiedTime}]}.
    """
    return _out(_req("GET", "/v1/drive/search",
                     {"q": query, "mime": mime or None,
                      "limit": min(int(limit), 100)}))


@mcp.tool()
def drive_get(file_id: str) -> str:
    """Fetch one Drive file's metadata + content.

    Text-ish files return inline `text` (capped server-side); binaries
    return `media: true` + a `media_url` to fetch bytes.
    """
    return _out(_req("GET", f"/v1/drive/file/{file_id}"))


@mcp.tool()
def drive_media_token(file_id: str) -> str:
    """Mint a short-lived (15 min) unauthenticated media URL for a Drive
    file — for surfaces that can't send X-API-Key (e.g. cast displays).
    File-bound: the token only fetches this file.
    """
    return _out(_req("POST", "/v1/drive/media-token",
                     body={"file_id": file_id}))


@mcp.tool()
def drive_update(file_id: str, content: str,
                 mime: str = "text/plain") -> str:
    """Replace a Drive file's content in place (regular files only —
    google-native docs are refused server-side). WRITE op: confirmed +
    owner-tier at the lane.
    """
    return _out(_req("PUT", f"/v1/drive/file/{file_id}",
                     body={"content": content, "mime": mime}))


# ---------------- Gmail ----------------

@mcp.tool()
def gmail_profile() -> str:
    """Gmail account profile (emailAddress, messagesTotal) — whoami/health."""
    return _out(_req("GET", "/v1/gmail/profile"))


@mcp.tool()
def gmail_labels() -> str:
    """List Gmail labels (id, name, type)."""
    return _out(_req("GET", "/v1/gmail/labels"))


@mcp.tool()
def gmail_search(query: str = "", unread: bool = False,
                 label: str = "", limit: int = 20) -> str:
    """Search/list Gmail messages — metadata summaries
    [{id, threadId, date, from, to, subject, snippet, labels}].

    Args:
        query: Gmail search syntax (e.g. "from:bank subject:otp").
        unread: only unread (adds is:unread).
        label: restrict to a label name.
        limit: max results, capped server-side (each hit costs an extra
               metadata fetch — keep small).
    """
    return _out(_req("GET", "/v1/gmail/messages",
                     {"q": query or None, "unread": unread or None,
                      "label": label or None,
                      "limit": min(int(limit), 50)}))


@mcp.tool()
def gmail_read(message_id: str, full: bool = False) -> str:
    """Read one Gmail message by id (from gmail_search results).

    full=false → metadata summary; full=true → adds decoded body text
    (capped server-side).
    """
    return _out(_req("GET", f"/v1/gmail/messages/{message_id}",
                     {"full": "true" if full else None}))


@mcp.tool()
def gmail_send(to: str, subject: str, body: str,
               cc: str = "", bcc: str = "") -> str:
    """Send a plain-text email as the ada-gmail account. WRITE op:
    confirmed + owner-tier at the lane — preview to/subject/body with
    the user before calling.
    """
    return _out(_req("POST", "/v1/gmail/send",
                     body={"to": to, "subject": subject, "body": body,
                           "cc": cc or None, "bcc": bcc or None}))


if __name__ == "__main__":
    mcp.run(transport="stdio")
