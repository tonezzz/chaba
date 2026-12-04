#!/usr/bin/env python3
"""Repair pass — lesson-401234d85872 kk-cms-only-memory-pilot dup.

What happened: the lesson's ORIGINAL page sits on a non-canonical title
Education:Kaewta-CMS-only-memory-pilot (topic meta 'kk-cms-only-memory-
pilot' -> slug lesson-401234d85872). The door upserts by
lesson_wiki_title(topic) = Education:Kk-Cms-Only-Memory-Pilot, so the
polish re-file CREATED a second page instead of updating — the known
dup hazard (docs/ssot/jobs/education/2026-11-25-lesson-polish-pass.yml).

State before repair (verified):
  - Education:Kaewta-CMS-only-memory-pilot  nr=2026-12-03 (stale),
    learned_at=2026-11-26, source=board-session, no_th=1, body 2816ch
  - Education:Kk-Cms-Only-Memory-Pilot      nr=2026-12-12 (new),
    learned_at=2026-12-04 (DEGRADED — page didn't exist so nothing to
    preserve), source=link, body byte-identical 2816ch

Repair (the 2026-11-30 canonical-title-migration pattern, adapted —
the canonical page already exists this time):
  1. /wiki/page rewrite Education:Kk-Cms-Only-Memory-Pilot with the
     ORIGINAL provenance restored (learned_at=2026-11-26,
     source=board-session) + nr=2026-12-12 + same body + categories.
  2. /wiki/page rewrite Education:Kaewta-CMS-only-memory-pilot ->
     #REDIRECT to the canonical page (no Education template -> skipped
     by op:list; links still resolve).
  3. /lesson re-file -> door finds the canonical page, preserves
     learned_at=2026-11-26 from its meta, keeps nr=2026-12-12 (explicit
     override), normalizes source->link (enum), rewrites the page in
     sink-canonical format AND refreshes the MDDB chaba-lessons mirror
     (which currently holds the degraded learned_at=2026-12-04).

If step 3 fails, steps 1-2 still leave the wiki store correct; only
the mirror meta drifts (documented caveat, mirror is a retrieval
index not the store).

Usage: python3 .dispatch-scratch/lesson-polish-20261204-repair.py [--run|--verify]
"""
import html
import json
import sys
import time
import urllib.request
from pathlib import Path

API = "https://idc03.taila0626a.ts.net:10000"
WIKIPAGE = API + "/wiki/page"
LESSON = API + "/lesson"
SNAP = Path(__file__).resolve().parent / "lessons-after.json"
if not SNAP.exists():
    # bulky full-body snapshots live in /tmp, not the repo
    SNAP = Path("/tmp/lesson-polish-20261204-lessons-after.json")

OLD_TITLE = "Education:Kaewta-CMS-only-memory-pilot"
NEW_TITLE = "Education:Kk-Cms-Only-Memory-Pilot"
SLUG = "lesson-401234d85872"
TOPIC = "kk-cms-only-memory-pilot"
TODAY = "2026-12-04"
NR = "2026-12-12"          # staggered date assigned by the polish pass
LEARNED = "2026-11-26"     # original first-learn date (old page meta)


def post(url, body, timeout=180):
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def _topic_slug(topic: str) -> str:
    import re
    return re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")


def canonical_wikitext(body_text: str) -> str:
    """Replicates WikiLessonSink._wikitext for this lesson, with the
    restored provenance (learned_at/source from the original page)."""
    cats = ["Education", "Education/Level/working",
            "Education/Status/open",
            f"Education/Topics/{_topic_slug(TOPIC)}"]
    lines = ["{{แม่แบบ:Education",
             f"|topic={TOPIC}", "|level=working",
             "|source=board-session",
             f"|learned_at={LEARNED}", f"|next_review={NR}",
             "|status=open", f"|updated={TODAY}",
             "|no_th=",
             f"|event_id=kk-cms-only-memory-pilot-polish-{TODAY}",
             "}}", "", body_text, ""]
    lines += [f"[[Category:{c}]]" for c in dict.fromkeys(cats)]
    return "\n".join(lines)


def lesson_row(lessons: list, title: str) -> dict:
    for l in lessons:
        if l.get("wiki_title") == title:
            return l
    return {}


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "--verify"
    lessons = json.loads(SNAP.read_text()) if SNAP.exists() else []

    if mode == "--verify":
        d = post(LESSON, {"op": "list", "content": 1}, timeout=300)
        rows = [l for l in d.get("lessons", [])
                if l.get("slug") == SLUG]
        print(f"verify: {len(rows)} row(s) for {SLUG}")
        for l in rows:
            m = l.get("meta") or {}
            print(f"  {l.get('wiki_title')} nr={l.get('next_review')} "
                  f"learned_at={m.get('learned_at')} "
                  f"source={m.get('source')} level={l.get('level')} "
                  f"no_th={l.get('no_th')} body={len(l.get('content') or '')}")
        # full-corpus dup check
        from collections import Counter
        c = Counter(l["slug"] for l in d.get("lessons", []))
        dups = {s: n for s, n in c.items() if n > 1}
        print(f"corpus: {len(d.get('lessons', []))} rows, "
              f"{len(c)} unique slugs, dups={dups or 'none'}")
        return 0 if len(rows) == 1 and not dups else 1

    if mode != "--run":
        print(__doc__)
        return 2

    if not lessons:
        print("no snapshot — fetch first")
        return 2
    new_row = lesson_row(lessons, NEW_TITLE)
    old_row = lesson_row(lessons, OLD_TITLE)
    body_text = (new_row.get("content")
                 or old_row.get("content") or "")
    if not body_text:
        print("FAIL: no content found for either page")
        return 2
    if (new_row.get("content") or "") != (old_row.get("content") or ""):
        print("WARN: page bodies differ — using NEW page body "
              f"({len(new_row.get('content') or '')} vs "
              f"{len(old_row.get('content') or '')})")

    # 1. canonical page: restore provenance, keep polished nr
    wt = canonical_wikitext(body_text)
    try:
        r = post(WIKIPAGE, {
            "title": NEW_TITLE, "wikitext": wt, "from": "devin",
            "summary": "lesson-polish: restore learned_at/source "
                       "provenance on canonical page (dup repair)"})
        print("OK  canonical:", r.get("message"))
    except Exception as e:  # noqa: BLE001
        print("FAIL canonical:", str(e)[:200])
        return 1
    time.sleep(0.7)

    # 2. old page -> redirect (drops it out of op:list reads)
    try:
        r = post(WIKIPAGE, {
            "title": OLD_TITLE,
            "wikitext": f"#REDIRECT [[{NEW_TITLE}]]",
            "from": "devin",
            "summary": "lesson-polish: redirect non-canonical dup to "
                       "canonical Education: page"})
        print("OK  redirect:", r.get("message"))
    except Exception as e:  # noqa: BLE001
        print("FAIL redirect:", str(e)[:200])
        return 1
    time.sleep(0.7)

    # 3. /lesson re-file — preserve-merge picks up learned_at=2026-11-26
    #    from the fixed canonical page; syncs the MDDB mirror.
    payload = {"topic": TOPIC, "level": "working", "source": "link",
               "status": "open",
               "content": html.escape(body_text, quote=False),
               "next_review": NR, "no_th": True, "from": "devin"}
    try:
        r = post(LESSON, payload, timeout=300)
        print("OK  lesson re-file:", json.dumps(r)[:300])
    except Exception as e:  # noqa: BLE001
        print("FAIL lesson re-file (wiki store already correct; mirror "
              f"may hold degraded learned_at): {str(e)[:200]}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
