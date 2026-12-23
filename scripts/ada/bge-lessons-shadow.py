#!/usr/bin/env python3
"""Mirror Education lessons into an isolated BGE-M3 shadow collection.

This is deliberately separate from the production Ada banks. It reads
lessons through board-api, writes only to mddb-embed, and is intended to
feed the read-only bge-hybrid-recall shadow path.

2026-12-20 (card chaba-bge-education-shadow-times-out): the sync used to
op=get every lesson — each get rescans the whole Education: wiki
namespace (~8s x ~370 lessons = ~48min > TimeoutStartSec=1800). op=list
with content:1 returns every lesson's body+meta in ONE call (~9s), and a
shadow_rev stamp (the wiki revision timestamp) lets unchanged lessons
skip the /v1/add embed entirely on later runs.
"""
import argparse
import html
import json
import os
import re
import time
import urllib.error
import urllib.request
from html.parser import HTMLParser


BOARD_API = os.environ.get(
    "BOARD_API", "https://idc03.taila0626a.ts.net:10000").rstrip("/")
MDDB = os.environ.get(
    "BGE_HYBRID_MDDB_URL", "http://100.123.163.11:11028/v1").rstrip("/")
COLLECTION = "bge-lessons-shadow"
SEARCH_PAGE = 1000          # /v1/search server page cap (embed-lane.py)


class TextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        if data.strip():
            self.parts.append(data.strip())


def post(url, payload, timeout=60, attempts=3):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    err = None
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")[:300]
            err = RuntimeError(f"{exc.code} from {url}: {detail}")
        except Exception as exc:
            err = exc
        if attempt + 1 < attempts:
            time.sleep(2 * (attempt + 1))
    raise err


def text_from_html(value):
    parser = TextParser()
    parser.feed(html.unescape(value or ""))
    return re.sub(r"\s+", " ", " ".join(parser.parts)).strip()


def lessons():
    """All lessons with body+meta in one board-api call. content:1 makes
    op:list return the wikitext body the namespace scan already fetched —
    per-slug op=get would rescan it every call (~8s each, the timeout
    root cause)."""
    listing = post(f"{BOARD_API}/lesson",
                   {"op": "list", "from": "devin", "content": 1})
    return listing.get("lessons") or []


def lesson(slug):
    """Fallback for sources whose op:list ignores content:1 (the wp
    branch returns list rows without a body) — one op=get per lesson,
    the pre-2026-12-20 slow path, only taken when the bulk read can't
    supply content."""
    return post(f"{BOARD_API}/lesson",
                {"op": "get", "slug": slug, "from": "devin"})


def _meta_first(meta, key):
    value = (meta or {}).get(key)
    if isinstance(value, list):
        return value[0] if value else ""
    return value or ""


def shadow_revs():
    """key -> shadow_rev already stored in the shadow collection, so
    unchanged lessons skip the embed-write. /v1/search pages at 1000 and
    always returns contentMd (no key-only mode — embed-lane.py); the
    collection is ~350 small docs so this is a few MB, once per run."""
    revs = {}
    seen = set()
    offset = 0
    while True:
        page = post(f"{MDDB}/search",
                    {"collection": COLLECTION, "limit": SEARCH_PAGE,
                     "offset": offset},
                    timeout=120)
        rows = page if isinstance(page, list) else (
            page.get("results") or page.get("documents") or [])
        fresh = 0
        for row in rows:
            key = row.get("key") or ""
            if key in seen:
                continue
            seen.add(key)
            fresh += 1
            if key.startswith("lesson/"):
                revs[key] = _meta_first(row.get("meta"), "shadow_rev")
        if len(rows) < SEARCH_PAGE or not fresh:
            # short page = end; a full page with zero new keys means
            # the server ignored offset — same guard as embed-lane.
            return revs
        offset += len(rows)


def sync(limit=0):
    rows = lessons()
    if limit:
        rows = rows[:limit]
    have = shadow_revs()
    written = unchanged = skipped = 0
    for row in rows:
        slug = row.get("slug")
        if not slug:
            continue
        # wiki-source list rows carry content+meta inline; other
        # sources need the per-slug get (slow path, rarely taken).
        full = row if "content" in row else lesson(slug)
        content = text_from_html(full.get("content"))
        title = text_from_html(
            full.get("title") or full.get("topic")
            or row.get("topic") or slug)
        if len(content) < 20:
            skipped += 1
            continue
        rev = str(full.get("modified") or row.get("modified")
                  or "").strip()
        if rev and have.get(f"lesson/{slug}") == rev:
            unchanged += 1
            continue
        meta = {
            key: value if isinstance(value, list) else [str(value)]
            for key, value in dict(full.get("meta") or {}).items()
        }
        meta.update({"shadow_source": ["education-lesson"],
                     "shadow_model": ["bge-m3"]})
        if rev:
            meta["shadow_rev"] = [rev]
        post(f"{MDDB}/add", {
            "collection": COLLECTION,
            "key": f"lesson/{slug}",
            "lang": "en",
            "contentMd": f"{title}\n\n{content}",
            "meta": meta,
        })
        written += 1
    print(json.dumps({"collection": COLLECTION, "lessons": written,
                      "unchanged": unchanged, "skipped_short": skipped}))
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sync", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()
    if not args.sync:
        parser.error("--sync is required")
    return sync(args.limit)


if __name__ == "__main__":
    raise SystemExit(main())
