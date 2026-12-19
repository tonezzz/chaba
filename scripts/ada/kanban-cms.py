#!/usr/bin/env python3
"""kanban-cms — render docs/ssot/kanban/cards/*.yml into the dev-kanban
CMS page. Replaces the hand-maintained page: the board is always live.

Sections: Automation health (cms-auto-* cards first — they are failures
asking for work), then the kanban columns (review/backlog/done/…) as the
canonical axis. `program:` is a facet inside each column — a per-program
count line plus a program column on every row — never a router that
removes cards from their column (attention-first inversion, card
kanban-cms-attention-rollup-render-fixes). Runs on any host with a chaba
checkout + MDDB access; a --check mode prints the markdown without
publishing.

Page contract: docs/ssot/infrastructure/ssot.cms.yml — dev-kanban is
kind=page domain=dev status=active, landing in the 'Ops & infra' nav
section; kind/domain/status/summary/fresh_for are required meta.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

import yaml

MDDB = os.environ.get("MDDB_BASE_URL", "http://100.102.134.91:11027/v1").rstrip("/")
COLLECTION = "ada-cms-pages"
# board2 deep-links cards via #card=<id>; tony-ha edge is the verified
# public surface (HA dashboard iframes /apps/board2/, CF-Access gated).
BOARD_URL = os.environ.get(
    "KANBAN_CMS_BOARD_URL",
    "https://tony-ha.surf-thailand.com/apps/board2/")
FRESH_FOR = 3600  # meta `updated` may lag content by at most this many seconds
REPO = Path(os.environ.get(
    "CHABA_REPO",
    str(Path(__file__).resolve().parents[2])))
CARDS = REPO / "docs" / "ssot" / "kanban" / "cards"
HASH_FILE = Path(os.environ.get(
    "KANBAN_CMS_HASH", "/tmp/kanban-cms-pub-hash.json"))
COLUMN_ORDER = ["review", "in-progress", "active", "backlog", "done"]
COLUMN_TITLE = {
    "review": "Needs attention",
    "in-progress": "In progress",
    "active": "Active",
    "backlog": "Backlog",
    "done": "Done",
}


def _truncate(s: str, n: int = 110) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def load_cards() -> list[dict]:
    cards = []
    for p in sorted(CARDS.glob("*.yml")):
        try:
            c = yaml.safe_load(p.read_text()) or {}
        except Exception:
            continue
        c["_file"] = p.stem
        c.setdefault("id", p.stem)
        cards.append(c)
    return cards


def card_link(c: dict) -> str:
    cid = c.get("id") or c.get("_file") or ""
    title = c.get("title") or cid
    return f"[{title}]({BOARD_URL}#card={cid})"


def _canon_program(prog) -> str:
    """Normalize a `program:` value to its canonical slug. Cards routed
    at program-slugs like `edge-exhaust-program` name the same program
    as `edge-exhaust` — strip the epic suffix so they facet together."""
    p = str(prog or "").strip()
    return p[:-len("-program")] if p.endswith("-program") else p


def _prog_label(by_id: dict, canon: str) -> str:
    """Display label for a program facet: the epic card's title when it
    exists, else the humanized slug (never a raw `-program` slug)."""
    if not canon:
        return "unprogrammed"
    for eid in (f"{canon}-program", canon):
        epic = by_id.get(eid)
        if epic and epic.get("title"):
            return _truncate(str(epic["title"]), 48)
    return canon.replace("-", " ")


def _prog_key(c: dict) -> str:
    return _canon_program(c.get("program"))


def _queued_tag(c: dict) -> str:
    st = str((c.get("action") or {}).get("status") or "")
    return f" · {st}" if st in {"queued", "dispatching", "claimed",
                                "running"} else ""


def row(c: dict, prog: str = "") -> str:
    prio = f" · {c['priority']}" if c.get("priority") else ""
    upd = f" · {c['updated']}" if c.get("updated") else ""
    note = _truncate(c.get("note") or c.get("metric") or "")
    facet = f" {prog} |" if prog else " |"
    return (f"| {card_link(c)} |{facet} {note} |"
            f"{prio}{upd}{_queued_tag(c)} |")


def render(cards: list[dict]) -> str:
    auto = [c for c in cards if str(c.get("id", "")).startswith("cms-auto-")]
    rest = [c for c in cards
            if not str(c.get("id", "")).startswith("cms-auto-")]
    by_id = {str(c.get("id") or c.get("_file") or ""): c for c in cards}
    rendered_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    out = ["# Dev Kanban",
           "",
           (f"Live board rendered {rendered_at} from this checkout's "
            "`docs/ssot/kanban/cards/*.yml` "
            f"({len(cards)} card files — the live board-api count may be "
            "ahead by snapshot lag). Health cards auto-open when a CMS "
            "automation goes stale and auto-close when it recovers. "
            f"[Open the board]({BOARD_URL})."),
           ""]
    if auto:
        open_auto = [c for c in auto if c.get("column") != "done"]
        out += ["## Automation health", "",
                "| page | program | note | |",
                "|---|---|---|---|"]
        out += [row(c) for c in open_auto] or ["| — | | all healthy | |"]
        out.append("")
    # Column is the canonical axis (spec amendment 2026-12-19): program is
    # a facet inside each column, never a router that removes cards from
    # their column. Program epic cards ({program}-program) render as
    # ordinary rows — they are real backlog items.
    col_totals: dict[str, int] = {}
    for c in cards:
        col_totals[str(c.get("column") or "backlog")] = \
            col_totals.get(str(c.get("column") or "backlog"), 0) + 1
    by_col: dict[str, list[dict]] = {}
    for c in rest:
        by_col.setdefault(str(c.get("column") or "backlog"), []).append(c)
    for col in COLUMN_ORDER + sorted(set(by_col) - set(COLUMN_ORDER)):
        items = by_col.get(col)
        if not items:
            continue
        total = col_totals.get(col, len(items))
        shown = items
        if col == "done":
            items = sorted(items, key=lambda c: str(c.get("updated") or ""),
                           reverse=True)
            shown = items[:15]
        # Per-program facet counts over the full column membership
        # (pre-truncation), so the breakdown stays honest on Done.
        facet_counts: dict[str, int] = {}
        for c in items:
            facet_counts[_prog_key(c)] = facet_counts.get(_prog_key(c), 0) + 1
        facets = " · ".join(
            f"{_prog_label(by_id, k)} {n}"
            for k, n in sorted(facet_counts.items(),
                               key=lambda kv: (-kv[1], kv[0])))
        out += [f"## {COLUMN_TITLE.get(col, col.title())} "
                f"({len(shown)} of {total})",
                "",
                f"_{facets}_" if facets else "",
                "",
                "| card | program | note | |",
                "|---|---|---|---|"]
        shown = sorted(
            shown,
            key=lambda c: (_prog_key(c) or "~",
                           str(c.get("id") or c.get("_file") or "")))
        for c in shown:
            pk = _prog_key(c)
            out.append(row(c, _prog_label(by_id, pk) if pk else ""))
        out.append("")
    return "\n".join(out)


def publish(md: str, title: str, lang: str = "en") -> bool:
    try:
        pub = json.loads(HASH_FILE.read_text())
    except Exception:
        pub = {}
    h = hashlib.sha256(md.encode()).hexdigest()[:16]
    hkey = f"dev-kanban:{lang}"
    at_key = f"{hkey}:at"
    if pub.get(hkey) == h:
        # Content unchanged — skip the MDDB write, but only while the
        # last publish is younger than FRESH_FOR; past that, republish
        # the same body so meta `updated`/`last_verified` stay honest.
        try:
            if time.time() - float(pub.get(at_key) or 0) < FRESH_FOR:
                return True
        except (TypeError, ValueError):
            pass
    # Merge existing meta so memory-schema fields set by
    # cms-normalize-meta.py (and the original valid_from) survive.
    old_meta = {}
    try:
        req = urllib.request.Request(
            f"{MDDB}/get",
            data=json.dumps({"collection": COLLECTION, "key": "dev-kanban",
                             "lang": lang}).encode(),
            headers={"Content-Type": "application/json"})
        old = json.load(urllib.request.urlopen(req, timeout=30))
        old_meta = {k: (v if isinstance(v, list) else [str(v)])
                    for k, v in (old.get("meta") or {}).items()}
    except Exception:
        pass
    today = time.strftime("%Y-%m-%d", time.gmtime())
    meta = dict(old_meta)
    meta.update({
        "kind": ["page"], "attribute": ["page"], "bank": ["cms"],
        "slug": ["dev-kanban"], "subject": ["dev-kanban"],
        "title": [title], "format": ["markdown"], "lang": [lang],
        "domain": ["dev"], "scope": ["tony"], "status": ["active"],
        "source": ["api"], "generated_by": ["kanban-cms"],
        "written_by": ["kanban-cms"],
        "sources": ["kanban-cards"], "fresh_for": ["3600"],
        "updated": [time.strftime("%Y-%m-%dT%H:%M:%S+00:00",
                                  time.gmtime())],
        "last_verified": [today],
        "instance": ["kanban-cms"],
    })
    meta.setdefault("valid_from", [today])
    body = json.dumps({"collection": COLLECTION, "key": "dev-kanban",
                       "lang": lang, "contentMd": md,
                       "meta": meta}).encode()
    req = urllib.request.Request(f"{MDDB}/add", data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        # /add blocks while the mddb embed queue waits for a slot (30s cap
        # server-side, then drops the vector). 30s client timeout raced that
        # window during the 2026-10-07 queue backlog — publish=FAIL even though
        # the doc saved. Give the server headroom; the write is idempotent.
        with urllib.request.urlopen(req, timeout=120) as r:
            if r.status < 300:
                pub[hkey] = h
                pub[at_key] = time.time()
                try:
                    HASH_FILE.write_text(json.dumps(pub))
                except Exception:
                    pass
                return True
    except Exception as exc:
        print(f"mddb add dev-kanban/{lang}: {exc}", file=sys.stderr)
    return False


def main() -> int:
    check = "--check" in sys.argv
    cards = load_cards()
    md = render(cards)
    md += ("\n\n---\n*Generated by kanban-cms from "
           "docs/ssot/kanban/cards/*.yml.*\n")
    if check:
        print(md)
        return 0
    ok = publish(md, "Dev Kanban", "en")
    th = md.replace("# Dev Kanban", "# กระดานงาน Dev", 1)
    ok &= publish(th, "กระดานงาน Dev", "th")
    print(f"kanban-cms: {len(cards)} cards, publish={'ok' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
