#!/usr/bin/env python3
"""handoff-refs.py — cross-agent handoff pointer rollup for chaba memory (L0).

Renders ~/.local/share/chaba/handoff-refs.md — one '## Handoff refs'
snapshot consumed by the devin profile's handoff-refs section
(docs/ssot/chaba/ssot.chaba.memory.yml via render-memory.py,
kind: rolling-log, entry_match '^## Handoff refs').

Why: 2026-12-30 benchnest incident — an OpenChamber session wrote its
handoff to mddb benchnest/ref/* and left the repo file uncommitted on a
diverged idc02 checkout. No agent's session-start context reads mddb,
so the handoff stayed invisible until Tony pointed at it. This producer
surfaces handoff pointers where sessions actually look: mddb ref docs,
pending focus-inbox entries, and recent report/dispatch artifacts.

Sources (all fail-soft — a missing source degrades to a note, never a
crash; the local repo scan is the always-available floor):

  * mddb ref docs   POST {MDDB_REF_BASE}/search per collection in
                    MDDB_REF_COLLECTIONS (default 'benchnest') — docs
                    whose key starts 'ref/' or meta.kind ends '.ref'
  * focus-inbox     newest docs/ssot/focus-inbox/*.yml (pending only —
                    processed/ subdir excluded)
  * reports         newest docs/reports/*.md named *ref*|*handoff*|
                    *assessment*
  * dispatch        newest docs/dispatch-outcomes/**/*.md

Runs on each memory-render host (tony_dell, tony_omen, idc03 — the
chaba-render-memory job set). Repo sources read the checkout this
script lives in (exec checkout on job hosts). Exit 1 only when every
source group came back empty.

Usage:
  handoff-refs.py [--check] [--out PATH]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
OUT = Path(os.environ.get(
    "HANDOFF_REFS_OUT",
    str(Path.home() / ".local/share/chaba/handoff-refs.md")))

MDDB_BASE = os.environ.get(
    "MDDB_REF_BASE", "http://100.102.134.91:11023/v1").rstrip("/")
MDDB_COLLECTIONS = [
    c.strip() for c in os.environ.get(
        "MDDB_REF_COLLECTIONS", "benchnest").split(",") if c.strip()]

MAX_ITEMS = int(os.environ.get("HANDOFF_REFS_MAX", "12"))
INBOX_KEEP = 5
REPORT_KEEP = 5
DISPATCH_KEEP = 3
REPORT_NAME_RE = ("ref", "handoff", "assessment")


def _post(base: str, path: str, payload: dict, timeout: float = 20):
    req = urllib.request.Request(
        f"{base.rstrip('/')}/{path}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def collect_mddb_refs() -> tuple[list[dict], list[str]]:
    """Newest-first ref docs across MDDB_REF_COLLECTIONS."""
    items, notes = [], []
    for coll in MDDB_COLLECTIONS:
        try:
            docs = _post(MDDB_BASE, "search",
                         {"collection": coll, "query": "", "limit": 200})
        except Exception as e:  # noqa: BLE001 — fail-soft by design
            notes.append(f"mddb {coll}: unreachable ({type(e).__name__})")
            continue
        if isinstance(docs, dict):
            docs = docs.get("documents") or docs.get("docs") or []
        for d in docs:
            key = d.get("key", "")
            meta = d.get("meta") or {}
            kinds = meta.get("kind") or []
            is_ref = key.startswith("ref/") or any(
                str(k).endswith(".ref") for k in kinds)
            if not is_ref:
                continue
            date = ((meta.get("date") or [""])[0]
                    or (d.get("updated_at") or "")[:10])
            path = ((meta.get("path") or [""])[0]
                    or "").strip()
            title = ""
            content = d.get("content_md") or ""
            for line in content.splitlines():
                if line.startswith("# "):
                    title = line[2:].strip()
                    break
            items.append({
                "source": f"mddb {coll}/{key}",
                "date": date, "title": title or key,
                "detail": path,
            })
    items.sort(key=lambda i: i["date"], reverse=True)
    return items[:MAX_ITEMS], notes


def _yaml_field(path: Path, fields: tuple[str, ...]) -> str:
    try:
        import yaml
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return ""
    for f in fields:
        v = data.get(f) if isinstance(data, dict) else None
        if isinstance(v, str) and v.strip():
            return v.strip().splitlines()[0][:120]
    return ""


def collect_focus_inbox() -> list[dict]:
    d = ROOT / "docs/ssot/focus-inbox"
    if not d.is_dir():
        return []
    files = sorted((p for p in d.glob("*.yml") if p.is_file()),
                   key=lambda p: p.stat().st_mtime, reverse=True)[:INBOX_KEEP]
    out = []
    for p in files:
        label = _yaml_field(p, ("label", "title")) or p.stem
        text = _yaml_field(p, ("text",))
        out.append({
            "source": "focus-inbox",
            "date": datetime.fromtimestamp(p.stat().st_mtime).strftime(
                "%Y-%m-%d"),
            "title": label,
            "detail": text[:100],
        })
    return out


def collect_reports() -> list[dict]:
    d = ROOT / "docs/reports"
    if not d.is_dir():
        return []
    cands = [p for p in d.glob("*.md")
             if any(t in p.name.lower() for t in REPORT_NAME_RE)]
    cands.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return [{
        "source": "report",
        "date": datetime.fromtimestamp(p.stat().st_mtime).strftime(
            "%Y-%m-%d"),
        "title": p.stem,
        "detail": f"docs/reports/{p.name}",
    } for p in cands[:REPORT_KEEP]]


def collect_dispatch() -> list[dict]:
    d = ROOT / "docs/dispatch-outcomes"
    if not d.is_dir():
        return []
    files = sorted(d.rglob("*.md"),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    return [{
        "source": "dispatch-outcome",
        "date": datetime.fromtimestamp(p.stat().st_mtime).strftime(
            "%Y-%m-%d"),
        "title": p.stem[:80],
        "detail": str(p.relative_to(ROOT)),
    } for p in files[:DISPATCH_KEEP]]


def render(items: list[dict], notes: list[str]) -> str:
    now = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
    lines = [f"## Handoff refs — {now} +07", ""]
    if not items:
        lines.append("_(no handoff refs found)_")
    for it in items[:MAX_ITEMS]:
        tail = f" — {it['detail']}" if it.get("detail") else ""
        lines.append(f"- [{it['source']}] {it['title']}"
                     f" ({it['date']}){tail}")
    if notes:
        lines += ["", "_source notes:_"] + [f"- {n}" for n in notes]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true",
                    help="print snapshot, write nothing")
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args()

    mddb_items, notes = collect_mddb_refs()
    groups = [
        ("mddb", mddb_items),
        ("focus-inbox", collect_focus_inbox()),
        ("reports", collect_reports()),
        ("dispatch", collect_dispatch()),
    ]
    items = []
    for _name, group in groups:
        items.extend(group)
    # newest-first across sources, stable within equal dates
    items.sort(key=lambda i: i["date"], reverse=True)

    text = render(items, notes)
    if args.check:
        sys.stdout.write(text)
        return 0
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(out)
    if not items:
        print("handoff-refs: no refs found", file=sys.stderr)
        return 1
    print(f"handoff-refs: {len(items)} refs -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
