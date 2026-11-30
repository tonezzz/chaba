#!/usr/bin/env python3
"""Staged lesson-polish pass — card lesson-polish-run, audit 2026-11-30.

Flags (op:list content=1, 237 lessons): 16 R1/R3/R4 —
  13x R1:overdue        -> /lesson re-file, next_review=2026-12-07 (+7d)
  1x  R1:level-invalid  -> ncm-code-block-composer-exploration (research->working)
                           + canonical-title migration (non-canonical page)
  2x  R3:no-pointer     -> OpenSWE Robin (canonical, /lesson re-file w/ pointer)
                           hf-image-models (non-canonical -> migrate + re-file)

Write path note: MediaWiki edit API was returning DB errors 2026-11-28..
2026-11-30 (~66h). This script probes with the FIRST real write and
retries with backoff; on sustained failure it exits nonzero having made
zero partial writes beyond possibly the first (idempotent) re-file.

Usage:
  python3 .dispatch-scratch/lesson-polish-20261130.py --plan     # print actions
  python3 .dispatch-scratch/lesson-polish-20261130.py --run      # execute w/ retry
  python3 .dispatch-scratch/lesson-polish-20261130.py --verify   # re-audit only
"""
import html
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts/board"))
import importlib.util
_spec = importlib.util.spec_from_file_location(
    "la", str(Path(__file__).resolve().parent.parent / "scripts/lessons-audit.py"))
la = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(la)
import publication as pub

API = "https://idc03.taila0626a.ts.net:10000"
LESSON = API + "/lesson"
WIKIPAGE = API + "/wiki/page"
COMMENT = API + "/comment"
TODAY = "2026-11-30"
NR_OVERDUE = "2026-12-07"   # +7d spaced review
SRC_ENUM = {"chat", "voice", "link"}

# slug -> action spec. content transforms are callables on stored wikitext.
def _t_openswe(c: str) -> str:
    old = "Full runbook: docs/ssot/jobs/devnest/2026-11-27-oswe-ada-test-stack-boot.yml"
    new = "Full runbook (SSOT): docs/ssot/jobs/devnest/2026-11-27-oswe-ada-test-stack-boot.yml"
    if new in c:
        return c  # idempotent — already polished
    assert old in c, "openswe pointer anchor missing"
    return c.replace(old, new, 1)


def _t_hfimg(c: str) -> str:
    if "== References ==" in c:
        return c  # idempotent — already polished
    anchor = "== Lesson =="
    assert anchor in c, "hf-image-models Lesson anchor missing"
    ref = ("== References ==\n\n"
           "* KB pointer (SSOT companion): <code>docs/kb/"
           "adobe-stock-model-options.md</code> — verified model options, "
           "current lanes, and the 2026-11-27 upscale A/B for the "
           "Adobe Stock workflow.\n\n")
    return c.replace(anchor, ref + anchor, 1)


ACTIONS = {
    # ---- 13x R1:overdue, canonical titles -> plain /lesson re-file ----
    "lesson-049482bc8bc7": {"kind": "refile", "next_review": NR_OVERDUE, "no_th": True},
    "lesson-06ecd4245705": {"kind": "refile", "next_review": NR_OVERDUE, "no_th": True},
    "lesson-163c276cd838": {"kind": "refile", "next_review": NR_OVERDUE, "no_th": True},
    "lesson-38e0e5554998": {"kind": "refile", "next_review": NR_OVERDUE, "no_th": True},
    "lesson-3da75cff08b2": {"kind": "refile", "next_review": NR_OVERDUE, "no_th": True},
    "lesson-4cd98cb67e49": {"kind": "refile", "next_review": NR_OVERDUE, "no_th": True},
    "lesson-82264918f8e9": {"kind": "refile", "next_review": NR_OVERDUE, "no_th": True},
    "lesson-857690e2fb8c": {"kind": "refile", "next_review": NR_OVERDUE, "no_th": True},
    "lesson-a07842afb644": {"kind": "refile", "next_review": NR_OVERDUE, "no_th": True},
    "lesson-a13d6913fa2f": {"kind": "refile", "next_review": NR_OVERDUE, "no_th": True},
    "lesson-b1d67e8abe4d": {"kind": "refile", "next_review": NR_OVERDUE, "no_th": True},
    "lesson-c9aec5da771d": {"kind": "refile", "next_review": NR_OVERDUE, "no_th": True},
    "lesson-f3529160993a": {"kind": "refile", "next_review": NR_OVERDUE, "no_th": True},
    # ---- R3 canonical: pointer insert + re-file, keep next_review ----
    "lesson-d0a458bfcf0b": {"kind": "refile", "next_review": "2026-12-04",
                           "no_th": True, "transform": _t_openswe},
    # ---- non-canonical: migrate title, then re-file for mirror sync ----
    "lesson-0c5b4a35ae59": {
        "kind": "migrate", "level": "working", "source": "link",
        "next_review": "2026-12-27", "no_th": True,
        "note": "level research->working; source chaba/OPS-1325->link"},
    "lesson-d130c4fe95c8": {
        "kind": "migrate", "level": "working", "source": "link",
        "next_review": "2026-12-04", "no_th": False,
        "transform": _t_hfimg,
        "note": "R3 pointer insert; source wiki-migrate->link; "
                "no_th unset -> door may auto-add Thai"},
}


def post(url: str, body: dict, timeout: int = 180) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def fetch_lessons() -> list:
    d = post(LESSON, {"op": "list", "content": 1}, timeout=120)
    return d.get("lessons", [])


def audit(lessons: list) -> list:
    return [la.audit_one(l["slug"], l.get("topic", ""), l.get("level", ""),
                         l.get("next_review", ""), l.get("content", "") or "")
            for l in lessons]


def _src(meta_src: str, override: str = "") -> str:
    s = (override or meta_src or "chat").strip()
    return s if s in SRC_ENUM else "link"


def _wiki_page_wikitext(title: str, topic: str, level: str, source: str,
                        learned_at: str, next_review: str, status: str,
                        updated: str, no_th: bool, body: str) -> str:
    cats = ["Education", f"Education/Level/{level}",
            f"Education/Status/{status}"]
    ts = pub._topic_slug(topic)
    if ts:
        cats.append(f"Education/Topics/{ts}")
    lines = ["{{แม่แบบ:Education",
             f"|topic={topic}", f"|level={level}", f"|source={source}",
             f"|learned_at={learned_at}", f"|next_review={next_review}",
             f"|status={status}", f"|updated={updated}",
             f"|no_th={'1' if no_th else ''}",
             f"|event_id={title.split(':',1)[-1].lower()}-migrate-{TODAY}",
             "}}", "", body, ""]
    lines += [f"[[Category:{c}]]" for c in dict.fromkeys(cats)]
    return "\n".join(lines)


def plan(lessons_by_slug: dict) -> list:
    """Build ordered write ops; each op is (desc, callable)."""
    ops = []
    for slug, spec in ACTIONS.items():
        l = lessons_by_slug.get(slug)
        if l is None:
            ops.append((f"{slug}: MISSING from op:list — skipped", None))
            continue
        m = l.get("meta") or {}
        canon = pub.lesson_wiki_title(l["topic"])
        noncanon = l.get("wiki_title") != canon
        content = l.get("content", "")
        if spec.get("transform"):
            content = spec["transform"](content)
        level = spec.get("level") or l.get("level") or "working"
        source = _src(m.get("source", ""), spec.get("source", ""))
        status = m.get("status") or "open"

        def refile(l=l, content=content, level=level, source=source,
                   status=status, spec=spec):
            body = {"topic": l["topic"], "level": level, "source": source,
                    "status": status, "content": html.escape(content),
                    "next_review": spec["next_review"], "from": "devin"}
            if spec.get("no_th"):
                body["no_th"] = True
            return post(LESSON, body)

        if spec["kind"] == "refile":
            ops.append((f"{slug} {l['topic']}: /lesson re-file "
                        f"level={level} src={source} nr={spec['next_review']} "
                        f"no_th={bool(spec.get('no_th'))} canon={not noncanon}",
                        refile))
        else:  # migrate
            old_title = l["wiki_title"]
            learned = m.get("learned_at") or TODAY
            wt = _wiki_page_wikitext(
                canon, l["topic"], level, source, learned,
                spec["next_review"], status, TODAY,
                bool(spec.get("no_th")), content)

            def mig_create(l=l, canon=canon, wt=wt):
                return post(WIKIPAGE, {"title": canon, "wikitext": wt,
                                       "from": "devin",
                                       "summary": "lesson-polish: canonical "
                                                  "title migration + meta fix "
                                                  f"({slug})"})

            def mig_redirect(l=l, canon=canon, old_title=old_title):
                return post(WIKIPAGE, {
                    "title": old_title,
                    "wikitext": f"#REDIRECT [[{canon}]]",
                    "from": "devin",
                    "summary": "lesson-polish: redirect to canonical title "
                               f"({slug})"})

            ops.append((f"{slug} {l['topic']}: MIGRATE {old_title} -> "
                        f"{canon} (level={level} src={source} "
                        f"nr={spec['next_review']} no_th={bool(spec.get('no_th'))})"
                        + (f" — {spec.get('note','')}" if spec.get("note") else ""),
                        mig_create))
            ops.append((f"{slug}: redirect old title -> canonical",
                        mig_redirect))
            # re-file via /lesson afterwards: updates canonical page through
            # the door AND syncs the MDDB chaba-lessons mirror. Guarded: only
            # run when the canonical page exists, else the door would create
            # it with learned_at=today (provenance reset).
            def refile_if_canon(slug=slug, canon=canon, fn=refile):
                chk = post(LESSON, {"op": "get", "slug": slug}, timeout=120)
                titles = {canon}
                if chk.get("wiki_title") not in titles:
                    raise RuntimeError(
                        f"canonical page {canon} not present after migrate "
                        f"(wiki_title={chk.get('wiki_title')!r}) — skipping "
                        "mirror re-file to avoid provenance reset")
                return fn()
            ops.append((f"{slug}: post-migration /lesson re-file (mirror sync)",
                        refile_if_canon))
    return ops


def probe_write() -> bool:
    """Cheap real-write probe: re-file the first overdue lesson. Returns
    True on success (the write itself is a wanted op, idempotent)."""
    lessons = {l["slug"]: l for l in fetch_lessons()}
    l = lessons["lesson-049482bc8bc7"]
    m = l.get("meta") or {}
    body = {"topic": l["topic"], "level": l.get("level", "working"),
            "source": _src(m.get("source", "")),
            "status": m.get("status") or "open",
            "content": html.escape(l.get("content", "")),
            "next_review": NR_OVERDUE, "no_th": True, "from": "devin"}
    try:
        r = post(LESSON, body)
        print("probe write OK:", json.dumps(r)[:300])
        return True
    except urllib.error.HTTPError as e:
        print(f"probe write HTTP {e.code}: {e.read()[:200]}")
        return False
    except Exception as e:
        print(f"probe write error: {e}")
        return False


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "--plan"
    if mode == "--verify":
        lessons = fetch_lessons()
        rows = audit(lessons)
        prows = la.polish_rows(rows)
        counts = {}
        for r in rows:
            for f in r["flags"]:
                counts[f] = counts.get(f, 0) + 1
        print(f"verify: {len(rows)} lessons, {len(la.polish_rows(rows))} "
              f"polish-flagged; sig={la.flag_signature(prows)}")
        print(json.dumps(counts, indent=1))
        for r in prows:
            print(" ", r["slug"], r["topic"], r["flags"])
        return 0

    lessons = fetch_lessons()
    by_slug = {l["slug"]: l for l in lessons}
    rows = audit(lessons)
    flagged = {r["slug"] for r in la.polish_rows(rows)}
    expected = set(ACTIONS)
    print(f"audit: {len(rows)} lessons; polish-flagged={len(flagged)}; "
          f"planned={len(expected)}")
    if flagged != expected:
        print("WARN flag set differs from plan:")
        print("  unplanned:", sorted(flagged - expected))
        print("  missing  :", sorted(expected - flagged))
    ops = plan(by_slug)
    if mode == "--plan":
        for desc, _ in ops:
            print(" -", desc)
        return 0
    if mode != "--run":
        print(__doc__)
        return 2

    # probe first; retry with backoff while mediawiki is down
    deadline = time.time() + 75 * 60
    while time.time() < deadline:
        if probe_write():
            break
        print("write path still down; sleeping 600s")
        time.sleep(600)
    else:
        print("write path never recovered inside window — aborting, "
              "zero further writes")
        return 3

    done, failed = [], []
    for desc, fn in ops:
        if fn is None:
            failed.append((desc, "missing"))
            continue
        try:
            r = fn()
            done.append((desc, r.get("message") or r.get("action") or "ok"))
            print("OK  ", desc, "->", done[-1][1])
        except Exception as e:  # noqa: BLE001
            failed.append((desc, str(e)[:200]))
            print("FAIL", desc, "->", failed[-1][1])
        time.sleep(1)
    print(f"\nDONE {len(done)} ops, FAILED {len(failed)}")
    for d, e in failed:
        print("  FAIL:", d, "|", e)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
