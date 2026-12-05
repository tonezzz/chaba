#!/usr/bin/env python3
"""kanban-cms — render docs/ssot/kanban/cards/*.yml into the dev-kanban
CMS page. Replaces the hand-maintained page: the board is always live.

Sections: Automation health (cms-auto-* cards first — they are failures
asking for work), then Review, Backlog, Done grouped by column. Runs on
any host with a chaba checkout + MDDB access; a --check mode prints the
markdown without publishing.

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


def row(c: dict) -> str:
    prio = f" · {c['priority']}" if c.get("priority") else ""
    upd = f" · {c['updated']}" if c.get("updated") else ""
    note = _truncate(c.get("note") or "")
    return f"| {card_link(c)} | {note} |{prio}{upd} |"


def render(cards: list[dict]) -> str:
    auto = [c for c in cards if str(c.get("id", "")).startswith("cms-auto-")]
    prog_cards = [c for c in cards if c.get("program")]
    rest = [c for c in cards
            if not str(c.get("id", "")).startswith("cms-auto-")
            and not c.get("program")]
    out = ["# Dev Kanban",
           "",
           ("Live board rendered from `docs/ssot/kanban/cards/*.yml` "
            f"({len(cards)} cards). Health cards auto-open when a CMS "
            "automation goes stale and auto-close when it recovers. "
            f"[Open the board]({BOARD_URL})."),
           ""]
    if auto:
        open_auto = [c for c in auto if c.get("column") != "done"]
        out += ["## Automation health", "",
                "| page | state | |",
                "|---|---|---|"]
        out += [row(c) for c in open_auto] or ["| — | all healthy | |"]
        out.append("")
    # Programs: cards with `program:` group under their <name>-program epic
    progs: dict[str, list[dict]] = {}
    for c in prog_cards:
        progs.setdefault(c["program"], []).append(c)
    for prog, members in sorted(progs.items()):
        epic = next((c for c in members
                     if c.get("id") == f"{prog}-program"), None)
        kids = [c for c in members if c is not epic]
        out += [f"## Program: {(epic or {}).get('title') or prog}", ""]
        if epic:
            m = _truncate(epic.get("metric") or "", 160)
            if m:
                out += [f"**Target:** {m}", ""]
        out += ["| card | state | metric / note |", "|---|---|---|"]
        kids.sort(key=lambda c: COLUMN_ORDER.index(c["column"])
                  if c.get("column") in COLUMN_ORDER else len(COLUMN_ORDER))
        for c in kids:
            out.append(f"| {card_link(c)} | "
                       f"{c.get('column') or '?'} | "
                       f"{_truncate(c.get('metric') or c.get('note') or '')} |")
        out.append("")
    by_col: dict[str, list[dict]] = {}
    for c in rest:
        by_col.setdefault(str(c.get("column") or "backlog"), []).append(c)
    for col in COLUMN_ORDER + sorted(set(by_col) - set(COLUMN_ORDER)):
        items = by_col.get(col)
        if not items:
            continue
        if col == "done":
            items = sorted(items, key=lambda c: str(c.get("updated") or ""),
                           reverse=True)[:15]
        out += [f"## {COLUMN_TITLE.get(col, col.title())} ({len(items)})",
                "", "| card | note | |", "|---|---|---|"]
        out += [row(c) for c in items]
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
