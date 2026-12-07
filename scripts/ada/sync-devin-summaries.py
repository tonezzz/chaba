#!/usr/bin/env python3
"""Sync Devin session summaries into the ada-ha-bank-devin-tony MDDB
bank so Ada can recall "what did we work on" via ada_memory_search /
ada_session_recall(bank="devin").

Sources:
- ~/.local/share/devin/cli/summaries/history_*.md — CLI thread dumps,
  keyed devin/<hex-thread-id>.
- ~/.local/share/devin/summaries/*.md — devin-desktop per-session
  summaries, keyed devin-session/<friendly-name>. These carry the
  desktop session identity the hex keys lack.

- Skips empty files (continuation stubs).
- Idempotent: compares remote contentMd; unchanged files are skipped.
- Meta: kind=note, source=import, written_by=devin-cli/devin-desktop,
  session_id/session_name from the filename, date from file mtime — the
  standard provenance fields let the vault sync leave these docs alone
  (remote-only, kept).

Usage:
  sync-devin-summaries.py            # sync all summaries
  sync-devin-summaries.py --dry-run
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import re
import time
import sys
from datetime import datetime
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "ada_sync", Path(__file__).with_name("sync-ada-memory-to-mddb.py")
)
ada_sync = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ada_sync)

_art_spec = importlib.util.spec_from_file_location(
    "session_artifacts", Path(__file__).with_name("session_artifacts.py")
)
session_artifacts = importlib.util.module_from_spec(_art_spec)
_art_spec.loader.exec_module(session_artifacts)

CLI_SUMMARIES = Path.home() / ".local/share/devin/cli/summaries"
NAMED_SUMMARIES = Path.home() / ".local/share/devin/summaries"
SESSIONS_DB = Path.home() / ".local/share/devin/cli/sessions.db"
# T2 archive: grep-able transcript .md dumps written while the session
# still lives in sessions.db — the local copy the hybrid recall path
# (scripts/devin/session/session_recall.py) keyword-searches after
# sessions.db pruning removes the source rows (bench-recall v2:
# hybrid T1 semantic + T2 transcript keyword = 91.7% hit@3).
TRANSCRIPT_DIR = Path(os.environ.get(
    "DEVIN_TRANSCRIPT_DIR",
    Path.home() / ".local/share/devin/transcripts"))
COLLECTION = "ada-ha-bank-devin-tony"
# MDDB drops the connection on very large docs. Oversized files keep the
# distilled head (structured summary) plus the tail, where the outcome of
# the session usually lands.
MAX_CHARS = 50_000
HEAD_FRACTION = 0.6
# Middle omitted by clip() is archived as companion docs <key>.ovf-N
# (<=MAX_CHARS each, meta part_of=<key>) so nothing is lost — recall
# still hits the main doc; chunks surface on deep/keyword queries.
# Capped so a pathological multi-MB dump can't flood the bank.
MAX_OVERFLOW_DOCS = 40

# history_*.md dumps open with "=== MESSAGE 0 - System ===" holding the
# session preamble (<available_skills> or <system_info>) — near-identical
# boilerplate in every thread. Embedded whole it skews the doc vector so
# memory queries hit these dumps ahead of real content (the 2026-10-07
# 'Liam dub' audit: every ada_memory_search returned devin/* preamble
# fragments). Strip just that leading block; later System messages carry
# resume summaries and task context worth keeping.
_LEADING_PREAMBLE_RE = re.compile(
    r"\A=== MESSAGE 0 - System ===\n.*?(?==== MESSAGE |\Z)", re.S)


def _strip_preamble(text: str) -> str:
    return _LEADING_PREAMBLE_RE.sub("", text, count=1).lstrip()


def transcript_for(session_name: str) -> str:
    """user+assistant transcript for a live sessions.db row — same filter
    rule as the FTS trigger (bench-recall.extract_transcript). Returns ''
    for deleted/absent sessions."""
    import json
    import sqlite3
    if not SESSIONS_DB.exists():
        return ""
    try:
        db = sqlite3.connect(f"file:{SESSIONS_DB}?mode=ro", uri=True)
        parts = []
        for (cm,) in db.execute(
            "select chat_message from message_nodes where session_id=? "
            "order by node_id", (session_name,)):
            try:
                m = json.loads(cm)
            except Exception:
                continue
            role, meta = m.get("role"), m.get("metadata") or {}
            if role == "assistant" or (
                    role == "user" and meta.get("is_user_input") in (1, True)):
                c = m.get("content")
                if isinstance(c, str) and c.strip():
                    parts.append(f"### {role}\n{c[:8000]}")
        db.close()
        text = "\n\n".join(parts)
        if len(text) > 600_000:
            half = 300_000
            text = text[:half] + "\n\n[...middle truncated...]\n\n" + text[-half:]
        return text
    except Exception:
        return ""


def enriched(body: str, session_name: str) -> str:
    """v2 T1: summary + deterministic Artifacts section mined from the
    live transcript (card session-mddb-recall-benchmark — v1 recall was
    42% because paths/commands/hashes/ids never reached the doc). Only
    runs while the session still exists; post-delete syncs keep v1."""
    if "## Artifacts" in body:
        return body
    try:
        return body + session_artifacts.artifacts_section(
            transcript_for(session_name))
    except Exception:
        return body


_ARTIFACTS_RE = re.compile(r"\n+## Artifacts")


def _artifacts_tail(md: str) -> str:
    """The "## Artifacts" section (through the next h2 or EOF) of an
    existing doc — preserved verbatim so syncs that can't re-mine the
    transcript (session pruned from sessions.db, or a run without
    --enrich like ada-memory-pull used to do) never strip it. Enrichment
    is a ratchet: once written it stays until a live transcript refreshes
    it."""
    m = _ARTIFACTS_RE.search(md)
    if not m:
        return ""
    j = md.find("\n## ", m.end())
    return md[m.start():] if j < 0 else md[m.start():j]


def session_activity() -> dict[str, tuple[int, str]]:
    """sessions.db id -> (last_activity_at epoch-sec, title). One read-only
    query; {} when the db is absent or unreadable."""
    if not SESSIONS_DB.exists():
        return {}
    try:
        import sqlite3
        db = sqlite3.connect(f"file:{SESSIONS_DB}?mode=ro", uri=True)
        rows = db.execute(
            "select id, last_activity_at, title from sessions").fetchall()
        db.close()
        return {r[0]: (int(r[1] or 0), r[2] or "") for r in rows}
    except Exception:
        return {}


def _safe_name(name: str) -> str:
    return re.sub(r"[^\w.-]", "_", name)


def dump_transcripts(transcript_dir: Path, names,
                     activity: dict, dry: bool) -> tuple[int, int]:
    """T2 archive pass: write <transcript_dir>/<name>.md for every
    devin-session/* session still present in sessions.db, refreshing a
    dump only when last_activity_at moved past the file's mtime. Runs
    independent of doc writes — an unchanged summary can still sit on a
    grown transcript."""
    dumped = fresh = 0
    for name in names:
        act = activity.get(name)
        if not act:
            continue  # already pruned — nothing left to extract
        last_act, title = act
        path = transcript_dir / f"{_safe_name(name)}.md"
        try:
            if path.exists() and path.stat().st_mtime >= last_act:
                fresh += 1
                continue
        except OSError:
            pass
        text = transcript_for(name)
        if not text:
            continue
        body = (f"# Devin session {name}\n# title: {title}\n"
                f"# last_activity: {last_act}\n\n{text}\n")
        if dry:
            print(f"  (dry) transcript {path.name} ({len(body)} chars)")
            dumped += 1
            continue
        try:
            transcript_dir.mkdir(parents=True, exist_ok=True)
            path.write_text(body)
            dumped += 1
        except Exception as exc:
            print(f"  ! transcript {name} failed ({exc}) — continuing")
    return dumped, fresh


def clip(text: str) -> str:
    if len(text) <= MAX_CHARS:
        return text
    head = int(MAX_CHARS * HEAD_FRACTION)
    tail = MAX_CHARS - head - 128  # room for the truncation marker
    omitted = len(text) - head - tail
    marker = f"\n\n[... {omitted} chars truncated ...]\n\n"
    return text[:head] + marker + text[-tail:]


def overflow_pieces(full: str) -> list[str]:
    """The middle clip() omits, split into <=MAX_CHARS pieces.

    Mirrors clip()'s head/tail split exactly so head+pieces+tail
    reconstructs the source (minus the marker). Empty when the file
    fits in one doc."""
    if len(full) <= MAX_CHARS:
        return []
    head = int(MAX_CHARS * HEAD_FRACTION)
    tail = MAX_CHARS - head - 128
    middle = full[head:len(full) - tail]
    if not middle:
        return []
    pieces = [middle[i:i + MAX_CHARS]
              for i in range(0, len(middle), MAX_CHARS)]
    if len(pieces) > MAX_OVERFLOW_DOCS:
        dropped = len(middle) - MAX_OVERFLOW_DOCS * MAX_CHARS
        pieces = pieces[:MAX_OVERFLOW_DOCS]
        pieces[-1] += (f"\n\n[... overflow archive truncated: "
                       f"{dropped} more chars not archived ...]")
    return pieces


def iter_docs(src_dir: Path):
    """Yield (file, key, meta_overrides) for every source doc."""
    for f in sorted(src_dir.glob("history_*.md")):
        sid = f.stem.removeprefix("history_")
        yield f, f"devin/{sid}", {"session_id": [sid], "attribute": [sid],
                                  "subject": ["devin-session"],
                                  "written_by": ["devin-cli"]}
    for f in sorted(NAMED_SUMMARIES.glob("*.md")):
        name = f.stem
        yield f, f"devin-session/{name}", {"session_name": [name],
                                           "attribute": [name],
                                           "subject": ["devin-session-summary"],
                                           "written_by": ["devin-desktop"]}


# A continuation summary embeds its parent: "Full conversation history
# saved at .../summaries/history_<hex>.md". Chains of resumed threads all
# sync as separate active docs, so recall returns overlapping ancestors —
# the chain tip's summary already covers them.
_PARENT_RE = re.compile(r"cli/summaries/history_([0-9a-f]+)\.md")


def _parent_sid(path: Path) -> str | None:
    head = path.read_text(errors="replace")[:4000]
    m = _PARENT_RE.search(head)
    return m.group(1) if m else None


def _chain_supersedes(src_dir: Path) -> dict[str, str]:
    """Map ancestor session_id -> tip session_id across resume chains."""
    children: dict[str, str] = {}  # parent sid -> newest child sid seen
    sids = set()
    for f in src_dir.glob("history_*.md"):
        sid = f.stem.removeprefix("history_")
        sids.add(sid)
        parent = _parent_sid(f)
        if parent and parent != sid:
            # newest child wins if a thread branched (mtime decides)
            prev = children.get(parent)
            if prev is None or f.stat().st_mtime > (
                    src_dir.joinpath(f"history_{prev}.md")
                    .stat().st_mtime if
                    src_dir.joinpath(f"history_{prev}.md").exists() else 0):
                children[parent] = sid

    def tip(sid: str) -> str:
        seen = set()
        while sid in children and sid not in seen:
            seen.add(sid)
            sid = children[sid]
        return sid

    return {p: tip(p) for p in children if p in sids}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", type=Path, default=CLI_SUMMARIES)
    ap.add_argument("--mddb", default=ada_sync.MDDB)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--dedupe-only", action="store_true",
                    help="run only the resume-chain supersede pass — "
                         "no new file writes (avoids the embed storm "
                         "when a large backlog is pending)")
    ap.add_argument("--max-writes", type=int, default=0,
                    help="cap new/changed doc writes this run — drain a "
                         "large backlog in chunks instead of one embed "
                         "storm (every add costs an embed call)")
    ap.add_argument("--write-delay", type=float, default=0.0,
                    help="seconds to sleep between doc writes")
    ap.add_argument("--enrich", action="store_true",
                    help="append the deterministic Artifacts section to "
                         "devin-session/<name> docs while the session is "
                         "still in sessions.db (v2 T1 template)")
    ap.add_argument("--no-transcripts", action="store_true",
                    help="skip the T2 transcript .md dump "
                         f"({TRANSCRIPT_DIR})")
    ap.add_argument("--no-overflow", action="store_true",
                    help="do not archive the clip()ed middle as "
                         "<key>.ovf-N companion docs")
    ap.add_argument("--transcript-dir", type=Path, default=TRANSCRIPT_DIR,
                    help="T2 archive dir for grep-able transcript dumps")
    args = ap.parse_args()

    mddb = ada_sync.Mddb(args.mddb, timeout=120)  # large histories embed slowly
    remote = {d.get("key"): d for d in mddb.list_docs(COLLECTION)}
    chains = _chain_supersedes(args.dir)

    added = skipped = empty = unchanged = total = 0
    expected_ovf: dict[str, set] = {}
    processed_keys: set[str] = set()
    for f, key, extra_meta in iter_docs(args.dir):
        if args.dedupe_only:
            break
        total += 1
        text = f.read_text(errors="replace").strip()
        if not text:
            empty += 1
            continue
        full = _strip_preamble(text)
        body = clip(full)
        pieces = [] if args.no_overflow else overflow_pieces(full)
        ovf_keys = [f"{key}.ovf-{i + 1}" for i in range(len(pieces))]
        expected_ovf[key] = set(ovf_keys)
        processed_keys.add(key)
        if args.enrich and key.startswith("devin-session/"):
            body = enriched(body, key.split("/", 1)[1])
        mtime = datetime.fromtimestamp(f.stat().st_mtime).date().isoformat()
        old = remote.get(key)
        # Sticky Artifacts: a doc that already carries "## Artifacts" keeps
        # the section even when this run can't re-mine it — post-delete
        # syncs and non-enrich runs must never strip it.
        if old and "## Artifacts" not in body:
            tail = _artifacts_tail(old.get("contentMd") or "")
            if tail:
                body = body.rstrip() + tail
        meta = {
            "kind": ["note"],
            "status": ["active"],
            "scope": ["tony"],
            "bank": ["devin"],
            "source": ["import"],
            "date": [mtime],
            **extra_meta,
        }
        # Resume-chain ancestors never enter as active — the chain tip's
        # summary already covers them, so they land pre-superseded.
        sid = extra_meta.get("session_id", [None])[0]
        if sid and sid in chains:
            meta["status"] = ["superseded"]
            meta["superseded_by"] = [f"devin/{chains[sid]}"]

        def _cap_hit() -> bool:
            return bool(args.max_writes and added >= args.max_writes)

        def _add(dkey: str, dbody: str, dmeta: dict) -> bool:
            """One doc write honoring dry-run/write-cap/write-delay.
            Returns False when the write failed."""
            nonlocal added, skipped
            if args.dry_run:
                added += 1
                return True
            if _cap_hit():
                return True  # capped — caller checks _cap_hit to break
            try:
                mddb.add(COLLECTION, dkey, dbody, dmeta)
            except Exception as exc:
                print(f"  ! {dkey} failed ({exc}) — continuing")
                skipped += 1
                return False
            if args.write_delay:
                time.sleep(args.write_delay)
            added += 1
            return True

        if old and (old.get("contentMd") or "") == body:
            unchanged += 1
        else:
            print(f"  {'(dry) ' if args.dry_run else ''}{'~' if old else '+'} {key} "
                  f"({len(body)} chars, {mtime})")
            if not _cap_hit():
                _add(key, body, meta)

        # Overflow companions: the middle clip() omitted, one doc per
        # <=MAX_CHARS piece. Written even when the main doc is unchanged —
        # first deploy run has unchanged mains but no ovf docs yet.
        for ovf_key, piece in zip(ovf_keys, pieces):
            oold = remote.get(ovf_key)
            piece_body = (f"<!-- overflow of {key}: middle omitted by the "
                          f"{MAX_CHARS}-char clip; reconstruct with head + "
                          f"these chunks + tail -->\n\n{piece}")
            if oold and (oold.get("contentMd") or "") == piece_body:
                continue
            ovf_meta = dict(meta)
            ovf_meta["part_of"] = [key]
            ovf_meta["overflow_index"] = [ovf_key.rsplit("-", 1)[1]]
            print(f"  {'(dry) ' if args.dry_run else ''}"
                  f"{'~' if oold else '+'} {ovf_key} ({len(piece_body)} chars)")
            if _cap_hit():
                break
            _add(ovf_key, piece_body, ovf_meta)
            if _cap_hit():
                break
        if _cap_hit():
            print(f"  … write cap {args.max_writes} reached — "
                  "rerun to continue the backlog")
            break

    # Stale overflow docs: remote .ovf-* keys whose parent was processed
    # this run but which are no longer expected (file shrank, chunk
    # count dropped). Scoped to processed parents so foreign ovf docs
    # are never touched. Skipped under --no-overflow: those runs don't
    # manage the ovf namespace at all.
    if not args.no_overflow:
        stale = sorted(
            k for k in remote
            if ".ovf-" in k
            and k.split(".ovf-", 1)[0] in processed_keys
            and k not in expected_ovf.get(k.split(".ovf-", 1)[0], ()))
        for k in stale:
            print(f"  {'(dry) ' if args.dry_run else ''}- stale overflow {k}")
            if not args.dry_run:
                try:
                    mddb.delete(COLLECTION, k)
                except Exception as exc:
                    print(f"  ! {k} delete failed ({exc}) — continuing")

    # T2 archive pass: dump grep-able transcript .md for every
    # devin-session/* session while it still exists in sessions.db —
    # session_recall.py keyword-searches this dir after sessions.db is
    # pruned (hybrid T1/T2 recall, bench-recall v2).
    if not args.no_transcripts:
        names = [f.stem for f in NAMED_SUMMARIES.glob("*.md")]
        activity = session_activity()
        dumped, fresh = dump_transcripts(
            args.transcript_dir, names, activity, args.dry_run)
        print(f"  transcripts: {dumped} dumped, {fresh} fresh "
              f"-> {args.transcript_dir}")

    # Dedupe pass: ancestors of resume chains become superseded — their
    # content is subsumed by the chain tip's summary. Active search then
    # returns only tips instead of every continuation. (New ancestors are
    # already written superseded above; this pass repairs pre-existing
    # active ancestors.)
    sup = 0
    for parent_sid, tip_sid in chains.items():
        pkey = f"devin/{parent_sid}"
        old = remote.get(pkey)
        if not old:
            continue
        meta = dict(old.get("meta") or {})
        if meta.get("status") == ["superseded"]:
            continue
        meta["status"] = ["superseded"]
        meta["superseded_by"] = [f"devin/{tip_sid}"]
        print(f"  {'(dry) ' if args.dry_run else ''}supersede {pkey} "
              f"-> devin/{tip_sid}")
        if not args.dry_run:
            try:
                mddb.add(COLLECTION, pkey, old.get("contentMd") or "", meta)
            except Exception as exc:
                print(f"  ! {pkey} supersede failed ({exc}) — continuing")
                continue
        sup += 1

    # Overflow companions inherit their parent's superseded status —
    # otherwise recall surfaces stale ancestors through .ovf-* docs.
    for k, oold in list(remote.items()):
        if ".ovf-" not in k:
            continue
        parent = k.split(".ovf-", 1)[0]
        if not parent.startswith("devin/"):
            continue
        sid = parent[len("devin/"):]
        if sid not in chains:
            continue
        tip_sid = chains[sid]
        meta = dict(oold.get("meta") or {})
        if meta.get("status") == ["superseded"]:
            continue
        meta["status"] = ["superseded"]
        meta["superseded_by"] = [f"devin/{tip_sid}"]
        print(f"  {'(dry) ' if args.dry_run else ''}supersede {k} "
              f"-> devin/{tip_sid}")
        if not args.dry_run:
            try:
                mddb.add(COLLECTION, k, oold.get("contentMd") or "", meta)
            except Exception as exc:
                print(f"  ! {k} supersede failed ({exc}) — continuing")
                continue
        sup += 1

    print(f"\n{added} synced, {unchanged} unchanged, {empty} empty skipped, "
          f"{skipped} failed, {sup} superseded (of {total} files)")
    return 1 if skipped else 0


if __name__ == "__main__":
    sys.exit(main())
