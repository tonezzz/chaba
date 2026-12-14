"""Verification for the wp_read + wp_update drops staged under
integrations/ada-voice/ (card line-wp-site-manager — P2 read-only
browse/preview, P3 confirm-gated update/publish).

Same harness shape as test_cpt_post_drop.py: each tools.d module is
loaded standalone with a stubbed backend.wp_door — the module under
test is the only real code in play. Since the SEC-2048 wp-door rewire
(383fa5be4e7) both tools call wp_door's high-level ops (get/list_posts/
update) which return {ok, post|posts, error} dicts; the REST wire
shape, tag resolution and credential handling live board-api side.

- wp_read: action/list/get guards, list param forwarding (status,
  per_page, search, person), get-by-id and get-by-slug paths, draft
  preview note.
- wp_update: guards (posts/pages only — CPT records stay with their
  writers; nothing-to-change), the get-before-update transition
  report (draft -> publish), 404 honesty, payload scoping (only the
  fields asked for), trash mapping.

No patches to apply — both files are NEW tools.d modules; the
manifest/tool_guide fragments are checked for shape + the confirmed
policy that the dispatch layer enforces.
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
import types as pytypes
from pathlib import Path
from types import SimpleNamespace

import yaml

REPO = Path(__file__).resolve().parents[2]
DROP = REPO / "integrations" / "ada-voice"
READ_TOOL = DROP / "backend" / "tools.d" / "wp_read.py"
UPDATE_TOOL = DROP / "backend" / "tools.d" / "wp_update.py"
READ_MANIFEST = DROP / "backend" / "tools.d" / "manifest.wp_read.yml"
UPDATE_MANIFEST = DROP / "backend" / "tools.d" / "manifest.wp_update.yml"
READ_GUIDE = DROP / "backend" / "tool_guide.wp_read.yml"
UPDATE_GUIDE = DROP / "backend" / "tool_guide.wp_update.yml"

POST = {
    "id": 21, "type": "post", "status": "draft",
    "slug": "hello-world-2",
    "date": "2026-10-14T10:00:00", "modified": "2026-10-15T09:00:00",
    "link": "https://x.test/wp/index.php/hello-world-2/",
    "title": {"rendered": "Hello <b>World</b>"},
    "content": {"rendered": "<p>Line one</p>\n<p>Line two</p>"},
}


def _stub_httpx(monkeypatch):
    mod = pytypes.ModuleType("httpx")

    class _FakeAsyncClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, *a, **kw):
            raise AssertionError("tools must not do raw HTTP — "
                                 "board-api /wp door only")

        async def aclose(self):
            pass

    mod.AsyncClient = _FakeAsyncClient
    monkeypatch.setitem(sys.modules, "httpx", mod)


def _load_tool(monkeypatch, path: Path, handler):
    """Import a tools.d module standalone: stub backend.wp_door.

    handler(op, *args, **kwargs) -> dict is the door-side fake; ops are
    the wp_door function names (get, list_posts, update, tags, ...).
    Returns (module, calls) where calls is [(op, args, kwargs)].
    """
    _stub_httpx(monkeypatch)

    calls = []

    def _record(name):
        async def fn(*args, **kwargs):
            calls.append((name, args, kwargs))
            return handler(name, *args, **kwargs)
        return fn

    wp = pytypes.ModuleType("backend.wp_door")
    wp.PEOPLE = ("tony", "kk", "nhong")
    wp.PUBLIC_BASE = "https://x.test/wp"
    wp.POST_TYPES = ("posts", "pages", "place", "trip", "render_job",
                     "expense", "contact", "reminder", "asset")
    wp.configured = lambda: True
    wp.https = lambda u: u
    wp.paragraphs = lambda t: "".join(
        f"<p>{ln}</p>\n" for ln in t.split("\n") if ln.strip())
    for op in ("get", "list_posts", "tags", "create", "upsert",
               "update", "upload_media", "upload_media_path",
               "find_page", "ensure_page"):
        setattr(wp, op, _record(op))

    backend = sys.modules.get("backend") or pytypes.ModuleType("backend")
    backend.__path__ = []
    backend.wp_door = wp
    monkeypatch.setitem(sys.modules, "backend", backend)
    monkeypatch.setitem(sys.modules, "backend.wp_door", wp)

    spec = importlib.util.spec_from_file_location(
        f"tools_d.{path.stem}_chaba_{id(wp)}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, calls


def _router_ok(op, *args, **kwargs):
    """Default door fake: get/list return POST; writes echo it."""
    if op == "list_posts":
        return {"ok": True, "posts": [POST]}
    if op == "get":
        return {"ok": True, "post": POST}
    if op in ("update", "create", "upsert"):
        return {"ok": True, "post": POST}
    return {"ok": True}


def _runner(instance="kk"):
    r = SimpleNamespace(instance=instance)
    r._memory_identity = lambda: None
    return r


def _run(mod, **args):
    return asyncio.run(mod.run(_runner(), **args))


# ------------------------------------------------------------- wp_read

def test_read_guards(monkeypatch):
    mod, _ = _load_tool(monkeypatch, READ_TOOL, _router_ok)
    res = _run(mod, action="bogus")
    assert res["ok"] is False and "action" in res["error"]
    res = _run(mod, action="list", post_type="bad type!")
    assert res["ok"] is False and "post_type" in res["error"]
    res = _run(mod, action="list", status="bogus")
    assert res["ok"] is False and "status" in res["error"]
    res = _run(mod, action="list", person="nobody")
    assert res["ok"] is False and "person" in res["error"]
    res = _run(mod, action="list", person="kk", post_type="expense")
    assert res["ok"] is False and "saved_by" in res["error"]
    res = _run(mod, action="get")
    assert res["ok"] is False and "id" in res["error"]


def test_read_list_shape(monkeypatch):
    mod, calls = _load_tool(monkeypatch, READ_TOOL, _router_ok)
    res = _run(mod, action="list", status="draft", search="hello",
               limit=5)
    assert res["ok"] and res["count"] == 1
    row = res["items"][0]
    assert row["id"] == 21 and row["title"] == "Hello World"
    assert row["status"] == "draft"
    op, _args, kw = calls[0]
    assert op == "list_posts"
    assert kw["status"] == "draft"
    assert kw["per_page"] == 5
    assert kw["search"] == "hello"


def test_read_list_person_forwarded(monkeypatch):
    """person= rides the door's read-only tag resolution — the tool
    passes the member slug through and never resolves or mints tags
    itself (that guarantee moved board-api side in the wp_door rewire)."""
    mod, calls = _load_tool(monkeypatch, READ_TOOL, _router_ok)
    res = _run(mod, action="list", person="kk")
    assert res["ok"]
    assert calls[0][0] == "list_posts"
    assert calls[0][2]["person"] == "kk"
    assert all(op != "tags" for op, _a, _k in calls)


def test_read_list_door_error_propagates(monkeypatch):
    def router(op, *a, **k):
        return {"ok": False,
                "error": "board-api /wp list -> 403 post_type not allowed"}

    mod, _ = _load_tool(monkeypatch, READ_TOOL, router)
    res = _run(mod, action="list", post_type="lesson")
    assert res["ok"] is False and "403" in res["error"]


def test_read_get_by_id_preview(monkeypatch):
    mod, calls = _load_tool(monkeypatch, READ_TOOL, _router_ok)
    res = _run(mod, action="get", id=21)
    assert res["ok"] and res["id"] == 21
    assert res["title"] == "Hello World"
    assert "Line one" in res["content"] and "<p>" not in res["content"]
    # draft -> the text IS the member preview + publish hint
    assert res["status"] == "draft"
    assert res["note"] and "wp_update" in res["note"]
    op, args, kw = calls[0]
    assert op == "get" and args[0] == "posts" and kw["id"] == 21


def test_read_get_by_slug(monkeypatch):
    mod, calls = _load_tool(monkeypatch, READ_TOOL, _router_ok)
    res = _run(mod, action="get", slug="hello-world-2")
    assert res["ok"] and res["id"] == 21
    _op, _args, kw = calls[0]
    assert kw["slug"] == "hello-world-2"


def test_read_get_slug_miss(monkeypatch):
    def router(op, *a, **k):
        return {"ok": False, "error": "404 no posts entry for slug"}

    mod, _ = _load_tool(monkeypatch, READ_TOOL, router)
    res = _run(mod, action="get", slug="nope")
    assert res["ok"] is False and "no posts entry" in res["error"]


def test_read_get_truncates_and_full(monkeypatch):
    long_post = dict(POST, status="publish",
                     content={"rendered": "<p>" + "x" * 2000 + "</p>"})

    def router(op, *a, **k):
        if op == "get":
            return {"ok": True, "post": long_post}
        return _router_ok(op, *a, **k)

    mod, _ = _load_tool(monkeypatch, READ_TOOL, router)
    res = _run(mod, action="get", id=21)
    assert res["ok"] and res["truncated"]
    assert len(res["content"]) <= 1300
    assert res["note"] is None  # published -> no draft note
    res = _run(mod, action="get", id=21, full=True)
    assert res["ok"] and not res["truncated"]
    assert len(res["content"]) >= 2000


# ----------------------------------------------------------- wp_update

def test_update_guards(monkeypatch):
    mod, _ = _load_tool(monkeypatch, UPDATE_TOOL, _router_ok)
    res = _run(mod)
    assert res["ok"] is False and "id required" in res["error"]
    res = _run(mod, id=21, post_type="expense", title="x")
    assert res["ok"] is False and "posts/pages" in res["error"]
    res = _run(mod, id=21, status="bogus")
    assert res["ok"] is False and "status" in res["error"]
    res = _run(mod, id=21)
    assert res["ok"] is False and "nothing to change" in res["error"]


def test_update_404_honest_miss(monkeypatch):
    def router(op, *a, **k):
        return {"ok": False, "error": "404 rest_post_invalid_id"}

    mod, _ = _load_tool(monkeypatch, UPDATE_TOOL, router)
    res = _run(mod, id=999, status="publish")
    assert res["ok"] is False and "no posts entry" in res["error"]


def test_update_publish_transition(monkeypatch):
    """Draft -> publish: get first (prev status for the report), then
    update {status: publish} only — no title/content smuggling."""
    calls = []

    def router(op, *a, **k):
        if op == "get":
            return {"ok": True, "post": dict(POST, status="draft")}
        calls.append(k)
        return {"ok": True,
                "post": dict(POST, status="publish")}

    mod, rec = _load_tool(monkeypatch, UPDATE_TOOL, router)
    res = _run(mod, id=21, status="publish", confirmed=True)
    assert res["ok"] and res["status"] == "publish"
    assert res["transition"] == "draft -> publish"
    assert calls == [{"id": 21, "status": "publish"}]
    assert "live" in res["note"]
    assert [c[0] for c in rec] == ["get", "update"]


def test_update_retitle_scope(monkeypatch):
    posted = []

    def router(op, *a, **k):
        if op == "get":
            return {"ok": True,
                    "post": dict(POST, status="publish")}
        posted.append(k)
        return {"ok": True,
                "post": dict(POST, status="publish",
                             title={"rendered": "New title"})}

    mod, rec = _load_tool(monkeypatch, UPDATE_TOOL, router)
    res = _run(mod, id=21, title="New title")
    assert res["ok"] and res["title"] == "New title"
    assert res["prev_title"] == "Hello World"
    assert res["transition"] is None  # no status move requested
    assert rec[1][0] == "update" and rec[1][1] == ("posts",)
    assert set(posted[0]) == {"id", "title"}
    assert posted[0]["title"] == "New title"  # only what was asked


def test_update_content_wrapped(monkeypatch):
    posted = []

    def router(op, *a, **k):
        if op == "get":
            return {"ok": True, "post": POST}
        posted.append(k)
        return {"ok": True, "post": POST}

    mod, _ = _load_tool(monkeypatch, UPDATE_TOOL, router)
    res = _run(mod, id=21, content="one\ntwo")
    assert res["ok"]
    assert posted[0]["content_html"] == "<p>one</p>\n<p>two</p>\n"


def test_update_trash_note(monkeypatch):
    def router(op, *a, **k):
        if op == "get":
            return {"ok": True,
                    "post": dict(POST, status="publish")}
        return {"ok": True,
                "post": dict(POST, status="trash")}

    mod, _ = _load_tool(monkeypatch, UPDATE_TOOL, router)
    res = _run(mod, id=21, status="trash")
    assert res["ok"] and res["transition"] == "publish -> trash"
    assert "restorable" in res["note"]


def test_update_pages_route(monkeypatch):
    seen = []

    def router(op, *a, **k):
        seen.append((op, a[0] if a else k.get("post_type")))
        return {"ok": True,
                "post": dict(POST, type="page", status="publish")}

    mod, _ = _load_tool(monkeypatch, UPDATE_TOOL, router)
    res = _run(mod, id=10, post_type="pages", status="private")
    assert res["ok"]
    assert ("get", "pages") in seen and ("update", "pages") in seen


# ------------------------------------------- manifest + guide fragments

def test_manifest_fragments():
    read = yaml.safe_load(READ_MANIFEST.read_text())
    upd = yaml.safe_load(UPDATE_MANIFEST.read_text())
    assert read["tools"]["wp_read"]["module"] == "wp_read"
    assert read["tools"]["wp_read"]["policy"] == "read"
    assert read["tools"]["wp_read"]["secondary_allowed"] is True
    # P3 confirm-before-publish rides the dispatch gate — the manifest
    # is what turns it on; a 'read' policy here would silently ship an
    # ungated writer.
    assert upd["tools"]["wp_update"]["module"] == "wp_update"
    assert upd["tools"]["wp_update"]["policy"] == "confirmed"


def test_declarations(monkeypatch):
    """tools_loader contract: DECLARATION name matches, non-empty
    description, parameters object. wp_update declares `confirmed` as
    a property (never required — the dispatch gate pops it before
    schema validation runs)."""
    for path, name in ((READ_TOOL, "wp_read"), (UPDATE_TOOL, "wp_update")):
        mod, _ = _load_tool(monkeypatch, path, _router_ok)
        decl = mod.DECLARATION
        assert decl["name"] == name
        assert isinstance(decl["description"], str) and decl["description"]
        params = decl["parameters"]
        assert params["type"] == "object" and params["properties"]
    upd_mod, _ = _load_tool(monkeypatch, UPDATE_TOOL, _router_ok)
    props = upd_mod.DECLARATION["parameters"]["properties"]
    assert "confirmed" in props
    assert "confirmed" not in upd_mod.DECLARATION["parameters"].get(
        "required", [])


def test_guide_fragments():
    read_guide = READ_GUIDE.read_text()
    upd_guide = UPDATE_GUIDE.read_text()
    assert "\nwp_read:" in "\n" + read_guide
    assert "\nwp_update:" in "\n" + upd_guide
    assert "confirmed=true" in upd_guide
    assert "wp_update" in read_guide  # preview -> publish handoff
