#!/usr/bin/env python3
"""Recurring-title hit dedupe for Weaviate search consumers.

focus-inbox / dispatch-outcomes / kanban spec-gap / job-def producers
emit N docs per recurring event whose titles differ only by an embedded
date, time, or dedup hash (e.g. 2026-12-29-190713-retry-storm-hot-
container-detected.yml vs ...-detected-8b4e0a.yml). Hybrid search
returns arbitrary-date siblings and buries the newest — the KNB-3664
bench v2 misses i01/i02/k05/d02 are all this pattern (OPS-3762).

dedupe_hits() collapses each (normalized-title, parent-dir) group to
its newest member — newest by lastModified, falling back to a date
parsed from the path — while keeping the group's best rank position.
Grouping is scoped to the parent directory so distinct same-name files
(server.py, README.md) in different dirs never merge. Shared by
mcp-servers/mcp-weaviate/server.py (search_kb) and
scripts/bench-retrieval-mddb-weaviate.py (weaviate arm) so the bench
measures the same post-processing agents see.
"""
import re

# Leading noise stripped repeatedly until stable:
#   dispatch-outcome-<date>-<time>-   literal prefix, only before digits
#   YYYY-MM-DD[-HHMMSS]-              focus-inbox / jobs / reports
#   YYYYMMDD[-HHMMSS]-                dispatch outcomes (CE and BE years)
_LEADING_RE = re.compile(
    r"^(?:dispatch-outcome-(?=\d)"
    r"|\d{4}-\d{2}-\d{2}(?:-\d{6})?-"
    r"|\d{8}-\d{6}-"
    r"|\d{8}-)"
)
# Trailing dedup hash: -<6 hex> before the extension (card/inbox suffixes)
_HASH_SUFFIX_RE = re.compile(r"-[0-9a-f]{6}(?=\.[A-Za-z0-9]+$)")
# Trailing compact date: -YYYYMMDD before the extension
_DATE_SUFFIX_RE = re.compile(r"-\d{8}(?=\.[A-Za-z0-9]+$)")

_MIN_KEY_LEN = 4

# Path date candidates: YYYY-MM-DD[-HHMMSS] or YYYYMMDD[-HHMMSS],
# years 19xx/20xx/21xx and Buddhist-era 25xx (converted -543).
_PATH_DATE_RE = re.compile(
    r"(?<!\d)((?:19|20|21|25|26)\d{2})-?(\d{2})-?(\d{2})-?(\d{6})?(?!\d)"
)
_LM_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})")
_LM_DATE_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


def normalize_title(title):
    """Strip leading date/time prefixes, trailing dedup hash and
    trailing compact date so recurring-event siblings share a key."""
    t = (title or "").strip().lower()
    if not t:
        return ""
    prev = None
    while prev != t:
        prev = t
        t = _LEADING_RE.sub("", t, count=1)
    t = _HASH_SUFFIX_RE.sub("", t)
    t = _DATE_SUFFIX_RE.sub("", t)
    return re.sub(r"\s+", " ", t).strip()


def _path_date_key(path):
    best = ""
    for m in _PATH_DATE_RE.finditer(path or ""):
        y = int(m.group(1))
        if y >= 2500:
            y -= 543  # Buddhist-era compact year -> CE
        mo, d = int(m.group(2)), int(m.group(3))
        hhmmss = m.group(4) or "000000"
        key = f"{y:04d}{mo:02d}{d:02d}{hhmmss}"
        if key > best:
            best = key
    return best


def hit_date_key(hit):
    """Comparable recency key (YYYYMMDDHHMMSS string, "" = unknown).

    Prefers lastModified/last_modified (ISO); falls back to the latest
    date found in the hit's path.
    """
    lm = hit.get("lastModified") or hit.get("last_modified") or ""
    lm = str(lm)
    m = _LM_RE.search(lm)
    if m:
        return "".join(m.groups())
    m = _LM_DATE_RE.search(lm)
    if m:
        return "".join(m.groups()) + "000000"
    return _path_date_key(hit.get("path") or "")


def path_group_key(path):
    """Group key for a repo-relative doc path.

    Mirrors _group_key() for Weaviate SSOTDocument hits whose ``title``
    property is the file basename (scripts/weaviate/index-ssot.mjs sets
    ``title = path.split("/").pop()``). Used by the retrieval bench to
    expand known-item qrels to recurring-event sibling sets — any corpus
    path sharing the key is the same consumer-visible answer.
    """
    path = path or ""
    title = path.rsplit("/", 1)[-1]
    nt = normalize_title(title)
    if len(nt) < _MIN_KEY_LEN:
        return ("__raw__" + title, "")
    parent = path.rsplit("/", 1)[0] if "/" in path else ""
    return (nt, parent)


def _group_key(hit, index):
    path = hit.get("path") or ""
    title = hit.get("title") or ""
    nt = normalize_title(title or path.rsplit("/", 1)[-1])
    if len(nt) < _MIN_KEY_LEN:
        # untitled/degenerate titles never merge
        return ("__raw__" + (title or path or str(index)), "")
    parent = path.rsplit("/", 1)[0] if "/" in path else ""
    return (nt, parent)


def dedupe_hits(hits):
    """Collapse recurring-title duplicate hits.

    Groups by (normalized title, parent dir); within a group keeps the
    member with the newest hit_date_key (ties -> earliest/best-ranked
    member). Surviving hits of a collapsed group carry
    ``dedup_collapsed`` = number of siblings removed. Group position =
    the position of the group's best-ranked member.

    Returns (kept_hits, collapsed_count).
    """
    groups = {}
    order = []
    for i, h in enumerate(hits):
        key = _group_key(h, i)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(h)

    kept = []
    collapsed = 0
    for key in order:
        members = groups[key]
        rep = members[0]
        best = hit_date_key(rep)
        for h in members[1:]:
            k = hit_date_key(h)
            if k > best:
                rep, best = h, k
        if len(members) > 1:
            rep = dict(rep)
            rep["dedup_collapsed"] = len(members) - 1
            collapsed += len(members) - 1
        kept.append(rep)
    return kept, collapsed
