"""wp_door — board-api /wp client: the credential-free path to wp-boards.

Drop 25 (card nesttools-door-wp-cms-writes, chaba SEC-1901): every
agent-facing WordPress read/write goes through board-api's POST /wp
door so ada backends never hold wp-boards.env — the same rule /lesson
set for the lesson CPT, generalized to the member CMS surface.

This module is the client half of that migration. It is a NEW file —
no upstream base — and is meant to be wired in by REPLACING the
network guts of backend/wp_client.py (keeping its public signatures so
every consumer migrates at once) or by pointing tools.d writers at it
directly. See the Drop 25 section of integrations/ada-voice/README.md
for the rewire map and the env-strip steps.

Env:
    BOARD_API       board-api base URL (default the tailnet door —
                    https://idc03.taila0626a.ts.net:10000). Same var
                    lesson-add.py / inbox_door.py already honor.
    WP_DOOR_FROM    actor attribution sent as `from` (default "ada";
                    must be one of devin|ada|chaba|tony).

Contract notes (mirror docs/kb/board-api-write-door.md §/wp):
- post_type is the WP REST base allowlist: posts|pages|place|trip|
  expense|contact|reminder|asset (singular post/page accepted).
- status defaults private on create; updates keep the current status
  unless one is passed — never silently demote a published post.
- content is plain text -> <p>/<br> paragraphs server-side;
  content_html passes through verbatim.
- meta is a string map; the chaba-boards plugin's registered-meta table
  stays the semantic gate (unregistered keys 400 rest_invalid_meta).
- tags/person resolve name -> tag id server-side: ensure-create on
  writes, read-only lookup on list.
- op:"upsert" is slug-keyed and idempotent; op:"create" is not.
"""

from __future__ import annotations

import base64
import os
from pathlib import Path
from typing import Any

import httpx

_API = (os.environ.get("BOARD_API")
        or os.environ.get("RUNNER_API")
        or "https://idc03.taila0626a.ts.net:10000").rstrip("/")
_FROM = os.environ.get("WP_DOOR_FROM", "ada")

POST_TYPES = ("posts", "pages", "place", "trip",
              "expense", "contact", "reminder", "asset")


def configured() -> bool:
    """Parity with wp_client.configured(): the door needs no per-host
    secret file — BOARD_API always resolves. Kept so rewired callers
    keep their env-check shape during migration."""
    return bool(_API)


def env() -> dict:
    """Parity shim: wp_client.env() used to return the wp-boards.env
    dict. Post-migration there is nothing to return — callers that
    branched on env contents should branch on configured() instead."""
    return {}


async def _call(op: str, client: httpx.AsyncClient | None = None,
                **fields: Any) -> dict[str, Any]:
    """One POST /wp call -> the door's response dict (ok/message/...)
    or {ok: False, error} on transport/HTTP failure — tool-run
    convention, never raises for upstream errors."""
    body = {"op": op, "from": _FROM, **fields}
    own = client is None
    if own:
        client = httpx.AsyncClient(timeout=90, follow_redirects=True)
    try:
        r = await client.post(f"{_API}/wp", json=body)
        try:
            data = r.json()
        except Exception:
            data = {"ok": False,
                    "error": f"board-api /wp non-JSON {r.status_code}"}
        if not isinstance(data, dict):
            data = {"ok": False, "error": "board-api /wp bad shape"}
        if r.status_code != 200:
            data = dict(data)
            data.setdefault("ok", False)
            data.setdefault(
                "error", f"board-api /wp {op} -> {r.status_code}")
        return data
    except Exception as exc:
        return {"ok": False,
                "error": f"board-api /wp {op} unreachable: "
                         f"{type(exc).__name__}: {exc}"}
    finally:
        if own:
            await client.aclose()


async def get(post_type: str, *, id: int | None = None,
              slug: str = "", fields: str = "",
              client: httpx.AsyncClient | None = None) -> dict:
    """op=get — one post/page/CPT record by id or slug."""
    f: dict[str, Any] = {"post_type": post_type}
    if id:
        f["id"] = id
    if slug:
        f["slug"] = slug
    if fields:
        f["fields"] = fields
    return await _call("get", client, **f)


async def list_posts(post_type: str, *, slug: str = "", search: str = "",
                     status: str = "", person: str = "",
                     tags: list | str = "", parent: int | None = None,
                     per_page: int = 20, page: int | None = None,
                     orderby: str = "", order: str = "",
                     fields: str = "",
                     client: httpx.AsyncClient | None = None) -> dict:
    """op=list — collection query; status defaults 'any' door-side."""
    f: dict[str, Any] = {"post_type": post_type, "per_page": per_page}
    for k, v in (("slug", slug), ("search", search), ("status", status),
                 ("person", person), ("parent", parent),
                 ("orderby", orderby), ("order", order),
                 ("fields", fields), ("page", page)):
        if v not in (None, ""):
            f[k] = v
    if tags:
        f["tags"] = tags
    return await _call("list", client, **f)


async def tags(slug: str = "", name: str = "", search: str = "",
               per_page: int = 20,
               client: httpx.AsyncClient | None = None) -> dict:
    """op=tags — read-only tag lookup (never creates)."""
    f: dict[str, Any] = {"per_page": per_page}
    for k, v in (("slug", slug), ("name", name), ("search", search)):
        if v:
            f[k] = v
    return await _call("tags", client, **f)


async def create(post_type: str, *, title: str = "", slug: str = "",
                 content: str = "", content_html: str = "",
                 status: str = "", meta: dict | None = None,
                 parent: int | None = None,
                 featured_media: int | None = None,
                 tags: list | str = "", person: str = "",
                 client: httpx.AsyncClient | None = None) -> dict:
    """op=create — always a new post (not idempotent; retry-safe
    callers should use upsert)."""
    f: dict[str, Any] = {"post_type": post_type}
    for k, v in (("title", title), ("slug", slug), ("content", content),
                 ("content_html", content_html), ("status", status),
                 ("parent", parent), ("featured_media", featured_media),
                 ("person", person)):
        if v not in (None, ""):
            f[k] = v
    if meta:
        f["meta"] = meta
    if tags:
        f["tags"] = tags
    return await _call("create", client, **f)


async def upsert(post_type: str, *, slug: str,
                 client: httpx.AsyncClient | None = None,
                 **kw: Any) -> dict:
    """op=upsert — update-or-create keyed on slug (idempotent).
    Accepts the same fields as create()."""
    f: dict[str, Any] = {"post_type": post_type, "slug": slug}
    for k in ("title", "content", "content_html", "status", "meta",
              "parent", "featured_media", "tags", "person"):
        if k in kw and kw[k] not in (None, ""):
            f[k] = kw[k]
    return await _call("upsert", client, **f)


async def update(post_type: str, *, id: int,
                 client: httpx.AsyncClient | None = None,
                 **kw: Any) -> dict:
    """op=update — edit an existing record by id."""
    f: dict[str, Any] = {"post_type": post_type, "id": id}
    for k in ("title", "slug", "content", "content_html", "status",
              "meta", "parent", "featured_media", "tags", "person"):
        if k in kw and kw[k] not in (None, ""):
            f[k] = kw[k]
    return await _call("update", client, **f)


async def upload_media(filename: str, data: bytes, *,
                       mime: str = "", alt: str = "",
                       client: httpx.AsyncClient | None = None) -> dict:
    """op=upload_media — binary goes up as base64 inside the JSON door
    call (door caps at BOARD_API_WP_MEDIA_MAX_BYTES, default 15 MiB)."""
    f: dict[str, Any] = {
        "filename": filename,
        "content_b64": base64.b64encode(data).decode(),
    }
    if mime:
        f["mime"] = mime
    if alt:
        f["alt"] = alt
    return await _call("upload_media", client, **f)


async def upload_media_path(path, *, mime: str = "", alt: str = "",
                            client: httpx.AsyncClient | None = None
                            ) -> dict:
    """Convenience: read a local archive file -> upload_media.
    Replaces wp_client.upload_media(client, env, local_path)."""
    p = Path(path)
    return await upload_media(p.name, p.read_bytes(), mime=mime,
                              alt=alt, client=client)
