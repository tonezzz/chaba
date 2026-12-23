#!/usr/bin/env python3
"""Pre-polish migration — two lessons sit on non-canonical dated titles.

lesson-338a1d77a33d devin-metering       -> Education:Devin-Metering-2026-11-27
lesson-cd19a9bd0ebc devin-spend-control  -> Education:Devin-Spend-Control-2026-11-27

The /lesson door (wiki-primary) upserts by lesson_wiki_title(topic):
  devin-metering      -> Education:Devin-Metering
  devin-spend-control -> Education:Devin-Spend-Control
Neither canonical page exists, so a naive re-file would CREATE a second
page per lesson (same slug, divergent meta) — the dup hazard repaired
on 2026-12-04 for lesson-401234d85872. Migrate first, then let the
polish re-file land on the canonical page.

Per lesson:
  1. /wiki/page creates the canonical title with the lesson's CURRENT
     wikitext reconstructed in sink format (template meta preserved
     verbatim: learned_at=2026-11-27, status=active, source=wiki-migrate,
     nr=2026-12-04).
  2. /wiki/page rewrites the dated title to #REDIRECT -> canonical
     (drops out of op:list; links still resolve).
  3. The batch polish runner then re-files via /lesson: door finds the
     canonical page, preserves learned_at/status, applies the staggered
     next_review override, normalizes source->link (write enum), and
     resyncs the MDDB chaba-lessons mirror.

Usage:
  python3 .dispatch-scratch/lesson-migrate-20261205.py --plan
  python3 .dispatch-scratch/lesson-migrate-20261205.py --run
  python3 .dispatch-scratch/lesson-migrate-20261205.py --verify
"""
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts/board"))
import importlib.util
_spec = importlib.util.spec_from_file_location(
    "pub", str(Path(__file__).resolve().parent.parent
               / "scripts/board/publication.py"))
pub = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pub)

API = "https://idc03.taila0626a.ts.net:10000"
WIKIPAGE = API + "/wiki/page"
SNAP = Path(__file__).resolve().parent / "lessons-snapshot.json"
if not SNAP.exists():
    # bulky full-body snapshots live in /tmp, not the repo
    SNAP = Path("/tmp/lesson-polish-20261205-lessons-snapshot.json")

MIGRATIONS = [
    # (slug, noncanonical_title) — canonical derived via
    # lesson_wiki_title(topic). First two are flagged lessons whose
    # /lesson re-file follows; last two are UNFLAGGED latent hazards
    # found by the corpus scan (migrate-only, no re-file — preserves
    # nr/source verbatim and avoids scope creep on un-due lessons).
    ("lesson-338a1d77a33d", "Education:Devin-Metering-2026-11-27"),
    ("lesson-cd19a9bd0ebc", "Education:Devin-Spend-Control-2026-11-27"),
    # latent: due 2026-12-10 — would dup on the next overdue pass
    ("lesson-34d534c1f525", "Education:Gemini-Developer-Capabilities-2026-11-26"),
    # latent: case-only drift (YOLO vs Yolo), due 2026-12-18
    ("lesson-347838c04ec0", "Education:Computer-Vision-YOLO-Retirement"),
]

# slugs that get a /lesson re-file after migration (the flagged set);
# latent hazards migrate title-only so nr/source/provenance stay put.
REFILE = {"lesson-338a1d77a33d", "lesson-cd19a9bd0ebc"}


def post(url, body, timeout=120):
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def topic_slug(topic: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")


def canonical_wikitext(row: dict) -> str:
    """Rebuild the page in WikiLessonSink._wikitext shape, meta verbatim
    from the existing page (op:list meta carries the template params)."""
    m = row.get("meta") or {}
    topic = m.get("topic") or row["topic"]
    level = m.get("level") or row.get("level") or ""
    source = m.get("source") or ""
    learned = m.get("learned_at") or ""
    nr = m.get("next_review") or row.get("next_review") or ""
    status = m.get("status") or row.get("status") or "open"
    updated = m.get("updated") or ""
    no_th = "1" if row.get("no_th") else ""
    body = (row.get("content") or "").strip()
    cats = ["Education"]
    if level:
        cats.append(f"Education/Level/{level}")
    if status:
        cats.append(f"Education/Status/{status}")
    ts = topic_slug(topic)
    if ts:
        cats.append(f"Education/Topics/{ts}")
    lines = ["{{แม่แบบ:Education",
             f"|topic={topic}", f"|level={level}", f"|source={source}",
             f"|learned_at={learned}", f"|next_review={nr}",
             f"|status={status}", f"|updated={updated}",
             f"|no_th={no_th}",
             f"|event_id=lesson-migrate-{topic}-2026-12-05",
             "}}", "", body, ""]
    lines += [f"[[Category:{c}]]" for c in dict.fromkeys(cats)]
    return "\n".join(lines)


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "--plan"
    lessons = json.loads(SNAP.read_text()) if SNAP.exists() else []
    by_slug = {l["slug"]: l for l in lessons}

    plan = []
    for slug, dated in MIGRATIONS:
        row = by_slug.get(slug)
        if row is None:
            print(f"MISSING {slug} in snapshot")
            return 2
        canon = pub.lesson_wiki_title(row["topic"])
        plan.append((slug, row, dated, canon))
        tag = "refile" if slug in REFILE else "latent"
        print(f"{slug} {row['topic']}: {dated} -> {canon} [{tag}]")

    if mode == "--plan":
        for slug, row, dated, canon in plan:
            wt = canonical_wikitext(row)
            print(f"--- {canon} wikitext ({len(wt)}ch) head ---")
            print("\n".join(wt.splitlines()[:12]))
        return 0
    if mode == "--verify":
        from collections import Counter
        d = post(API + "/lesson", {"op": "list", "content": 1},
                 timeout=300)
        rows = d.get("lessons", [])
        c = Counter(l["slug"] for l in rows)
        dups = {s: n for s, n in c.items() if n > 1}
        print(f"corpus: {len(rows)} rows, {len(c)} unique slugs, "
              f"dups={dups or 'none'}")
        for slug, dated, canon in [(s, d2, c2) for s, _r, d2, c2 in plan]:
            hits = [l for l in rows
                    if l.get("wiki_title") in (dated, canon)]
            for l in hits:
                print(f"  {l.get('wiki_title')} slug={l.get('slug')} "
                      f"nr={l.get('next_review')} "
                      f"status={(l.get('meta') or {}).get('status')}")
        return 0
    if mode != "--run":
        print(__doc__)
        return 2

    for slug, row, dated, canon in plan:
        wt = canonical_wikitext(row)
        # sanity: canonical page must not already exist
        try:
            chk = post(API + "/lesson",
                       {"op": "get", "wiki_title": canon}, timeout=60)
            print(f"SKIP {canon} already exists: {chk.get('wiki_title')}")
            continue
        except Exception:
            pass  # not found -> safe to create
        try:
            r = post(WIKIPAGE, {
                "title": canon, "wikitext": wt, "from": "devin",
                "summary": "lesson-polish: canonical-title migration "
                           "(dated title -> lesson_wiki_title)"})
            print("OK  create:", r.get("message"))
        except Exception as e:  # noqa: BLE001
            print("FAIL create", canon, str(e)[:200])
            return 1
        time.sleep(0.7)
        try:
            r = post(WIKIPAGE, {
                "title": dated,
                "wikitext": f"#REDIRECT [[{canon}]]",
                "from": "devin",
                "summary": "lesson-polish: redirect dated title to "
                           "canonical Education: page"})
            print("OK  redirect:", r.get("message"))
        except Exception as e:  # noqa: BLE001
            print("FAIL redirect", dated, str(e)[:200])
            return 1
        time.sleep(0.7)
    return 0


if __name__ == "__main__":
    sys.exit(main())
