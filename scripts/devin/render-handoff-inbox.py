#!/usr/bin/env python3
"""Render ada-ha-bank-devin-handoff bank docs into docs/ssot/focus-inbox/
entries so repo-based triage (Devin sessions, overnight focus sweep) sees
the pending Ada-written implementation specs.

- One file per live bank doc: handoff-<key>.yml (draft status).
- Repo targeting comes from meta repo/applies_to (whitelist-restricted,
  defaults to chaba).
- Docs whose status is retracted/superseded lose their inbox file; GC
  only touches files carrying our renderer marker.
- Idempotent: unchanged renders are skipped.

Runs from devin-dispatch-watch.timer (best-effort tail of the watch
script) and manually. Bank docs are written by Ada via ada_remember —
keep them short and self-contained; the rendered text goes to an agent.

Usage: render-handoff-inbox.py [--dry-run] [--inbox DIR]
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

import yaml

_spec = importlib.util.spec_from_file_location(
    "ada_sync",
    Path(__file__).resolve().parents[1] / "ada" / "sync-ada-memory-to-mddb.py",
)
ada_sync = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ada_sync)

COLLECTION = "ada-ha-bank-devin-handoff"
REPOS = {"chaba", "ada-voice", "sunsynk-card"}
DEAD_STATES = {"retracted", "superseded", "archived", "done", "answered"}
MAX_TEXT = 3000
MARKER = "render-handoff-inbox"

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INBOX = REPO_ROOT / "docs/ssot/focus-inbox"
POSTED_STATE = Path(os.environ.get(
    "HANDOFF_INBOX_STATE",
    Path.home() / ".local" / "state" / "render-handoff-inbox-posted.json"))

sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))
try:
    from inbox_door import local_writable, post_inbox
except ImportError:  # standalone copy — legacy file behavior
    def local_writable(repo):  # noqa: ANN001
        return True

    def post_inbox(**kw):  # noqa: ANN003
        return False


def _first(meta: dict, name: str) -> str | None:
    v = (meta or {}).get(name)
    if isinstance(v, list):
        return str(v[0]) if v else None
    return str(v) if isinstance(v, str) else None


def _all(meta: dict, name: str) -> list[str]:
    v = (meta or {}).get(name)
    if isinstance(v, list):
        return [str(x) for x in v]
    return [v] if isinstance(v, str) else []


def _slug(key: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", key.lower()).strip("-")
    return (s or "doc")[:80]


def _title(key: str, meta: dict, body: str) -> str:
    subj = _first(meta, "subject")
    if subj:
        return subj[:120]
    m = re.search(r"^#\s+(.+)$", body, re.M)
    return (m.group(1).strip() if m else key)[:120]


def _repo(meta: dict) -> str:
    for cand in _all(meta, "repo") + _all(meta, "applies_to"):
        if cand in REPOS:
            return cand
    return "chaba"


def render_entry(key: str, doc: dict) -> dict:
    meta = doc.get("meta") or {}
    body = doc.get("contentMd") or ""
    repo = _repo(meta)
    text = body.strip()
    if len(text) > MAX_TEXT:
        text = f"{text[:MAX_TEXT].rstrip()}\n\n[truncated — full spec in bank doc {key}]"
    return {
        "title": _title(key, meta, body),
        "subtitle": f"Devin handoff spec: {key}",
        "icon": "robot",
        "focus": {
            "label": _title(key, meta, body),
            "text": text,
            "branch": repo,
            "priority": _first(meta, "priority") or "medium",
            "status": "draft",
            "tags": sorted({"devin", "handoff", *_all(meta, "tags")}),
            "safe_to_parallel": {
                "value": True,
                "reason": "Spec document; execution goes through devin_dispatch which creates an isolated worktree.",
            },
            "subtasks": [
                {
                    "label": f"Dispatch via devin_dispatch (repo {repo}, prompt references bank doc {key})",
                    "status": "not_started",
                }
            ],
        },
        "ownership": {"owner": "tony", "session": "", "locked": False, "lock_reason": ""},
        "source": {
            "bank_key": key,
            "renderer": MARKER,
            "date": date.today().isoformat(),
        },
    }


def _dump(entry: dict) -> str:
    return yaml.safe_dump(entry, sort_keys=False, allow_unicode=True, width=100)


def _content_sha(key: str, entry: dict) -> str:
    """Dedup hash over spec content only. The full-entry dump includes
    source.date (today's date) which changes daily and forced every doc
    to repost once per day; volatile fields are excluded here."""
    f = entry.get("focus") or {}
    stable = {
        "key": key,
        "text": f.get("text"),
        "label": f.get("label"),
        "branch": f.get("branch"),
        "priority": f.get("priority"),
        "tags": f.get("tags"),
        "subtasks": f.get("subtasks"),
    }
    return hashlib.sha256(
        json.dumps(stable, sort_keys=True, default=str).encode()
    ).hexdigest()[:16]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mddb", default=ada_sync.MDDB)
    ap.add_argument("--inbox", type=Path, default=DEFAULT_INBOX)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    mddb = ada_sync.Mddb(args.mddb, timeout=30)
    # Server-side exclusion of the ledger classes (kind=lesson|job|
    # job-answer — ~252k of the collection's docs, 2026-12-09).
    # Without it list_docs pages the WHOLE collection: each /v1/search
    # page is a full bolt scan + doc load, ~30-50s apiece, so one run
    # held mddb's 4 search slots for hours and starved ada_memory_search
    # past its 8s budget (card ada-memory-search-mddb-timeout). The
    # operator `filter.not` keeps docs whose kind is absent or any
    # non-ledger value; the client-side key-prefix/status checks below
    # stay as the second gate.
    docs = mddb.list_docs(
        COLLECTION,
        flt={"kind": {"not": ["lesson", "job", "job-answer"]}})

    live: dict[str, dict] = {}
    for doc in docs:
        key = doc.get("key") or ""
        meta = doc.get("meta") or {}
        # job/<id> and answer/<id> are dispatch-ledger records, not specs.
        # lesson/<tid>/<n> docs are the cross-repo lesson bank
        # (dispatch_repos.bank_outcome_lessons, meta.kind=lesson) — they
        # share this collection for lesson_primer but are not handoff
        # specs; rendering them flooded /inbox (2026-12-07).
        if key.startswith(("job/", "answer/", "lesson/")):
            continue
        if "lesson" in _all(meta, "kind"):
            continue
        status = (_first(meta, "status") or "active").lower()
        if key and status not in DEAD_STATES:
            live[key] = doc

    # Non-writer checkouts can't land inbox files — post each spec through
    # board-api /inbox instead, deduped by rendered-content hash in a local
    # state file (the remote inbox has no local open_item view). GC is
    # file-mode only: /inbox has no delete, so retracted specs simply stop
    # being re-posted and their drafts age out of triage.
    if not local_writable(REPO_ROOT):
        import fcntl
        POSTED_STATE.parent.mkdir(parents=True, exist_ok=True)
        # Single-runner guard: overlapping watch ticks must not double-post
        # — each instance loads `posted` once at start, so two live runs
        # would both see stale state and repost the whole collection.
        _lock = open(POSTED_STATE.with_name(POSTED_STATE.name + ".lock"), "w")
        try:
            fcntl.flock(_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print("handoff inbox (api): another run holds the lock — skip")
            return 0

        def _save_posted() -> None:
            tmp = POSTED_STATE.with_name(POSTED_STATE.name + ".tmp")
            tmp.write_text(json.dumps(posted, indent=1, sort_keys=True))
            os.replace(tmp, POSTED_STATE)

        try:
            posted = json.loads(POSTED_STATE.read_text())
        except Exception:
            posted = {}
        sent = skipped_api = failed = 0
        for key, doc in sorted(live.items()):
            entry = render_entry(key, doc)
            focus = entry["focus"]
            sha = _content_sha(key, entry)
            if posted.get(key) == sha:
                skipped_api += 1
                continue
            if args.dry_run:
                print(f"would post {key} via /inbox")
                sent += 1
                continue
            text = (f"Devin handoff spec from bank doc `{key}`"
                    f" (repo: {focus.get('branch', 'chaba')}).\n\n"
                    f"{focus.get('text', '')}")
            ok = post_inbox(
                text=text, label=focus.get("label") or entry["title"],
                priority=focus.get("priority") or "medium",
                tags=focus.get("tags") or [], owner="tony",
                session=MARKER,
                subtasks=focus.get("subtasks"),
                safe_to_parallel=focus.get("safe_to_parallel", {}).get("value"))
            if ok:
                posted[key] = sha
                sent += 1
                # Incremental save: a killed/slow pass must keep its
                # progress — the old end-of-run write meant every restart
                # reposted the entire collection (2026-12-07 flood).
                if sent % 25 == 0:
                    _save_posted()
            else:
                failed += 1
                print(f"[render-handoff-inbox] /inbox post failed for {key}",
                      file=sys.stderr)
        if not args.dry_run:
            _save_posted()
        print(f"handoff inbox (api): {sent} posted, {skipped_api} unchanged, "
              f"{failed} failed, {len(live)} live bank docs")
        return 0 if failed == 0 else 1

    args.inbox.mkdir(parents=True, exist_ok=True)
    written = skipped = removed = 0
    live_files = set()
    for key, doc in sorted(live.items()):
        path = args.inbox / f"handoff-{_slug(key)}.yml"
        live_files.add(path.name)
        out = _dump(render_entry(key, doc))
        if path.exists() and path.read_text() == out:
            skipped += 1
            continue
        if args.dry_run:
            print(f"would write {path.name}")
        else:
            path.write_text(out)
        written += 1

    # GC: remove generated files whose bank doc is gone or dead.
    for path in args.inbox.glob("handoff-*.yml"):
        if path.name in live_files:
            continue
        try:
            if MARKER not in path.read_text():
                continue  # not ours
        except OSError:
            continue
        if args.dry_run:
            print(f"would remove {path.name}")
        else:
            path.unlink()
        removed += 1

    print(f"handoff inbox: {written} written, {skipped} unchanged, "
          f"{removed} removed, {len(live)} live bank docs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
