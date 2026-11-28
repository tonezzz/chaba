#!/usr/bin/env python3
"""lesson-polish pass executor — 2026-11-28 retry.

Writes ONLY via the board-api doors:
  POST /lesson    upsert (wiki-primary store)
  POST /wiki/page raw wikitext for canonical-title migrations

Phases:
  probe   — one real re-file (smallest overdue lesson); aborts if the
            MediaWiki write path is still down.
  run     — all remaining writes.
  verify  — fresh op:list content=1 + audit_one re-run + body checks.
"""
import html
import json
import re
import sys
import time
import urllib.error
import urllib.request

API = "https://idc03.taila0626a.ts.net:10000"
LESSON = API + "/lesson"
WIKI_PAGE = API + "/wiki/page"
NEXT_REVIEW = "2026-12-05"  # today 2026-11-28 + 7d spaced review

FLAGGED = "/tmp/flagged-lessons.json"
LOG = "/tmp/polish-writes.log"


def log(msg):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def post(url, body, timeout=180):
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=timeout)
                          .read().decode()), None
    except urllib.error.HTTPError as e:
        return None, f"HTTP {e.code}: {e.read()[:400].decode('utf-8', 'replace')}"
    except Exception as e:  # noqa: BLE001
        return None, f"ERR {e!r}"


def lesson_upsert(topic, level, source, content, next_review=None,
                  status="open", no_th=False, frm="devin"):
    body = {"topic": topic, "level": level, "source": source,
            "status": status, "content": html.escape(content),
            "no_th": bool(no_th), "from": frm}
    if next_review:
        body["next_review"] = next_review
    return post(LESSON, body)


def wiki_page(title, wikitext, summary):
    return post(WIKI_PAGE, {"title": title, "wikitext": wikitext,
                            "summary": summary, "from": "devin"})


def wiki_lesson_wikitext(template, topic, level, source, learned_at,
                         next_review, status, updated, no_th, body,
                         event_id="lesson-migrate-2026-11-28"):
    """Replicates WikiLessonSink._wikitext output for a lesson page."""
    topic_slug = re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")
    cats = ["Education"]
    if level:
        cats.append(f"Education/Level/{level}")
    if status:
        cats.append(f"Education/Status/{status}")
    if topic_slug:
        cats.append(f"Education/Topics/{topic_slug}")
    return "\n".join([
        f"{{{{{template}",
        f"|topic={topic}",
        f"|level={level}",
        f"|source={source}",
        f"|learned_at={learned_at}",
        f"|next_review={next_review}",
        f"|status={status}",
        f"|updated={updated}",
        f"|no_th={'1' if no_th else ''}",
        f"|event_id={event_id}",
        "}}", "",
        body, "",
        *[f"[[Category:{c}]]" for c in dict.fromkeys(cats)],
    ])


def migrate(slug, l, canon_title, stale_title, level, source,
            learned_at, next_review, status, no_th, new_body,
            refiling):
    """Non-canonical-title migration (2026-11-25 procedure):
    1. write canonical Education: page via /wiki/page (template carries
       corrected meta so first-learn provenance survives)
    2. stale page -> #REDIRECT (drops its Education template -> op:list
       skips it, inbound links still resolve)
    3. /lesson upsert -> action=updated on canonical page + MDDB mirror.
    """
    meta = l["meta"]
    topic = meta["topic"]
    wt = wiki_lesson_wikitext(
        "แม่แบบ:Education", topic, level, source, learned_at,
        next_review, status, meta.get("updated") or "2026-11-27",
        no_th, new_body)
    r, e = wiki_page(canon_title, wt,
                     f"lesson-polish: canonical page for {slug}")
    log(f"  wiki/page {canon_title}: {r and r.get('message')} {e or ''}")
    if e:
        return False
    r, e = wiki_page(stale_title,
                     f"#REDIRECT [[{canon_title}]]",
                     f"lesson-polish: redirect to canonical {canon_title}")
    log(f"  wiki/page {stale_title} -> redirect: "
        f"{r and r.get('message')} {e or ''}")
    if e:
        return False
    if refiling:
        r, e = lesson_upsert(topic, level, source, new_body,
                             next_review=None, status=status,
                             no_th=no_th)
        log(f"  /lesson refile {slug}: {r and r.get('message')} {e or ''}")
        if e:
            return False
    return True


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "probe"
    lessons = json.load(open(FLAGGED))
    results = {}

    # ---------- Phase A: canonical-title re-files ----------
    # 12 R1:overdue -> next_review=2026-12-05, byte-identical bodies.
    # lesson-a13d6913fa2f is Thai-free but carries meta.no_th -> no_th
    # preserves the exemption; the other 11 carry Thai -> no_th skips
    # re-translation and keeps bytes identical.
    overdue = ["lesson-049482bc8bc7", "lesson-06ecd4245705",
               "lesson-163c276cd838", "lesson-38e0e5554998",
               "lesson-3da75cff08b2", "lesson-4cd98cb67e49",
               "lesson-857690e2fb8c", "lesson-a07842afb644",
               "lesson-a13d6913fa2f", "lesson-b1d67e8abe4d",
               "lesson-c9aec5da771d", "lesson-f3529160993a"]

    # ---------- Phase B: R3 pointer, canonical ----------
    # lesson-d0a458bfcf0b: EN body already cites the SSOT runbook but in
    # lowercase 'docs/ssot' which the case-sensitive audit regex misses.
    # Promote the pointer to 'SSOT runbook:' — additive, honest.
    oswe = lessons["lesson-d0a458bfcf0b"]
    oswe_body = oswe["content"]
    old_ptr = "Full runbook: docs/ssot/jobs/devnest/2026-11-27-oswe-ada-test-stack-boot.yml"
    new_ptr = "SSOT runbook: docs/ssot/jobs/devnest/2026-11-27-oswe-ada-test-stack-boot.yml"
    assert oswe_body.count(old_ptr) == 1, "oswe pointer not unique"
    oswe_body = oswe_body.replace(old_ptr, new_ptr)

    # ---------- Phase C/D: non-canonical migrations ----------
    # lesson-d130c4fe95c8 hf-image-models:
    #   canon 'Education:Hf-Image-Models' vs stale
    #   'Education:HF-Image-Model-Research-2026-11-27'; R3 pointer ->
    #   docs/kb/adobe-stock-model-options.md; source wiki-migrate ->
    #   link (research came from public HF pages/API reads); Thai-free
    #   + no no_th -> let the door auto-translate.
    hf = lessons["lesson-d130c4fe95c8"]
    hf_body = hf["content"].rstrip() + (
        "\n\n== Canonical ==\n"
        "SSOT for backend choice: docs/kb/adobe-stock-model-options.md "
        "— this lesson is the capture-workflow companion (HF page dumps "
        "-> structured model evidence for scripts/adobe-stock/ lanes).\n")

    # lesson-0c5b4a35ae59 ncm-code-block-composer-exploration:
    #   canon 'Education:Ncm-Code-Block-Composer-Exploration' vs stale
    #   'Education:NCM-code-block-composer-exploration'; level research
    #   -> deep; source 'chaba/OPS-1325' -> chat; next_review
    #   2026-12-27 kept; no_th exemption kept; body unchanged (already
    #   carries docs/kb + cross-repo pointers).
    ncm = lessons["lesson-0c5b4a35ae59"]

    if mode == "probe":
        # smallest overdue lesson first — cheapest real write probe
        s = "lesson-a13d6913fa2f"
        l = lessons[s]
        m = l["meta"]
        r, e = lesson_upsert(m["topic"], m["level"], m["source"],
                             l["content"], next_review=NEXT_REVIEW,
                             status=m.get("status", "open"), no_th=True)
        log(f"probe {s}: {r and r.get('message')} {e or ''}")
        results[s] = "ok" if r else f"FAIL {e}"
        print(json.dumps(results, indent=1))
        return 0 if r else 1

    # ---------- run ----------
    for s in overdue:
        if s == "lesson-a13d6913fa2f":
            continue  # already done by probe
        l = lessons[s]
        m = l["meta"]
        r, e = lesson_upsert(m["topic"], m["level"], m["source"],
                             l["content"], next_review=NEXT_REVIEW,
                             status=m.get("status", "open"), no_th=True)
        log(f"overdue {s}: {r and r.get('message')} {e or ''}")
        results[s] = "ok" if r else f"FAIL {e}"
        time.sleep(1)

    m = oswe["meta"]
    r, e = lesson_upsert(m["topic"], m["level"], m["source"],
                         oswe_body, status=m.get("status", "open"),
                         no_th=True)
    log(f"oswe pointer {oswe['slug']}: {r and r.get('message')} {e or ''}")
    results[oswe["slug"]] = "ok" if r else f"FAIL {e}"

    ok = migrate("lesson-d130c4fe95c8", hf,
                 "Education:Hf-Image-Models",
                 "Education:HF-Image-Model-Research-2026-11-27",
                 level="working", source="link",
                 learned_at=hf["meta"].get("learned_at", "2026-11-27"),
                 next_review=hf["meta"].get("next_review", ""),
                 status=hf["meta"].get("status", "open"),
                 no_th=False, new_body=hf_body, refiling=True)
    results["lesson-d130c4fe95c8"] = "ok" if ok else "FAIL"

    ok = migrate("lesson-0c5b4a35ae59", ncm,
                 "Education:Ncm-Code-Block-Composer-Exploration",
                 "Education:NCM-code-block-composer-exploration",
                 level="deep", source="chat",
                 learned_at=ncm["meta"].get("learned_at", "2026-11-27"),
                 next_review=ncm["meta"].get("next_review", ""),
                 status=ncm["meta"].get("status", "open"),
                 no_th=True, new_body=ncm["content"], refiling=True)
    results["lesson-0c5b4a35ae59"] = "ok" if ok else "FAIL"

    print(json.dumps(results, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
