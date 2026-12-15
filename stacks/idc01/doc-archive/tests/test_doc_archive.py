"""Unit tests for doc-archive — Drive REST and MDDB are mocked, nothing
leaves the process. Run: pytest tests/ (see README)."""
import base64
import hashlib
import io
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

os.environ.setdefault("DOC_ARCHIVE_API_KEY", "test-key")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import doc_archive
import drive_client
import gmail_client


# ----------------------------
# Fakes
# ----------------------------
class FakeDrive:
    """In-memory Drive: folders/files keyed by id, records uploads."""

    def __init__(self):
        self.folders = {}   # id -> {name, parent}
        self.files = {}     # id -> {name, parent, blob, mime}
        self.uploads = []   # (name, parent, len(blob))
        self.picker_sessions = {}
        self._seq = 0
        self.about_calls = 0

    def _nid(self, prefix):
        self._seq += 1
        return f"{prefix}-{self._seq}"

    def about(self):
        self.about_calls += 1
        return {"user": {"kind": "drive#user"}}

    def find(self, name, parent=None, mime=drive_client.FOLDER_MIME):
        for fid, f in self.folders.items():
            if f["name"] == name and f["parent"] == parent:
                return fid
        if mime is None:  # file lookup (e.g. manifest.json)
            for fid, f in self.files.items():
                if f["name"] == name and f["parent"] == parent:
                    return fid
        return None

    def mkdir(self, name, parent=None):
        fid = self._nid("folder")
        self.folders[fid] = {"name": name, "parent": parent}
        return fid

    def upload(self, name, blob, parent, mime="application/octet-stream"):
        fid = self._nid("file")
        self.files[fid] = {"name": name, "parent": parent, "blob": blob,
                           "mime": mime}
        self.uploads.append((name, parent, len(blob)))
        return fid

    def download(self, file_id):
        return self.files[file_id]["blob"]

    # -- browse/read/edit (drive_* endpoints) ----------------------------

    def search(self, query, mime=None, limit=20):
        out = []
        for fid, f in self.files.items():
            if query.lower() in f["name"].lower():
                if not mime or mime in f["mime"]:
                    out.append({"id": fid, "name": f["name"],
                                "mimeType": f["mime"],
                                "size": str(len(f["blob"])),
                                "modifiedTime": "2026-09-30T00:00:00Z"})
        return out[:limit]

    def get_meta(self, file_id, fields=None):
        f = self.files[file_id]
        return {"id": file_id, "name": f["name"], "mimeType": f["mime"],
                "size": str(len(f["blob"]))}

    def export(self, file_id, mime="text/plain"):
        return self.files[file_id]["blob"]

    def update_media(self, file_id, blob, mime="text/plain"):
        self.files[file_id]["blob"] = blob
        self.files[file_id]["mime"] = mime
        return {"id": file_id}

    def picker_session_create(self):
        sid = f"psession-{len(self.picker_sessions) + 1}"
        self.picker_sessions[sid] = {"set": False, "items": []}
        return {"id": sid, "pickerUri": "https://photos/pick"}

    def picker_session_get(self, session_id):
        s = self.picker_sessions[session_id]
        return {"id": session_id, "mediaItemsSet": s["set"]}

    def picker_media_items(self, session_id, limit=50):
        return self.picker_sessions[session_id]["items"]

    def add_file(self, name, blob, mime="text/plain"):
        fid = self._nid("file")
        self.files[fid] = {"name": name, "parent": None, "blob": blob,
                           "mime": mime}
        return fid


class FakeMddb:
    """In-memory MDDB 'documents' collection."""

    def __init__(self, docs=None):
        self.docs = list(docs or [])
        self.adds = []

    def list_docs(self, collection):
        return [d for d in self.docs]

    def find_key(self, collection, key):
        for d in self.docs:
            if d.get("key") == key:
                return d
        return None

    def add(self, collection, key, content_md, meta):
        self.adds.append({"collection": collection, "key": key,
                          "content_md": content_md, "meta": meta})
        self.docs.append({"key": key, "lang": "en", "meta": meta,
                          "contentMd": content_md})


class FakeGmail:
    """In-memory Gmail: profile/messages/labels/send."""

    def __init__(self):
        self.messages = {}   # id -> full message dict (format=full shape)
        self.labels = [{"id": "INBOX", "name": "INBOX", "type": "system"}]
        self.sent = []       # send() kwargs

    def profile(self):
        return {"emailAddress": "ada@example.test", "messagesTotal": 3}

    def list_labels(self):
        return self.labels

    def list_messages(self, q=None, unread=False, label=None,
                      max_results=20, pace_s=0.2):
        return [gmail_client.summarize(m)
                for m in list(self.messages.values())[:max_results]]

    def get_message(self, message_id, full=False, text_max=65536):
        m = self.messages[message_id]
        out = gmail_client.summarize(m)
        out["internalDate"] = m.get("internalDate", "1")
        if full:
            out["text"] = gmail_client.body_text(m.get("payload") or {})[
                :text_max]
        return out

    def send(self, to, subject="", body="", cc=None, bcc=None):
        if not to:
            raise ValueError("send needs a 'to' address")
        if not body:
            raise ValueError("send needs a 'body'")
        self.sent.append({"to": to, "subject": subject, "body": body,
                          "cc": cc, "bcc": bcc})
        return {"id": f"sent-{len(self.sent)}", "threadId": "t1"}


# ----------------------------
# Helpers / fixtures
# ----------------------------
def png_bytes(size=(64, 48), color=(200, 200, 200), quality=95):
    im = Image.new("RGB", size, color)
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def b64(blob):
    return base64.b64encode(blob).decode()


@pytest.fixture()
def env(monkeypatch):
    drive, mddb = FakeDrive(), FakeMddb()
    app = doc_archive.app
    app.dependency_overrides[doc_archive.get_drive] = lambda: drive
    app.dependency_overrides[doc_archive.get_mddb] = lambda: mddb
    with TestClient(app) as client:
        yield client, drive, mddb
    app.dependency_overrides.clear()


AUTH = {"X-API-Key": "test-key"}


# ----------------------------
# Tests
# ----------------------------
def test_happy_path(env):
    client, drive, mddb = env
    p1, p2 = png_bytes(color=(220, 30, 30)), png_bytes(color=(30, 30, 220))
    r = client.post("/v1/archive", headers=AUTH, json={
        "slug": "a-68-sale", "doc_type": "condo-sale",
        "files": [{"name": "p1.jpg", "data_b64": b64(p1)},
                  {"name": "p2.jpg", "data_b64": b64(p2)}]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["archive_id"] == "a-68-sale"
    assert body["dedup"] == "none"
    assert len(body["page_ids"]) == 2
    assert body["folder_id"] in drive.folders

    # 2 pages + manifest.json uploaded under ada-documents/<YYYY>/<slug>/
    assert any(f["name"] == "ada-documents" for f in drive.folders.values())
    assert drive.folders[body["folder_id"]]["name"] == "a-68-sale"
    uploaded = sorted(n for n, _, _ in drive.uploads)
    assert uploaded == ["manifest.json", "p1.jpg", "p2.jpg"]

    # MDDB doc: metadata only, hashes + drive ids present
    assert len(mddb.adds) == 1
    add = mddb.adds[0]
    assert add["collection"] == "documents" and add["key"] == "a-68-sale"
    meta = add["meta"]
    assert meta["page_sha256"] == [hashlib.sha256(p1).hexdigest(),
                                   hashlib.sha256(p2).hexdigest()]
    assert meta["folder_id"] == [body["folder_id"]]
    assert meta["status"] == ["active"]
    assert len(meta["page_dhash"]) == 2
    # metadata only — raw page bytes must not appear in the MDDB payload
    assert b64(p1) not in add["content_md"]

    # GET /v1/archive/{slug} returns manifest + mddb doc
    r = client.get("/v1/archive/a-68-sale", headers=AUTH)
    assert r.status_code == 200
    got = r.json()
    assert got["manifest"]["slug"] == "a-68-sale"
    assert len(got["manifest"]["pages"]) == 2
    assert got["mddb"]["key"] == "a-68-sale"

    # GET page streams the bytes back
    r = client.get("/v1/archive/a-68-sale/page/2", headers=AUTH)
    assert r.status_code == 200
    assert r.content == p2
    assert r.headers["x-page-sha256"] == hashlib.sha256(p2).hexdigest()


def test_exact_dup_short_circuits(env):
    client, drive, mddb = env
    p1 = png_bytes()
    sha = hashlib.sha256(p1).hexdigest()
    mddb.docs.append({"key": "a-68-sale", "lang": "en", "meta": {
        "page_sha256": [sha], "folder_id": ["folder-99"],
        "page_ids": ["file-9"], "doc_type": ["condo-sale"]}})

    r = client.post("/v1/archive", headers=AUTH, json={
        "slug": "a-68-sale-v2",
        "files": [{"name": "p1.jpg", "data_b64": b64(p1)}]})
    assert r.status_code == 200
    body = r.json()
    assert body["dedup"] == "exact"
    assert body["archive_id"] == "a-68-sale"      # existing archive returned
    assert body["folder_id"] == "folder-99"
    assert drive.uploads == []                    # nothing re-uploaded
    assert mddb.adds == []                        # no new metadata doc


def test_near_dup_still_archives_with_candidates(env):
    client, drive, mddb = env
    # Same image, different bytes -> same dhash, different sha256.
    original = png_bytes(color=(10, 180, 90), quality=95)
    recapture = png_bytes(color=(10, 180, 90), quality=40)
    assert hashlib.sha256(original).digest() != hashlib.sha256(recapture).digest()
    mddb.docs.append({"key": "old-scan", "lang": "en", "meta": {
        "page_sha256": [hashlib.sha256(original).hexdigest()],
        "page_dhash": [doc_archive.dhash(original)],
        "doc_type": ["id-card"], "folder_id": ["folder-1"]}})

    r = client.post("/v1/archive", headers=AUTH, json={
        "slug": "new-scan",
        "files": [{"name": "p1.jpg", "data_b64": b64(recapture)}]})
    assert r.status_code == 200
    body = r.json()
    assert body["dedup"] == "near"
    assert body["archive_id"] == "new-scan"
    assert len(body["dedup_candidates"]) == 1
    assert body["dedup_candidates"][0]["archive_id"] == "old-scan"
    assert body["dedup_candidates"][0]["distance"] <= 6
    assert len(drive.uploads) == 2  # page + manifest still uploaded


def test_auth_failure(env):
    client, drive, mddb = env
    payload = {"slug": "x", "files": [{"name": "p.jpg", "data_b64": b64(png_bytes())}]}
    assert client.post("/v1/archive", json=payload).status_code == 401
    assert client.post("/v1/archive", headers={"X-API-Key": "wrong"},
                       json=payload).status_code == 401
    assert client.get("/v1/archive/x").status_code == 401
    assert drive.uploads == [] and mddb.adds == []
    # /health stays open for monitors
    assert client.get("/health").status_code == 200


def test_bad_base64_rejected(env):
    client, drive, mddb = env
    r = client.post("/v1/archive", headers=AUTH, json={
        "slug": "x", "files": [{"name": "p.jpg", "data_b64": "!!!"}]})
    assert r.status_code == 400
    assert drive.uploads == []


def test_drive_req_retries_on_500(monkeypatch):
    calls = {"n": 0}

    class FakeResp:
        headers = {"Content-Type": "application/json"}

        def read(self):
            return b'{"ok": true}'

    def flaky_urlopen(req, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise urllib.error.HTTPError(req.full_url, 500, "boom", {}, None)
        return FakeResp()

    monkeypatch.setattr(urllib.request, "urlopen", flaky_urlopen)
    d = drive_client.Drive(lambda: "tok", sleep=lambda s: None)
    body, _ = d.req("GET", "https://example.test/x")
    assert json.loads(body)["ok"] is True
    assert calls["n"] == 2  # one 500, one success

    # Persistent 500 exhausts retries and raises.
    calls["n"] = 0

    def always_500(req, timeout=None):
        calls["n"] += 1
        raise urllib.error.HTTPError(req.full_url, 500, "boom", {}, None)

    monkeypatch.setattr(urllib.request, "urlopen", always_500)
    d = drive_client.Drive(lambda: "tok", retries=3, sleep=lambda s: None)
    with pytest.raises(urllib.error.HTTPError):
        d.req("GET", "https://example.test/x")
    assert calls["n"] == 3


def test_health(env):
    client, drive, _ = env
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"ok": True, "drive": "reachable"}
    assert drive.about_calls == 1


# ----------------------------
# /v1/drive/* — browse / read / edit / media
# ----------------------------
def test_drive_search_and_get_text(env):
    client, drive, _ = env
    drive.add_file("notes.txt", b"hello drive")
    drive.add_file("photo.jpg", png_bytes(), mime="image/jpeg")

    r = client.get("/v1/drive/search?q=notes", headers=AUTH)
    assert r.status_code == 200
    files = r.json()["files"]
    assert [f["name"] for f in files] == ["notes.txt"]

    r = client.get("/v1/drive/search?q=photo&mime=image/", headers=AUTH)
    assert r.status_code == 200
    fid = r.json()["files"][0]["id"]

    # binary file → media:true + minted media_url, not inline text
    r = client.get(f"/v1/drive/file/{fid}", headers=AUTH)
    assert r.status_code == 200
    body = r.json()
    assert body["media"] is True
    assert "media_url" in body

    # text file → inline text
    tid = drive.add_file("todo.md", b"- milk\n- eggs")
    r = client.get(f"/v1/drive/file/{tid}", headers=AUTH)
    assert r.status_code == 200
    assert r.json()["text"] == "- milk\n- eggs"


def test_drive_media_token_flow(env):
    client, drive, _ = env
    fid = drive.add_file("pic.jpg", png_bytes(), mime="image/jpeg")

    # unauthenticated direct fetch → 401 (token path only)
    assert client.get(f"/v1/drive/media/{fid}").status_code == 401

    r = client.post("/v1/drive/media-token", headers=AUTH,
                    json={"file_id": fid})
    assert r.status_code == 200
    url = r.json()["url"]

    # minted token fetches without the api key
    r = client.get(url)
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/jpeg"

    # wrong file id → token is file-bound
    other = drive.add_file("x.jpg", png_bytes(), mime="image/jpeg")
    assert client.get(
        f"/v1/drive/media/{other}?t={url.split('t=')[1]}"
    ).status_code == 401


def test_drive_update(env):
    client, drive, _ = env
    fid = drive.add_file("todo.md", b"old")
    r = client.put(f"/v1/drive/file/{fid}", headers=AUTH,
                   json={"content": "new body"})
    assert r.status_code == 200
    assert drive.files[fid]["blob"] == b"new body"

    # google-native mime → 400 with guidance
    gid = drive.add_file("doc", b"", mime="application/vnd.google-apps.document")
    r = client.put(f"/v1/drive/file/{gid}", headers=AUTH,
                   json={"content": "x"})
    assert r.status_code == 400


# ----------------------------
# /v1/photos/picker*
# ----------------------------
def test_photos_picker_flow(env):
    client, drive, _ = env
    app = doc_archive.app
    app.dependency_overrides[doc_archive.get_photos_drive] = lambda: drive

    r = client.post("/v1/photos/picker", headers=AUTH)
    assert r.status_code == 200
    sid = r.json()["session_id"]
    assert r.json()["picker_uri"] == "https://photos/pick"

    r = client.get(f"/v1/photos/picker/{sid}", headers=AUTH)
    assert r.status_code == 200
    assert r.json()["picked"] is False

    drive.picker_sessions[sid]["set"] = True
    drive.picker_sessions[sid]["items"] = [{
        "id": "m1", "type": "PHOTO", "baseUrl": "https://lh3/x",
        "mediaFile": {"filename": "beach.jpg"},
        "mediaFileMetadata": {"mimeType": "image/jpeg"},
        "createTime": "2026-01-01T00:00:00Z"}]

    r = client.get(f"/v1/photos/picker/{sid}", headers=AUTH)
    assert r.status_code == 200
    body = r.json()
    assert body["picked"] is True
    assert body["items"][0]["baseUrl"] == "https://lh3/x"
    assert body["items"][0]["filename"] == "beach.jpg"


# ----------------------------
# /v1/gmail/* — search / read / send door
# ----------------------------
def _gmail_msg(mid, subject="Hello", sender="a@b.c", text=None):
    payload = {"mimeType": "multipart/alternative", "headers": [
        {"name": "From", "value": sender},
        {"name": "To", "value": "ada@example.test"},
        {"name": "Subject", "value": subject},
        {"name": "Date", "value": "Mon, 15 Dec 2026 10:00:00 +0700"}]}
    if text is not None:
        payload["parts"] = [
            {"mimeType": "text/plain",
             "body": {"data": base64.urlsafe_b64encode(
                 text.encode()).decode()}},
            {"mimeType": "text/html",
             "body": {"data": base64.urlsafe_b64encode(
                 b"<p>html</p>").decode()}}]
    else:
        payload["mimeType"] = "text/plain"
        payload["body"] = {"data": base64.urlsafe_b64encode(
            b"plain body").decode()}
    return {"id": mid, "threadId": f"t-{mid}", "labelIds": ["INBOX"],
            "snippet": "snippet", "internalDate": "1", "payload": payload}


def test_gmail_endpoints(env, monkeypatch, tmp_path):
    client, drive, _ = env
    fake = FakeGmail()
    fake.messages["m1"] = _gmail_msg("m1", text="hello body")
    fake.messages["m2"] = _gmail_msg("m2", subject="Second")
    app = doc_archive.app
    app.dependency_overrides[doc_archive.get_gmail] = lambda: fake
    # token file must "exist" for get_gmail — bypass via override above.

    r = client.get("/v1/gmail/profile", headers=AUTH)
    assert r.status_code == 200
    assert r.json()["emailAddress"] == "ada@example.test"

    r = client.get("/v1/gmail/labels", headers=AUTH)
    assert r.status_code == 200
    assert r.json()["labels"][0]["id"] == "INBOX"

    r = client.get("/v1/gmail/messages", headers=AUTH)
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 2
    assert {m["id"] for m in body["messages"]} == {"m1", "m2"}
    assert body["messages"][0]["subject"] in ("Hello", "Second")

    # metadata only by default — no 'text' key
    r = client.get("/v1/gmail/messages/m1", headers=AUTH)
    assert r.status_code == 200
    assert "text" not in r.json()
    assert r.json()["subject"] == "Hello"

    # full=true decodes the text/plain part
    r = client.get("/v1/gmail/messages/m1?full=true", headers=AUTH)
    assert r.status_code == 200
    assert r.json()["text"] == "hello body"

    # missing message -> FakeGmail raises KeyError; real client maps 404.
    # send round-trip
    r = client.post("/v1/gmail/send", headers=AUTH,
                    json={"to": "x@y.z", "subject": "Hi", "body": "yo"})
    assert r.status_code == 200
    assert r.json()["sent"] is True
    assert fake.sent[0]["to"] == "x@y.z"

    # validation: missing to / body -> 400
    r = client.post("/v1/gmail/send", headers=AUTH,
                    json={"to": "", "body": "yo"})
    assert r.status_code == 400
    r = client.post("/v1/gmail/send", headers=AUTH,
                    json={"to": "x@y.z", "body": ""})
    assert r.status_code == 400

    # auth: gmail endpoints require the api key like everything else
    assert client.get("/v1/gmail/profile").status_code == 401

    app.dependency_overrides.pop(doc_archive.get_gmail, None)


def test_gmail_not_configured(env, monkeypatch, tmp_path):
    """503 when GMAIL_TOKEN_FILE points at a missing file."""
    client, _, _ = env
    missing = str(tmp_path / "no-token.json")
    monkeypatch.setattr(doc_archive, "GMAIL_TOKEN_FILE", missing)
    doc_archive._gmail = None
    r = client.get("/v1/gmail/profile", headers=AUTH)
    assert r.status_code == 503


def test_gmail_client_send_raw(monkeypatch, tmp_path):
    """send() builds RFC822 raw -> base64url messages/send body."""
    captured = {}

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["body"] = json.loads(req.data)
        return io.BytesIO(b'{"id": "m9", "threadId": "t9"}')

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    g = gmail_client.Gmail(token_file="/nonexistent")
    # stub token exchange
    g._token = "tok"
    out = g.send("a@b.c, d@e.f", subject="S", body="B", cc="c@d.e")
    assert out["id"] == "m9"
    raw = base64.urlsafe_b64decode(captured["body"]["raw"] + "==").decode()
    assert raw.startswith("To: a@b.c,d@e.f\r\nCc: c@d.e\r\nSubject: S\r\n")
    assert raw.endswith("\r\n\r\nB")


def test_gmail_client_body_text():
    """body_text prefers text/plain, falls back to stripped html."""
    plain = _gmail_msg("x", text="plain wins")
    assert gmail_client.body_text(plain["payload"]) == "plain wins"
    html_only = {"mimeType": "text/html", "body": {
        "data": base64.urlsafe_b64encode(b"<p>hi <b>there</b></p>").decode()}}
    assert "hi" in gmail_client.body_text(html_only)
    assert "<p>" not in gmail_client.body_text(html_only)
