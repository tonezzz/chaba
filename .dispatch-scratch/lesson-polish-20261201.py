#!/usr/bin/env python3
"""Staged lesson-polish pass — card lesson-polish-run, audit 2026-12-01.

Flags (op:list content=1, 238 lessons): 8 R1/R3/R4 —
  8x  R1:overdue        -> /lesson re-file, next_review=2026-12-08 (+7d)
  (3 of the 8 also carry out-of-scope R5:consider-thai)

All 8 on canonical Education: titles -> plain /lesson re-file, no
canonical-title migration needed (unlike the 2026-11-30 pass).

no_th handling (board-api do_lesson semantics):
  - body.no_th=True skips the _gemini_thai append. Required for the 5
    lessons that already carry a `=== ไทย ===` section (else the door
    would append a SECOND Thai section) and for lesson-751096f30ede
    whose meta.no_th exemption must survive (thai_free + prior
    meta.no_th -> re-marked).
  - lesson-a3c239d5b1ed + lesson-b08308a3819d are Thai-free WITHOUT an
    exemption -> no_th omitted on purpose: the door attempts the free
    LiteLLM translation; success clears their R5 too, failure leaves
    them Thai-free and does NOT wrongly mint a meta.no_th exemption.

Write path note: MediaWiki edit API was down ~66h ending 2026-11-30
~04:05Z. This script probes with the FIRST real write and retries
with backoff; on sustained failure it exits nonzero having made zero
partial writes beyond possibly the first (idempotent) re-file.

Usage:
  python3 .dispatch-scratch/lesson-polish-20261201.py --plan     # print actions
  python3 .dispatch-scratch/lesson-polish-20261201.py --run      # execute w/ retry
  python3 .dispatch-scratch/lesson-polish-20261201.py --verify   # re-audit only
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
TODAY = "2026-12-01"
NR_OVERDUE = "2026-12-08"   # +7d spaced review
SRC_ENUM = {"chat", "voice", "link"}

# slug -> action spec. content transforms are callables on stored wikitext.
def _t_openswe(c: str) -> str:  # pragma: no cover - kept from 11-30 template
    old = "Full runbook: docs/ssot/jobs/devnest/2026-11-27-oswe-ada-test-stack-boot.yml"
    new = "Full runbook (SSOT): docs/ssot/jobs/devnest/2026-11-27-oswe-ada-test-stack-boot.yml"
    if new in c:
        return c  # idempotent — already polished
    assert old in c, "openswe pointer anchor missing"
    return c.replace(old, new, 1)


def _t_hfimg(c: str) -> str:  # pragma: no cover - kept from 11-30 template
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
    # ---- 8x R1:overdue, canonical titles -> plain /lesson re-file ----
    # no_th=True: skip door translation (5 already have === ไทย ===;
    # 751096f30ede keeps its meta.no_th exemption).
    "lesson-14b954a10af8": {"kind": "refile", "next_review": NR_OVERDUE, "no_th": True},
    "lesson-4fb9d2ceaa33": {"kind": "refile", "next_review": NR_OVERDUE, "no_th": True},
    "lesson-751096f30ede": {"kind": "refile", "next_review": NR_OVERDUE, "no_th": True},
    "lesson-ba2db0f8e0a7": {"kind": "refile", "next_review": NR_OVERDUE, "no_th": True},
    "lesson-c3cf65922e93": {"kind": "refile", "next_review": NR_OVERDUE, "no_th": True},
    "lesson-e1e15af7e11d": {"kind": "refile", "next_review": NR_OVERDUE, "no_th": True},
    # Thai-free, NO exemption -> omit no_th: door's free LiteLLM
    # translation runs (bonus R5 clear) or fails soft (stays flagged).
    "lesson-a3c239d5b1ed": {"kind": "refile", "next_review": NR_OVERDUE},
    "lesson-b08308a3819d": {"kind": "refile", "next_review": NR_OVERDUE},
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
    l = lessons["lesson-14b954a10af8"]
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
