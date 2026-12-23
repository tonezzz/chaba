"""MEM-1507: MDDB publisher readiness gate + bounded write retries.

ops-health-report.py used to POST straight to /v1/add after only a TCP/health
probe. After an OOM restart mddb opens /health ~84-104s before /v1 routes are
live, so the write got a 404 and the timer tick exited 1. These tests prove
it now (a) gates on GET /v1/stats, (b) retries only transient failures at
most 3 times, and (c) refuses the POST when routes never appear.

The media publisher is covered upstream by tests/ada/test_media_inbox_mddb_gate.py
(commit 9098c165719, shared mddb_http retry + /v1/health gate).

Runs under the system python; httpx is stubbed and the ops script's
import-time health probes are excluded by AST filtering. The ops script
is materialized from ada-voice's origin/main (tests/ada/_checkout) —
never the live checkout's working tree, which suite hosts park on stale
branches.

    python3 -m pytest tests/test_publisher_mddb_retry.py -q
"""
import ast
import http.client
import io
import os
import subprocess
import sys
import tempfile
import types
import urllib.error
from pathlib import Path

import pytest

from tests.ada._checkout import materialize_main, materialize_ref

# The ops script imports backend.mddb_client, which imports httpx. Only
# is_cms_collection() is used here; stub httpx when running under the system
# python (the commit hook) so this test needs no venv.
try:
    import httpx  # noqa: F401
except ImportError:
    sys.modules.setdefault("httpx", types.ModuleType("httpx"))

REPO = Path(__file__).resolve().parents[1]
ADA_PI = Path(os.environ.get("ADA_PI")
              or os.environ.get("ADA_VOICE_ROOT")
              or Path.home() / "CascadeProjects" / "ada-voice")

MEDIA_SCRIPT = REPO / "scripts/ada/media-inbox-update.py"

# The MEM-1507 gate this file tests landed in ada-voice@04aa253. Suite hosts
# park the checkout on stale branches carrying dirty hotfixes (tony-omen
# feat/ada-ocb-ssot-search held an uncommitted copy of the same fix,
# 2026-12-05) and their origin/main can lag too — so the script is
# materialized from a ref via tests/ada/_checkout, never read from the
# working tree.
_MEM1507_FIX = "04aa253"


def _git(*args, timeout=30):
    """git -C ADA_PI ... — None on any failure (offline, locked, prompt)."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        return subprocess.run(
            ["git", "-C", str(ADA_PI), *args],
            capture_output=True, timeout=timeout, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return None


def _ok(proc):
    return proc is not None and proc.returncode == 0


def _is_ancestor(anc, desc):
    return _ok(_git("merge-base", "--is-ancestor", anc, desc))


def _materialize_ops_script():
    """Path to ops-health-report.py materialized from ada-voice main.

    Prefers origin/main; when the remote-tracking ref predates the
    MEM-1507 fix, one bounded fetch refreshes it and the pinned fix commit
    is the last resort. Returns None when no usable ref is reachable —
    the ops pair is then skipped like a missing checkout.
    """
    if not (ADA_PI / ".git").exists():
        return None
    ref = None
    if _ok(_git("rev-parse", "--verify", "--quiet", "origin/main")):
        if not _is_ancestor(_MEM1507_FIX, "origin/main"):
            # Stale remote-tracking ref — one bounded fetch, then re-check.
            _git("fetch", "--quiet", "origin",
                 "+refs/heads/main:refs/remotes/origin/main", timeout=60)
        if _is_ancestor(_MEM1507_FIX, "origin/main"):
            ref = "origin/main"
    if ref is None and _ok(_git("cat-file", "-e",
                                f"{_MEM1507_FIX}^{{commit}}")):
        ref = _MEM1507_FIX
    if ref is None:
        return None
    dst = Path(tempfile.mkdtemp(prefix="ada-voice-ops-"))
    try:
        if ref == "origin/main":
            materialize_main(dst, ADA_PI)
        else:
            materialize_ref(dst, ADA_PI, ref)
    except Exception:
        return None
    script = dst / "scripts" / "ops-health-report.py"
    return script if script.exists() else None


OPS_SCRIPT = _materialize_ops_script()


class Clock:
    """Deterministic time source for the module under test."""

    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class Resp:
    status = 200

    def __init__(self, body=b'{"ok": true}'):
        self.body = body

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def err(code):
    return urllib.error.HTTPError(
        "http://x/v1/add", code, "err", {}, io.BytesIO(b"{}"))


def url_of(req):
    return getattr(req, "full_url", None) or str(req)


class Module:
    pass


def load(path, definitions_only=False):
    """Exec a script's definitions without its import-time side effects.

    ops-health-report.py probes the fleet and publishes at import time. Keep
    only imports, uppercase constants and function defs so its post() can be
    tested offline without network calls.
    """
    source = path.read_text()
    if definitions_only:
        keep = []
        for node in ast.parse(source).body:
            if isinstance(node, (ast.Import, ast.ImportFrom,
                                 ast.FunctionDef, ast.ClassDef)):
                keep.append(node)
            elif isinstance(node, ast.Assign) and all(
                    isinstance(t, ast.Name) and t.id.isupper()
                    for t in node.targets):
                keep.append(node)
        source = ast.unparse(ast.Module(body=keep, type_ignores=[]))
        # The original script inserts its repo root on sys.path with an
        # expression statement; re-add that before compiling the subset.
        source = ("import sys\n"
                  f"sys.path.insert(0, {str(path.resolve().parent.parent)!r})\n"
                  + source)
    mod = Module()
    vars(mod)["__file__"] = str(path)
    vars(mod)["__name__"] = path.stem
    # The exec'd source inserts the repo root on sys.path at position 0 and
    # never removes it — pair() runs at collection time, so without cleanup
    # the ada-voice root leaks into the whole pytest session. Once it is on
    # sys.path, `import backend...` in tests/ada drop tests resolves to the
    # REAL ada-voice package (regular package beats the stub's namespace
    # package) and decision_check's `from google import genai` ImportErrors
    # on hosts without google-genai installed (tony-omen nightly, 2026-12-02).
    root = str(path.resolve().parent.parent)
    before = sys.path.count(root)
    # The script's `from backend...` must bind THIS tree's backend package,
    # not a `backend*` module cached in sys.modules by an earlier test —
    # evict for the exec, then restore so the session sees no change.
    saved_backend = {
        name: sys.modules[name]
        for name in list(sys.modules)
        if name == "backend" or name.startswith("backend.")}
    for name in saved_backend:
        del sys.modules[name]
    if definitions_only:
        sys.path.insert(0, root)
    try:
        exec(compile(source, str(path), "exec"), vars(mod))
    finally:
        while sys.path.count(root) > before:
            sys.path.remove(root)
        for name in [n for n in sys.modules
                     if n == "backend" or n.startswith("backend.")]:
            del sys.modules[name]
        sys.modules.update(saved_backend)
    mod.ROUTE_WAIT_S = 12
    mod.WRITE_TIMEOUT = 2
    mod.time = Clock()
    return mod


def harness(mod, which):
    """Wire a scripted urlopen into the module and return (post, calls, seq)."""
    calls = []
    seq = []

    def fake(req, timeout=None):
        calls.append((url_of(req), timeout))
        item = seq.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    mod.urllib.request.urlopen = fake
    payload = ({"collection": "x", "key": "k", "contentMd": "x", "meta": {}}
               if which == "media" else {"collection": "x", "key": "k"})
    if which == "media":
        post = lambda: mod._post("add", payload)  # noqa: E731
    else:
        post = lambda: mod.post("/add", payload)  # noqa: E731
    return post, calls, seq


def pair():
    out = []
    if OPS_SCRIPT is not None and OPS_SCRIPT.exists():
        out.append(("ops", load(OPS_SCRIPT, definitions_only=True)))
    return out


# Load each script once at collection; re-importing the ops backend is slow.
PAIRS = pair()
IDS = [name for name, _mod in PAIRS]


@pytest.mark.parametrize("which,mod", PAIRS, ids=IDS)
def test_readiness_404_then_503_then_post(which, mod):
    post, calls, seq = harness(mod, which)
    seq.extend([err(404), err(503), Resp(), Resp()])
    assert post() == {"ok": True}
    assert len(calls) == 4
    assert "/stats" in calls[0][0]
    assert "/add" in calls[-1][0]
    assert calls[-1][1] == 2


# Load each script once at collection; re-importing the ops backend is slow.
PAIRS = pair()
IDS = [name for name, _mod in PAIRS]


@pytest.mark.parametrize("which,mod", PAIRS, ids=IDS)
def test_transient_disconnect_is_retried(which, mod):
    post, calls, seq = harness(mod, which)
    seq.extend([Resp(), http.client.RemoteDisconnected(), Resp()])
    assert post() == {"ok": True}
    assert len(calls) == 3
    assert all("/add" in c[0] for c in calls[1:])


# Load each script once at collection; re-importing the ops backend is slow.
PAIRS = pair()
IDS = [name for name, _mod in PAIRS]


@pytest.mark.parametrize("which,mod", PAIRS, ids=IDS)
def test_retryable_errors_are_bounded_at_three(which, mod):
    post, calls, seq = harness(mod, which)
    seq.extend([Resp(), err(404), err(404), err(404)])
    with pytest.raises(urllib.error.HTTPError):
        post()
    assert len(calls) == 4  # one readiness probe + three POST attempts


# Load each script once at collection; re-importing the ops backend is slow.
PAIRS = pair()
IDS = [name for name, _mod in PAIRS]


@pytest.mark.parametrize("which,mod", PAIRS, ids=IDS)
def test_routes_never_ready_refuses_post(which, mod):
    post, calls, seq = harness(mod, which)
    mod.time = Clock()
    seq.extend([err(404)] * 40)
    with pytest.raises(RuntimeError, match="not ready"):
        post()
    assert calls and all("/stats" in c[0] for c in calls)
    assert mod.time.now >= 12


# Load each script once at collection; re-importing the ops backend is slow.
PAIRS = pair()
IDS = [name for name, _mod in PAIRS]


@pytest.mark.parametrize("which,mod", PAIRS, ids=IDS)
def test_non_retryable_error_fails_immediately(which, mod):
    post, calls, seq = harness(mod, which)
    seq.extend([Resp(), err(400)])
    with pytest.raises(urllib.error.HTTPError) as exc:
        post()
    assert exc.value.code == 400
    assert len(calls) == 2
