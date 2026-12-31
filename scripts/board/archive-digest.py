#!/usr/bin/env python3
"""archive-digest — weekly Education extraction for archived kanban cards
(KNB-1178 follow-up).

Scans docs/ssot/kanban/cards/archive/*.yml for cards archived in the last
DIGEST_DAYS (default 7 — `updated` is stamped at archive time), groups
them by ref prefix, and upserts a rolling lesson "kanban-shipped-digest"
through scripts/lesson-add.py (board-api /lesson door -> WP lesson CPT +
MDDB chaba-lessons mirror). Runs on idc03 where board-api is localhost.

Size-aware chunking (card fix-chaba-archive-digest-lesson-body-exc):
board-api caps lesson bodies at 200k chars, and a backlog flush can put
>1k cards in one 7d window (~235k rendered). The digest now packs
ref-prefix groups into <=DIGEST_CHUNK_LIMIT bodies — chunk 1 keeps the
canonical topic, continuations get '-p2', '-p3', ... — and deletes
stale higher-numbered topics from prior runs via /lesson op=delete so
parts never accumulate orphaned.

Usage: archive-digest.py [--days N] [--dry-run]
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import subprocess
import sys
import urllib.request
from collections import defaultdict
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "lib"))
sys.path.insert(0, str(REPO / "scripts" / "board"))
try:
    from card_json import load_cards
except ImportError:
    load_cards = None
try:
    import dispatch_repos as dr
    API = dr.board_api_base()
except Exception:
    API = "https://idc03.taila0626a.ts.net:10000"
CARD_ARCHIVE = Path(os.environ.get(
    "KANBAN_ARCHIVE_DIR", REPO / "docs/ssot/kanban/cards/archive"))
LESSON_ADD = REPO / "scripts" / "lesson-add.py"
TZ = dt.timezone(dt.timedelta(hours=7))
TOPIC = "kanban-shipped-digest"
# board-api DOC_BODY_MAX is 200k; leave headroom for the upsert wrapper
# and any server-side additions.
CHUNK_LIMIT = int(os.environ.get("DIGEST_CHUNK_LIMIT", "190000"))
PART_RE = re.compile(r"^kanban-shipped-digest-p(\d+)$")


def archived_since(days: float) -> list[dict]:
    cutoff = dt.datetime.now() - dt.timedelta(days=days)
    out = []
    if not CARD_ARCHIVE.is_dir():
        return out
    if load_cards is not None:
        pairs = load_cards(CARD_ARCHIVE)
    else:
        pairs = []
        for p in sorted(CARD_ARCHIVE.glob("*.yml")):
            try:
                c = yaml.safe_load(p.read_text()) or {}
            except Exception:
                continue
            if isinstance(c, dict):
                pairs.append((p, c))
    for p, c in pairs:
        upd = str(c.get("updated") or "")
        try:
            when = dt.datetime.strptime(upd, "%Y-%m-%d %H:%M")
        except ValueError:
            continue
        if when >= cutoff:
            out.append({"id": c.get("id") or p.stem,
                        "ref": str(c.get("ref") or ""),
                        "title": str(c.get("title") or ""),
                        "updated": upd,
                        "brief": str(c.get("brief") or "")[:160]})
    return out


def _item_html(c: dict) -> str:
    ref = f"{html.escape(c['ref'])} " if c["ref"] else ""
    brief = f" — {html.escape(c['brief'])}" if c["brief"] else ""
    return (f"<li>{ref}<b>{html.escape(c['title'])}</b> "
            f"<i>({html.escape(c['updated'])})</i>{brief}</li>")


def group_blocks(cards: list[dict]) -> list[tuple[str, list[str]]]:
    """[(prefix, [item_html, ...])] sorted by prefix, newest first."""
    groups = defaultdict(list)
    for c in cards:
        prefix = c["ref"].split("-")[0] if c["ref"] else "other"
        groups[prefix].append(c)
    out = []
    for prefix in sorted(groups):
        items = [_item_html(c) for c in sorted(
            groups[prefix], key=lambda x: x["updated"], reverse=True)]
        out.append((prefix, items))
    return out


def _group_html(prefix: str, count: int, items: list[str]) -> str:
    return (f"<h3>{html.escape(prefix)} ({count})</h3>\n<ul>\n"
            + "\n".join(items) + "\n</ul>")


def _seg_cost(prefix: str, n: int, items: list[str]) -> int:
    """Rendered length of one (prefix, items) segment — mirrors
    _group_html byte-for-byte."""
    return (len(f"<h3>{html.escape(prefix)} ({n})</h3>\n<ul>\n")
            + sum(len(i) + 1 for i in items) + len("\n</ul>"))


def pack_chunks(blocks: list[tuple[str, list[str]]],
                limit: int = CHUNK_LIMIT
                ) -> list[list[tuple[str, list[str]]]]:
    """Greedy-pack (prefix, items) groups into chunks whose rendered
    size stays under `limit`. A single group larger than the limit is
    split across chunks at item boundaries (its h3 header repeats per
    part). Sizes are computed exactly via _seg_cost; `safe` leaves
    headroom for the per-chunk part header/count line."""
    safe = limit - 1500
    intro = 400   # <h2> + part marker + <p> count line + join slack
    chunks: list[list[tuple[str, list[str]]]] = []
    cur: list[tuple[str, list[str]]] = []
    curlen = intro

    def flush() -> None:
        nonlocal cur, curlen
        if cur:
            chunks.append(cur)
        cur, curlen = [], intro

    for prefix, items in blocks:
        whole = _seg_cost(prefix, len(items), items)
        if whole <= safe - intro:
            if curlen + whole > safe:
                flush()
            cur.append((prefix, items))
            curlen += whole
            continue
        # oversized group — split its items across segment boundaries
        part: list[str] = []
        plen = 0
        base = _seg_cost(prefix, 0, [])
        for it in items:
            add = len(it) + 1
            if part and plen + base + add > safe:
                if curlen + base + plen > safe:
                    flush()
                cur.append((prefix, part))
                curlen += base + plen
                part, plen = [], 0
            part.append(it)
            plen += add
        if part:
            if curlen + base + plen > safe:
                flush()
            cur.append((prefix, part))
            curlen += base + plen
    flush()
    return chunks


def render_chunk(segments: list[tuple[str, list[str]]], days: float,
                 total: int, part: int, nparts: int) -> str:
    head = (f"<h2>Kanban shipped digest — last {days:g}d</h2>"
            + (f" <i>(part {part}/{nparts})</i>" if nparts > 1 else ""))
    parts = [head,
             f"<p>{total} verified done cards archived "
             f"(part {part} of {nparts}). "
             "Source: docs/ssot/kanban/cards/archive/</p>"]
    for prefix, items in segments:
        parts.append(_group_html(prefix, len(items), items))
    return "\n".join(parts)


def render_html(cards: list[dict], days: float) -> str:
    """Single-chunk render — kept for --dry-run and small weeks."""
    blocks = group_blocks(cards)
    return render_chunk(blocks, days, len(cards), 1, 1)


def chunk_topics(n: int) -> list[str]:
    return [TOPIC] + [f"{TOPIC}-p{i}" for i in range(2, n + 1)]


def stale_topics(existing: list[str], wanted: set[str]) -> list[str]:
    """Digest-part topics present on the board but not written this
    run — the orphans a shrinking week would otherwise leave behind."""
    out = []
    for t in existing:
        if t == TOPIC or PART_RE.match(t):
            if t not in wanted:
                out.append(t)
    return sorted(out)


def _lesson_api(body: dict) -> dict:
    req = urllib.request.Request(
        f"{API}/lesson", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=120))


def _upsert(body_html: str, topic: str) -> int:
    tmp = Path(f"/tmp/{topic}.html")
    tmp.write_text(body_html)
    r = subprocess.run(
        [sys.executable, str(LESSON_ADD), "--topic", topic,
         "--level", "working", "--source", "chat", "--no-th",
         "--content-file", str(tmp)],
        capture_output=True, text=True, timeout=180)
    sys.stdout.write(r.stdout)
    sys.stderr.write(r.stderr)
    return r.returncode


def _cleanup_stale(wanted: set[str]) -> None:
    """Delete digest-part topics from prior runs that this run didn't
    write. Best-effort: a cleanup failure must not fail the digest —
    the upserts already landed."""
    try:
        res = _lesson_api({"op": "list", "limit": 500, "from": "devin"})
    except Exception as e:
        print(f"digest: lesson list failed ({e}) — skipping stale "
              "topic cleanup", file=sys.stderr)
        return
    existing = [str(l.get("topic") or "")
                for l in res.get("lessons") or []]
    rows = {str(l.get("topic") or ""): l
            for l in res.get("lessons") or []}
    for t in stale_topics(existing, wanted):
        try:
            _lesson_api({"op": "delete", "topic": t,
                         "slug": str(rows[t].get("slug") or ""),
                         "from": "devin"})
            print(f"digest: deleted stale lesson '{t}'")
        except Exception as e:
            print(f"digest: stale-topic delete '{t}' failed: {e}",
                  file=sys.stderr)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--days", type=float, default=7.0)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    cards = archived_since(args.days)
    print(f"{len(cards)} cards archived in last {args.days}d")
    if not cards:
        # still sweep orphaned part-topics from a previous fat week
        if not args.dry_run:
            _cleanup_stale({TOPIC})
        return 0

    blocks = group_blocks(cards)
    chunks = pack_chunks(blocks)
    topics = chunk_topics(len(chunks))
    bodies = [render_chunk(seg, args.days, len(cards), i + 1,
                           len(chunks))
              for i, seg in enumerate(chunks)]
    for body in bodies:
        assert len(body) <= CHUNK_LIMIT, (
            f"chunk over limit: {len(body)} > {CHUNK_LIMIT}")

    if args.dry_run:
        print(f"{len(chunks)} chunk(s) -> {', '.join(topics)}")
        for t, b in zip(topics, bodies):
            print(f"--- {t} ({len(b)} chars) ---")
            print(b[:2000])
        return 0

    rc = 0
    for topic, body in zip(topics, bodies):
        if _upsert(body, topic):
            rc = 1
    if rc == 0:
        print(f"digest upserted -> lesson(s) "
              f"'{', '.join(topics)}' ({len(chunks)} chunk(s))")
        _cleanup_stale(set(topics))
    return rc


if __name__ == "__main__":
    sys.exit(main())
