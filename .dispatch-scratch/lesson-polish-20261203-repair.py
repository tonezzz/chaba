#!/usr/bin/env python3
"""Repair pass — restore the 6 lessons truncated by BODY_MAX=20000.

Root cause: board-api validate_event() truncates ev["body"] to
publication.BODY_MAX=20000 chars. /lesson sends content html-escaped,
so any lesson whose ESCAPED body exceeds 20000 chars is silently cut
before html_to_wikitext + the wiki edit — permanent tail loss (Thai
sections, pointers, whole follow-up sections).

Affected (verified byte-level): lesson-51569f4faa8f, lesson-bab732f3fa0b,
lesson-dffe269a27c5, lesson-e1eabf680d4b, lesson-f16f13e54382,
lesson-f9068ebe2181. Latent victim NOT YET hit: lesson-34d534c1f525
(escaped >20000, not re-filed today — will truncate on its next
/lesson re-file; needs the same /wiki/page path or a BODY_MAX fix).

Fix path: POST /wiki/page {title: Education:*, wikitext} — the guarded
raw-page door (WIKI_PAGE_PREFIXES admits Education:, limit 200KB).
Writes the FULL page wikitext verbatim: template + original body +
categories, exactly as WikiLessonSink._wikitext would emit. Bypasses
validate_event entirely -> no 20k cap, no html round-trip.

Caveat: /wiki/page does NOT sync the MDDB chaba-lessons mirror — the
mirror keeps the truncated revision for these 6 until a code fix
(BODY_MAX raise / format=wikitext passthrough on /lesson) lands.
Wiki is canonical; mirror is a retrieval index.

Usage: python3 .dispatch-scratch/lesson-polish-20261203-repair.py [--run|--verify]
"""
import hashlib
import json
import sys
import time
import urllib.request
from datetime import date, timedelta
from pathlib import Path

API = "https://idc03.taila0626a.ts.net:10000"
WIKIPAGE = API + "/wiki/page"
LESSON = API + "/lesson"
TODAY = "2026-12-03"
NR_BASE = date(2026, 12, 10)
NR_SPREAD = 7

SLUGS = ["lesson-51569f4faa8f", "lesson-bab732f3fa0b",
         "lesson-dffe269a27c5", "lesson-e1eabf680d4b",
         "lesson-f16f13e54382", "lesson-f9068ebe2181"]

BEFORE_JSON = "/tmp/lessons-list.json"   # pre-pass snapshot (full bodies)


def post(url, body, timeout=180):
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def nr_for(slug: str) -> str:
    h = int(hashlib.sha1(slug.encode()).hexdigest()[:8], 16)
    return (NR_BASE + timedelta(days=h % NR_SPREAD)).isoformat()


def topic_slug(topic: str) -> str:
    import re
    return re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")


def page_wikitext(l: dict, nr: str) -> str:
    """Replicates WikiLessonSink._wikitext for a lesson event — same
    field order, same category set."""
    m = l.get("meta") or {}
    topic = l["topic"]
    level = l.get("level") or "working"
    source = m.get("source") or "chat"
    learned = m.get("learned_at") or TODAY
    status = m.get("status") or l.get("status") or "open"
    no_th = bool(m.get("no_th") or l.get("no_th"))
    stem = l["wiki_title"].split(":", 1)[-1].lower()
    cats = ["Education", f"Education/Level/{level}",
            f"Education/Status/{status}"]
    ts = topic_slug(topic)
    if ts:
        cats.append(f"Education/Topics/{ts}")
    lines = ["{{แม่แบบ:Education",
             f"|topic={topic}", f"|level={level}", f"|source={source}",
             f"|learned_at={learned}", f"|next_review={nr}",
             f"|status={status}", f"|updated={TODAY}",
             f"|no_th={'1' if no_th else ''}",
             f"|event_id={stem}-polish-{TODAY}",
             "}}", "", l["content"], ""]
    lines += [f"[[Category:{c}]]" for c in dict.fromkeys(cats)]
    return "\n".join(lines)


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "--verify"
    before = {l["slug"]: l
              for l in json.load(open(BEFORE_JSON))["lessons"]}
    if mode == "--verify":
        d = post(LESSON, {"op": "list", "content": 1}, timeout=180)
        after = {l["slug"]: l for l in d.get("lessons", [])}
        ok = 0
        for s in SLUGS:
            b = (before.get(s) or {}).get("content") or ""
            a = (after.get(s) or {}).get("content") or ""
            nr = (after.get(s) or {}).get("next_review")
            same = a == b
            ok += same
            print(f"{'OK ' if same else 'BAD'} {s} content {len(a)}/{len(b)} "
                  f"nr={nr}")
        print(f"verify: {ok}/{len(SLUGS)} restored byte-identical")
        return 0 if ok == len(SLUGS) else 1
    if mode != "--run":
        print(__doc__)
        return 2

    done, failed = [], []
    for s in SLUGS:
        l = before.get(s)
        if not l:
            failed.append((s, "missing in before snapshot"))
            continue
        wt = page_wikitext(l, nr_for(s))
        body = {"title": l["wiki_title"], "wikitext": wt,
                "from": "devin",
                "summary": "lesson-polish: restore full body truncated "
                           "by BODY_MAX=20000 (lesson-polish-run)"[:200]}
        try:
            r = post(WIKIPAGE, body)
            done.append((s, r.get("message") or "ok"))
            print("OK  ", s, "->", done[-1][1])
        except Exception as e:  # noqa: BLE001
            failed.append((s, str(e)[:200]))
            print("FAIL", s, "->", str(e)[:160])
        time.sleep(0.7)
    print(f"\nDONE {len(done)} restores, FAILED {len(failed)}")
    for s, e in failed:
        print("  FAIL:", s, "|", e)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
