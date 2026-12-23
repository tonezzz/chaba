#!/usr/bin/env python3
"""memory_door.py — board-api POST /memory client (the mddb write door).

Card migrate-agent-lane-mddb-writes-to-board-2c3e91 (SEC-2236, follow-up
to nesttools-door-mddb-writes / SEC-1911): agent-lane mddb writes must
terminate at board-api /memory, which enforces the per-collection write
policy server-side (docs/ssot/infrastructure/ssot.mddb-write-door.yml +
the banks registry in ssot.apps.ada-memory-banks.yml). Callers never
pick an mddb URL — the door routes to the right instance.

Reads stay direct to mddb; this module is for mutations only.

Stdlib only. Every call raises on transport/HTTP failure — callers that
need the historical best-effort posture (job ledger, lesson harvest)
keep their own try/except around it.
"""
from __future__ import annotations

import json
import os
import urllib.request

DEFAULT_BOARD_API = "https://idc03.taila0626a.ts.net:10000"


def api_base() -> str:
    """Board-api base — BOARD_API (kanban-dispatch, job-run) or
    RUNNER_API (runner-agent); the tailnet route is the same default."""
    return (os.environ.get("BOARD_API") or os.environ.get("RUNNER_API")
            or DEFAULT_BOARD_API).rstrip("/")


def post_memory(body: dict, api: str | None = None,
                timeout: int = 30) -> dict:
    """POST {api}/memory; return the decoded JSON response."""
    url = (api or api_base()).rstrip("/") + "/memory"
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def put(*, key: str, content_md: str = "", meta: dict | None = None,
        collection: str | None = None, bank: str | None = None,
        lang: str = "en", tool: str = "", confirmed: bool = False,
        instance: str = "", frm: str = "chaba",
        api: str | None = None, timeout: int = 30) -> dict:
    """op=put through the door. `bank` targets a banks:-registry slug
    (writable/write_policy/allowed_tools enforced); `collection` targets
    a raw collection (reverse-resolved to a registry bank when one
    claims it, else the policy file's collections: rules — unlisted
    collections are refused)."""
    if not collection and not bank:
        raise ValueError("collection or bank required")
    body = {"op": "put", "key": key, "lang": lang or "en",
            "contentMd": content_md, "from": frm, "tool": tool}
    if collection:
        body["collection"] = collection
    if bank:
        body["bank"] = bank
    if instance:
        body["instance"] = instance
    if meta:
        body["meta"] = meta
    if confirmed:
        body["confirmed"] = True
    return post_memory(body, api=api, timeout=timeout)
